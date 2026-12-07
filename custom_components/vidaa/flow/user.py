"""User step and initial setup mixin for VIDAA config flow."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import ssl
import sys
from typing import Any, cast

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..client import VidaaClient
from ..const import (
    AUTH_PROFILE_SELECTOR,
    BRAND_MAP,
    BRAND_SELECTOR,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_IP_ADDRESS,
    DEFAULT_AUTH_PROFILE,
    DEFAULT_BRAND,
    DEFAULT_BRAND_OPTION,
    DEFAULT_ENABLE_PICTURE_CONTROLS,
    DEFAULT_ENABLE_SOUND_CONTROLS,
    GENERIC_MANUFACTURERS,
)
from ..protocol import normalize_brand_code
from ._types import _FlowAttrBase
from .helpers import (
    async_disconnect_existing_client,
    async_discover_device_details,
    async_probe_device_capabilities,
    async_resolve_mac,
    build_entry_options,
    build_options_schema,
    collect_client_auth_data,
    normalize_ip_address,
    unwrap_section_data,
)
from .isolation import find_conflicting_entry

_LOGGER = logging.getLogger(__name__)


def _get_client_class() -> type[VidaaClient]:
    cf = sys.modules.get("custom_components.vidaa.config_flow") or sys.modules.get(
        "custom_components.hisense_vidaa.config_flow"
    )
    if cf and hasattr(cf, "VidaaClient"):
        return cast(type[VidaaClient], cf.VidaaClient)
    return VidaaClient


class UserFlowMixin(_FlowAttrBase):
    """Mixin for user-initiated setup, authentication, and option steps."""

    async def _async_discover_device_name(self) -> None:
        """Discovers friendly device name and model info from UPnP/DLNA."""
        details = await async_discover_device_details(self.hass, self.client, self.ip_address)
        self.discovered_title = details["title"]
        if details.get("model"):
            self.model = details["model"]
        if details.get("manufacturer"):
            self.manufacturer = details["manufacturer"]
        discovered_brand = details.get("brand")
        is_auto_brand = getattr(self, "brand_profile", DEFAULT_BRAND_OPTION) == DEFAULT_BRAND_OPTION
        if discovered_brand:
            if self.brand in (DEFAULT_BRAND, DEFAULT_BRAND_OPTION) or (
                is_auto_brand and discovered_brand != DEFAULT_BRAND
            ):
                self.brand = discovered_brand
        elif (
            self.client
            and self.client.brand
            and self.client.brand != DEFAULT_BRAND
            and self.brand in (DEFAULT_BRAND, DEFAULT_BRAND_OPTION)
        ):
            self.brand = self.client.brand
        if details.get("sw_version"):
            self.sw_version = details["sw_version"]
        if details.get("secondary_mac_address") and not getattr(self, "secondary_mac_address", None):
            self.secondary_mac_address = details["secondary_mac_address"]
        if details.get("mac_address") and not self.mac_address:
            self.mac_address = details["mac_address"]

    async def _async_probe_device_capabilities(self) -> None:
        """Probe TV capabilities (picture/sound menus) to set intelligent default options."""
        await async_probe_device_capabilities(self.hass, self.client, self.ip_address)

    async def _async_disconnect_existing_client(self) -> None:
        """Disconnect any running client for this IP/MAC to avoid MQTT session collision during pairing."""
        entry_id = self._reauth_entry.entry_id if self._reauth_entry else None
        await async_disconnect_existing_client(self.hass, self.ip_address, self.mac_address, entry_id=entry_id)

    def _get_client_auth_data(self) -> dict[str, Any]:
        """Collect authentication credentials and device attributes dictionary."""
        return collect_client_auth_data(
            ip_address=self.ip_address,
            auth_profile=self.auth_profile,
            use_ssl=self.use_ssl,
            mac_address=self.mac_address,
            client=self.client,
            certfile=self.certfile,
            keyfile=self.keyfile,
            model=self.model,
            manufacturer=self.manufacturer,
            sw_version=self.sw_version,
            brand=self.brand,
            brand_profile=getattr(self, "brand_profile", None),
            secondary_mac_address=getattr(self, "secondary_mac_address", None),
        )

    async def _async_init_client_and_auth(
        self,
        is_reauth: bool = False,
        reauth_reason: str = "reauth_successful",
    ) -> config_entries.ConfigFlowResult:
        """Helper to initialize client, perform static auth check, and route to PIN or options."""
        if not self.mac_address:
            self.mac_address = await async_resolve_mac(self.hass, self.ip_address)

        if self.mac_address and self._reauth_entry is None:
            await self.async_set_unique_id(self.mac_address)
            self._abort_if_unique_id_configured()

        if self._reauth_entry is None and hasattr(self, "_async_current_entries"):
            existing, _ = find_conflicting_entry(
                self._async_current_entries(),
                ip_address=self.ip_address,
                macs=(self.mac_address, getattr(self, "secondary_mac_address", None)),
            )
            if existing is not None:
                return self.async_abort(reason="already_configured")

        detected_brand: str | None = None
        if (
            self.brand in (DEFAULT_BRAND, DEFAULT_BRAND_OPTION)
            and self.manufacturer is None
            and self.ip_address
            and self.hass
        ):
            with contextlib.suppress(Exception):
                from ..protocol.upnp import VidaaUpnpClient

                upnp = VidaaUpnpClient(
                    self.ip_address,
                    session=async_get_clientsession(self.hass),
                )
                try:
                    upnp_desc = await upnp.async_get_device_fingerprint(timeout=1.5)
                finally:
                    await upnp.close()
                detected = upnp_desc.get("brand") or upnp_desc.get("manufacturer")
                if detected:
                    detected_brand = normalize_brand_code(detected)
                    raw_mfg = upnp_desc.get("manufacturer")
                    if raw_mfg and raw_mfg.strip().lower() not in GENERIC_MANUFACTURERS:
                        self.manufacturer = BRAND_MAP.get(raw_mfg.strip().lower(), raw_mfg.strip())
                    elif detected_brand in BRAND_MAP:
                        self.manufacturer = BRAND_MAP[detected_brand]

        effective_brand = (
            detected_brand if self.brand == DEFAULT_BRAND_OPTION else (detected_brand or self.brand)
        ) or DEFAULT_BRAND

        await self._async_disconnect_existing_client()
        if self.use_ssl and not (self.certfile and self.keyfile):
            await self._async_resolve_ssl_certs()
        session = async_get_clientsession(self.hass) if self.hass else None
        client_cls = _get_client_class()
        client = client_cls(
            self.ip_address or "",
            self.mac_address,
            auth_profile=self.auth_profile,
            certfile=self.certfile if self.use_ssl else None,
            keyfile=self.keyfile if self.use_ssl else None,
            use_ssl=self.use_ssl,
            brand=effective_brand,
            session=session,
        )
        client._loop = self.hass.loop
        self.client = client

        if self.auth_profile == "auto":
            probe = await client.async_probe_auth_methods(1.5)
            if (
                probe.get("legacy_static", {}).get("supported")
                and not probe.get("modern_dynamic", {}).get("supported")
                and not probe.get("middle_dynamic", {}).get("supported")
                and not probe.get("standard_dynamic", {}).get("supported")
            ):
                self.auth_profile = "legacy"
                client.auth_profile = "legacy"

        await client.async_start_auth()
        if client.brand and client.brand != effective_brand:
            effective_brand = client.brand
            if effective_brand in BRAND_MAP:
                self.manufacturer = BRAND_MAP[effective_brand]
        self.brand = effective_brand

        if self.auth_profile in ("legacy", "static"):
            return await self._async_static_pairing_step(is_reauth, reauth_reason)

        return await self.async_step_auth()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Handle manual user IP configuration step."""
        errors: dict[str, str] = {}
        if user_input is not None:
            data = unwrap_section_data(user_input)
            normalized_ip = normalize_ip_address(data.get(CONF_IP_ADDRESS))
            if not normalized_ip:
                errors[CONF_IP_ADDRESS] = "invalid_ip"
            else:
                self.ip_address = normalized_ip
                self.auth_profile = data.get(CONF_AUTH_PROFILE, DEFAULT_AUTH_PROFILE)
                if CONF_BRAND in data:
                    self.brand_profile = data[CONF_BRAND]
                    self.brand = data[CONF_BRAND]
                    if self.brand in BRAND_MAP:
                        self.manufacturer = BRAND_MAP[self.brand]
                self.mac_address = await async_resolve_mac(self.hass, self.ip_address)

                if self.auth_profile in ("legacy", "static"):
                    # Legacy static profiles support TLS without client certificates
                    has_certs = await self._async_resolve_ssl_certs()
                    if not has_certs:
                        self.certfile = None
                        self.keyfile = None
                    try:
                        return await self._async_init_client_and_auth()
                    except AbortFlow:
                        raise
                    except Exception as e:
                        _LOGGER.warning("[%s] Failed to connect or initiate auth with TV: %s", self.ip_address, e)
                        errors["base"] = "cannot_connect"
                else:
                    if await self._async_resolve_ssl_certs():
                        try:
                            return await self._async_init_client_and_auth()
                        except AbortFlow:
                            raise
                        except ssl.SSLError as e:
                            _LOGGER.warning(
                                "[%s] SSL handshake failed with existing certificates: %s", self.ip_address, e
                            )
                            self.certfile = None
                            self.keyfile = None
                            self._upload_error = "invalid_ssl_cert"
                            return await self.async_step_upload()
                        except Exception as e:
                            _LOGGER.warning("[%s] Failed to connect or initiate auth with TV: %s", self.ip_address, e)
                            errors["base"] = "cannot_connect"
                    else:
                        return await self.async_step_upload()

        try:
            from homeassistant.data_entry_flow import section

            schema = vol.Schema(
                {
                    vol.Required(CONF_IP_ADDRESS): str,
                    vol.Optional("advanced_options"): section(
                        cast(
                            Any,
                            vol.Schema(
                                {
                                    vol.Optional(CONF_BRAND, default=DEFAULT_BRAND_OPTION): BRAND_SELECTOR,
                                    vol.Optional(
                                        CONF_AUTH_PROFILE, default=DEFAULT_AUTH_PROFILE
                                    ): AUTH_PROFILE_SELECTOR,
                                }
                            ),
                        ),
                        {"collapsed": True},
                    ),
                }
            )
        except (ImportError, AttributeError):
            schema = vol.Schema(
                {
                    vol.Required(CONF_IP_ADDRESS): str,
                    vol.Optional(CONF_BRAND, default=DEFAULT_BRAND_OPTION): BRAND_SELECTOR,
                    vol.Optional(CONF_AUTH_PROFILE, default=DEFAULT_AUTH_PROFILE): AUTH_PROFILE_SELECTOR,
                }
            )

        return self.async_show_form(
            step_id="user",
            data_schema=cast(Any, schema),
            errors=errors,
        )

    async def async_step_options(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Allow configuring initial options during setup."""
        picture_supported = (
            bool(getattr(self.client, "picture_settings", None)) if self.client else DEFAULT_ENABLE_PICTURE_CONTROLS
        )
        sound_supported = (
            bool(getattr(self.client, "sound_settings", None)) if self.client else DEFAULT_ENABLE_SOUND_CONTROLS
        )

        if user_input is not None and self.client:
            entry_data = self._get_client_auth_data()

            await self.client.async_disconnect()
            self.client = None

            default_title = f"{BRAND_MAP.get(self.brand, 'VIDAA')} TV ({self.ip_address})"
            return self.async_create_entry(
                title=self.discovered_title or default_title,
                data=entry_data,
                options=build_entry_options(user_input, picture_supported, sound_supported),
            )

        return self.async_show_form(
            step_id="options",
            data_schema=cast(Any, build_options_schema(picture_supported, sound_supported)),
        )

    @callback
    def async_remove(self) -> None:
        """Clean up running flow client when config flow is aborted or closed."""
        if self.client:
            client = self.client
            self.client = None
            if hasattr(self, "hass") and self.hass:
                task = self.hass.async_create_background_task(
                    client.async_disconnect(),
                    "vidaa_config_flow_remove",
                )

                def _done_callback(fut: Any) -> None:
                    if not fut.cancelled() and fut.exception():
                        _LOGGER.debug("Error disconnecting client on flow remove: %s", fut.exception())

                task.add_done_callback(_done_callback)
            else:
                try:
                    loop = asyncio.get_running_loop()
                    self._remove_task = loop.create_task(client.async_disconnect())
                except RuntimeError:
                    if hasattr(client, "disconnect"):
                        client.disconnect()
