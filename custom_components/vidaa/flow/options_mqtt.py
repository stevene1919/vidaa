"""MQTT bridge options flow mixin for VIDAA Smart TV."""

from __future__ import annotations

from typing import Any, cast

import voluptuous as vol
from homeassistant import config_entries

from ..const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_MQTT_ALLOW_COMMANDS,
    DEFAULT_MQTT_INDIVIDUAL_TOPICS,
)
from ..mqtt import default_topic_prefix, validate_topic_prefix
from ._types import _OptionsAttrBase

__all__ = ["OptionsMqttMixin"]


class OptionsMqttMixin(_OptionsAttrBase):
    """Mixin providing Home Assistant MQTT bridge configuration for options flow."""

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
            raw_prefix = user_input.get(CONF_MQTT_TOPIC_PREFIX, current_prefix)
            validated = validate_topic_prefix(raw_prefix)
            if validated is None:
                errors[CONF_MQTT_TOPIC_PREFIX] = "invalid_mqtt_topic"
            else:
                user_input[CONF_MQTT_TOPIC_PREFIX] = validated
                updated_options = {**options, **user_input}
                return self.async_create_entry(title="", data=updated_options)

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
                    }
                ),
            ),
            errors=errors,
        )
