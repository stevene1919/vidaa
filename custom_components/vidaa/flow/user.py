"""User step and initial setup mixin for VIDAA config flow."""

from __future__ import annotations

import asyncio
import logging
import ssl
from typing import Any, cast

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.data_entry_flow import AbortFlow

from ..const import (
    AUTH_PROFILE_SELECTOR,
    BRAND_MAP,
    BRAND_SELECTOR,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_IP_ADDRESS,
    DEFAULT_AUTH_PROFILE,
    DEFAULT_BRAND_OPTION,
    DEFAULT_ENABLE_PICTURE_CONTROLS,
    DEFAULT_ENABLE_SOUND_CONTROLS,
)
from .helpers import (
    async_discover_device_details,
    async_resolve_mac,
    build_entry_options,
    build_options_schema,
    normalize_ip_address,
    unwrap_section_data,
)
from .user_helpers import UserFlowHelpersMixin

_LOGGER = logging.getLogger(__name__)

__all__ = ["UserFlowMixin", "async_discover_device_details", "async_resolve_mac"]


class UserFlowMixin(UserFlowHelpersMixin):
    """Mixin for user-initiated setup, authentication, and option steps."""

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
