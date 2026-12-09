"""Client initialization and device discovery helpers for VIDAA user config flow."""

from __future__ import annotations

import contextlib
import sys
from typing import Any, cast

from homeassistant import config_entries
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from ..client import VidaaClient
from ..const import (
    BRAND_MAP,
    DEFAULT_BRAND,
    DEFAULT_BRAND_OPTION,
    GENERIC_MANUFACTURERS,
)
from ..protocol import normalize_brand_code
from ._types import _FlowAttrBase
from .helpers import (
    async_disconnect_existing_client,
    async_discover_device_details,
    async_probe_device_capabilities,
    async_resolve_mac,
    collect_client_auth_data,
)
from .isolation import find_conflicting_entry


def _get_client_class() -> type[VidaaClient]:
    cf = sys.modules.get("custom_components.vidaa.config_flow") or sys.modules.get(
        "custom_components.hisense_vidaa.config_flow"
    )
    if cf and hasattr(cf, "VidaaClient"):
        return cast(type[VidaaClient], cf.VidaaClient)
    return VidaaClient


class UserFlowHelpersMixin(_FlowAttrBase):
    """Mixin providing device discovery and client auth bootstrap helpers."""

    async def _async_discover_device_name(self) -> None:
        """Discovers friendly device name and model info from UPnP/DLNA."""
        user_mod = sys.modules.get("custom_components.vidaa.flow.user")
        fn_discover = getattr(user_mod, "async_discover_device_details", async_discover_device_details)
        details = await fn_discover(self.hass, self.client, self.ip_address)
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
            user_mod = sys.modules.get("custom_components.vidaa.flow.user")
            fn_resolve = getattr(user_mod, "async_resolve_mac", async_resolve_mac)
            self.mac_address = await fn_resolve(self.hass, self.ip_address)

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
