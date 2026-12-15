"""Options flow handler for VIDAA Smart TV."""

from __future__ import annotations

import logging
import re
from typing import TYPE_CHECKING, Any, cast

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.helpers.device_registry import format_mac

from ..const import (
    CONF_ENABLE_MQTT,
    CONF_ENABLE_WOL,
    CONF_MAC_ADDRESS,
    CONF_SECONDARY_MAC_ADDRESS,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_ENABLE_WOL,
)
from ..mqtt import is_mqtt_available
from .options_mqtt import OptionsMqttMixin
from .options_playback import OptionsPlaybackMixin
from .options_security import (
    OptionsSecurityMixin,
    check_certs_exist,
    extract_and_install_certs,
    validate_ssl_certs,
)

_LOGGER = logging.getLogger(__name__)


if TYPE_CHECKING:
    _OptionsFlowBaseClass = config_entries.OptionsFlow
else:
    _OptionsFlowBaseClass = getattr(config_entries, "OptionsFlowWithReload", config_entries.OptionsFlow)


class VidaaOptionsFlowHandler(OptionsSecurityMixin, OptionsMqttMixin, OptionsPlaybackMixin, _OptionsFlowBaseClass):
    """Handle categorized VIDAA options with intuitive menu navigation."""

    def __init__(self, config_entry: config_entries.ConfigEntry | None = None) -> None:
        """Initialize options flow handler."""
        self._test_config_entry = config_entry

    @property
    def config_entry(self) -> config_entries.ConfigEntry:
        """Return the config entry, supporting test injection or HA property."""
        if self._test_config_entry is not None:
            return self._test_config_entry
        return super().config_entry

    @config_entry.setter
    def config_entry(self, value: config_entries.ConfigEntry) -> None:
        """Allow setting config_entry in test environments."""
        self._test_config_entry = value

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Present categorized options menu."""
        menu_options = [
            "power_network",
            "playback_sources",
            "features_remote",
            "security",
        ]
        if is_mqtt_available(getattr(self, "hass", None)) or bool(
            self.config_entry.options.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT)
        ):
            menu_options.append("mqtt")
        return self.async_show_menu(
            step_id="init",
            menu_options=menu_options,
        )

    async def async_step_power_network(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        """Power, Wake-on-LAN and network options."""
        errors: dict[str, str] = {}
        options = self.config_entry.options
        data = self.config_entry.data

        primary_mac = data.get(CONF_MAC_ADDRESS) or ""

        if user_input is not None:
            raw_sec_mac = (user_input.get(CONF_SECONDARY_MAC_ADDRESS) or "").strip()
            if raw_sec_mac:
                cleaned_mac = format_mac(raw_sec_mac)
                if not re.match(r"^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$", cleaned_mac):
                    errors[CONF_SECONDARY_MAC_ADDRESS] = "invalid_mac"
                else:
                    user_input[CONF_SECONDARY_MAC_ADDRESS] = cleaned_mac.lower()
            else:
                user_input[CONF_SECONDARY_MAC_ADDRESS] = ""

            if not errors:
                updated_options = {**self.config_entry.options, **user_input}
                return self.async_create_entry(title="", data=updated_options)

        current_sec_mac = options.get(CONF_SECONDARY_MAC_ADDRESS)
        if not current_sec_mac:
            current_sec_mac = data.get(CONF_SECONDARY_MAC_ADDRESS)

        if not current_sec_mac:
            rt_data = getattr(self.config_entry, "runtime_data", None)
            client = getattr(rt_data, "client", None) if rt_data else None
            if client:
                wifi, eth = getattr(client, "mac_wifi", None), getattr(client, "mac_ethernet", None)
                if wifi and eth and wifi != eth:
                    current_sec_mac = eth if primary_mac == wifi else wifi
                elif wifi and wifi != primary_mac:
                    current_sec_mac = wifi
                elif eth and eth != primary_mac:
                    current_sec_mac = eth

        return self.async_show_form(
            step_id="power_network",
            data_schema=cast(
                Any,
                vol.Schema(
                    {
                        vol.Optional(
                            CONF_ENABLE_WOL,
                            default=options.get(CONF_ENABLE_WOL, DEFAULT_ENABLE_WOL),
                        ): bool,
                        vol.Optional(
                            CONF_SECONDARY_MAC_ADDRESS,
                            default=current_sec_mac or "",
                        ): str,
                    }
                ),
            ),
            description_placeholders={"primary_mac": primary_mac or "Unknown"},
            errors=errors,
        )

    # --------------------------------------------------------------------------
    # Backward compatibility aliases
    # --------------------------------------------------------------------------
    async def async_step_general(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self.async_step_power_network(user_input)

    async def async_step_sources(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self.async_step_playback_sources(user_input)

    async def async_step_picture_sound(
        self, user_input: dict[str, Any] | None = None
    ) -> config_entries.ConfigFlowResult:
        return await self.async_step_features_remote(user_input)

    async def async_step_remote_keys(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        return await self.async_step_features_remote(user_input)


# Backwards-compatible alias during migration
HisenseVidaaOptionsFlowHandler = VidaaOptionsFlowHandler

__all__ = [
    "HisenseVidaaOptionsFlowHandler",
    "VidaaOptionsFlowHandler",
    "check_certs_exist",
    "extract_and_install_certs",
    "validate_ssl_certs",
]
