"""Provides device automations for control of VIDAA Smart TV."""

from __future__ import annotations

import voluptuous as vol
from homeassistant.components.device_automation import (
    DEVICE_TRIGGER_BASE_SCHEMA,
    InvalidDeviceAutomationConfig,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_DEVICE_ID, CONF_DEVICE_ID, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.trigger import (
    PluggableAction,
    TriggerActionType,
    TriggerInfo,
)
from homeassistant.helpers.typing import ConfigType

from .const import DOMAIN
from .helpers import async_get_device_entry_by_device_id
from .triggers.device_events import (
    DEVICE_EVENT_TRIGGER_TYPES,
    TRIGGERS_WITH_TO_FILTER,
    async_attach_device_event_trigger,
    get_device_event_triggers,
)
from .triggers.turn_on import (
    LEGACY_PLATFORM_TYPE,
    PLATFORM_TYPE as TURN_ON_PLATFORM_TYPE,
    async_get_turn_on_description,
    async_get_turn_on_trigger,
)

TRIGGER_TYPES = {TURN_ON_PLATFORM_TYPE, LEGACY_PLATFORM_TYPE, *DEVICE_EVENT_TRIGGER_TYPES}
TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(TRIGGER_TYPES),
        vol.Optional("to"): str,
    }
)


async def async_validate_trigger_config(hass: HomeAssistant, config: ConfigType) -> ConfigType:
    """Validate config."""
    config = TRIGGER_SCHEMA(config)

    if config[CONF_TYPE] in TRIGGER_TYPES:
        device_id = config[CONF_DEVICE_ID]
        try:
            device = async_get_device_entry_by_device_id(hass, device_id)
        except ValueError as err:
            raise InvalidDeviceAutomationConfig(
                translation_domain=DOMAIN,
                translation_key="device_not_valid",
                translation_placeholders={"device_id": device_id},
            ) from err

        config_entry = None
        if hasattr(dr, "async_get_device_and_config_entry_for_domain"):
            _, config_entry = dr.async_get_device_and_config_entry_for_domain(hass, device.id, domain=DOMAIN)
        else:
            dev_reg = dr.async_get(hass)
            dev = dev_reg.async_get(device_id) if hasattr(dev_reg, "async_get") else None
            if dev:
                for entry_id in getattr(dev, "config_entries", []):
                    entry = hass.config_entries.async_get_entry(entry_id)
                    if entry and getattr(entry, "domain", None) == DOMAIN:
                        config_entry = entry
                        break

        if config_entry is None:
            raise InvalidDeviceAutomationConfig(
                translation_domain=DOMAIN,
                translation_key="device_not_valid",
                translation_placeholders={"device_id": device.id},
            )
        if config_entry.state is not ConfigEntryState.LOADED:
            raise InvalidDeviceAutomationConfig(
                translation_domain=DOMAIN,
                translation_key="device_config_entry_not_loaded",
                translation_placeholders={"device_id": device.id},
            )

    return config


async def async_get_triggers(_hass: HomeAssistant, device_id: str) -> list[dict[str, str]]:
    """List device triggers for device."""
    return [async_get_turn_on_trigger(device_id), *get_device_event_triggers(device_id)]


async def async_get_trigger_capabilities(_hass: HomeAssistant, config: ConfigType) -> dict[str, vol.Schema]:
    """Return extra capability fields for device triggers supporting optional target filters."""
    if config.get(CONF_TYPE) in TRIGGERS_WITH_TO_FILTER:
        return {"extra_fields": vol.Schema({vol.Optional("to"): str})}
    return {}


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach a trigger."""
    trigger_type = config[CONF_TYPE]
    if trigger_type in (TURN_ON_PLATFORM_TYPE, LEGACY_PLATFORM_TYPE):
        device_id = config[CONF_DEVICE_ID]
        trigger_data = trigger_info.get("trigger_data", {}) if isinstance(trigger_info, dict) else {}
        variables = {
            **trigger_data,
            CONF_PLATFORM: trigger_type,
            ATTR_DEVICE_ID: device_id,
            "description": async_get_turn_on_description(hass, device_id),
        }
        return PluggableAction.async_attach_trigger(
            hass, async_get_turn_on_trigger(device_id), action, {"trigger": variables}
        )
    if trigger_type in DEVICE_EVENT_TRIGGER_TYPES:
        return await async_attach_device_event_trigger(hass, config, action, trigger_info)

    raise HomeAssistantError(
        translation_domain=DOMAIN,
        translation_key="unhandled_trigger_type",
        translation_placeholders={"trigger_type": trigger_type},
    )
