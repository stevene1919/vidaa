"""MQTT bridge options flow mixin for VIDAA Smart TV."""

from __future__ import annotations

import contextlib
from collections.abc import Mapping
from typing import Any, cast

import voluptuous as vol
from homeassistant import config_entries

from ..const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_DISCOVERY,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_MQTT_ALLOW_COMMANDS,
    DEFAULT_MQTT_DISCOVERY,
    DEFAULT_MQTT_INDIVIDUAL_TOPICS,
    DOMAIN,
)
from ..mqtt import default_topic_prefix, is_mqtt_available, validate_topic_prefix
from ._types import _OptionsAttrBase

__all__ = ["OptionsMqttMixin"]


class OptionsMqttMixin(_OptionsAttrBase):
    """Mixin providing Home Assistant MQTT bridge configuration for options flow."""

    def _find_duplicate_topic_prefix(self, prefix: str) -> bool:
        """Return True if another VIDAA entry has MQTT enabled with the same topic prefix."""
        hass = getattr(self, "hass", None)
        config_entries_mgr = getattr(hass, "config_entries", None) if hass is not None else None
        if config_entries_mgr is None or not hasattr(config_entries_mgr, "async_entries"):
            return False

        entries = config_entries_mgr.async_entries(DOMAIN)
        if not isinstance(entries, (list, tuple, set)):
            return False

        own_id = getattr(self.config_entry, "entry_id", None)
        for other in entries:
            other_id = getattr(other, "entry_id", None)
            if other_id == own_id:
                continue
            other_opts = getattr(other, "options", None)
            if not isinstance(other_opts, Mapping):
                continue
            if not bool(other_opts.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT)):
                continue
            other_prefix = validate_topic_prefix(other_opts.get(CONF_MQTT_TOPIC_PREFIX)) or default_topic_prefix(
                getattr(other, "title", None),
                other_id,
            )
            if other_prefix == prefix:
                return True
        return False

    async def async_step_mqtt(self, user_input: dict[str, Any] | None = None) -> config_entries.ConfigFlowResult:
        """Configure optional bidirectional Home Assistant MQTT bridge."""
        errors: dict[str, str] = {}
        options = self.config_entry.options
        fallback_prefix = default_topic_prefix(
            getattr(self.config_entry, "title", None),
            getattr(self.config_entry, "entry_id", None),
        )
        current_prefix = options.get(CONF_MQTT_TOPIC_PREFIX) or fallback_prefix

        if user_input is not None:
            enable_mqtt = bool(user_input.get(CONF_ENABLE_MQTT, False))
            raw_prefix = user_input.get(CONF_MQTT_TOPIC_PREFIX, current_prefix)
            validated = validate_topic_prefix(raw_prefix)
            if not enable_mqtt:
                user_input[CONF_MQTT_TOPIC_PREFIX] = validated or current_prefix
                updated_options = {**options, **user_input}
                await self._async_maybe_clear_discovery(options, updated_options)
                return self.async_create_entry(title="", data=updated_options)
            if validated is None:
                errors[CONF_MQTT_TOPIC_PREFIX] = "invalid_mqtt_topic"
            elif self._find_duplicate_topic_prefix(validated):
                errors[CONF_MQTT_TOPIC_PREFIX] = "duplicate_mqtt_topic"
            else:
                user_input[CONF_MQTT_TOPIC_PREFIX] = validated
                updated_options = {**options, **user_input}
                await self._async_maybe_clear_discovery(options, updated_options)
                return self.async_create_entry(title="", data=updated_options)

        mqtt_active = is_mqtt_available(getattr(self, "hass", None))
        mqtt_status = (
            "Home Assistant MQTT integration is active."
            if mqtt_active
            else "Warning: Home Assistant's MQTT integration is not currently loaded. "
            "Configure MQTT in Home Assistant or disable the bridge below."
        )

        return self.async_show_form(
            step_id="mqtt",
            data_schema=cast(
                Any,
                vol.Schema(
                    {
                        vol.Optional(
                            CONF_ENABLE_MQTT,
                            default=bool(options.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT)),
                        ): bool,
                        vol.Optional(
                            CONF_MQTT_TOPIC_PREFIX,
                            default=str(user_input.get(CONF_MQTT_TOPIC_PREFIX, current_prefix))
                            if user_input is not None
                            else str(current_prefix),
                        ): str,
                        vol.Optional(
                            CONF_MQTT_ALLOW_COMMANDS,
                            default=bool(options.get(CONF_MQTT_ALLOW_COMMANDS, DEFAULT_MQTT_ALLOW_COMMANDS)),
                        ): bool,
                        vol.Optional(
                            CONF_MQTT_INDIVIDUAL_TOPICS,
                            default=bool(options.get(CONF_MQTT_INDIVIDUAL_TOPICS, DEFAULT_MQTT_INDIVIDUAL_TOPICS)),
                        ): bool,
                        vol.Optional(
                            CONF_MQTT_DISCOVERY,
                            default=bool(options.get(CONF_MQTT_DISCOVERY, DEFAULT_MQTT_DISCOVERY)),
                        ): bool,
                    }
                ),
            ),
            description_placeholders={"mqtt_status": mqtt_status},
            errors=errors,
        )

    async def _async_maybe_clear_discovery(
        self,
        old_options: Mapping[str, Any],
        new_options: Mapping[str, Any],
    ) -> None:
        """Clear retained MQTT discovery topics when discovery or bridge is disabled."""
        was_enabled = bool(old_options.get(CONF_MQTT_DISCOVERY, DEFAULT_MQTT_DISCOVERY))
        now_enabled = bool(new_options.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT)) and bool(
            new_options.get(CONF_MQTT_DISCOVERY, DEFAULT_MQTT_DISCOVERY)
        )
        if not was_enabled or now_enabled:
            return
        rt_data = getattr(self.config_entry, "runtime_data", None)
        bridge = getattr(rt_data, "mqtt_bridge", None) if rt_data is not None else None
        if bridge is not None and hasattr(bridge, "async_clear_discovery"):
            with contextlib.suppress(Exception):
                await bridge.async_clear_discovery()
