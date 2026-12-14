"""Event-based device triggers (app change, source change, MQTT link status) for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.const import ATTR_DEVICE_ID, CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo

from ..const import DOMAIN
from ..helpers import async_get_device_entry_by_device_id

if TYPE_CHECKING:
    from homeassistant.core import Event

    from .. import VidaaConfigEntry
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)

EVENT_DEVICE_TRIGGER = f"{DOMAIN}_device_trigger"

TRIGGER_ACTIVE_APP_CHANGED = "active_app_changed"
TRIGGER_INPUT_SOURCE_CHANGED = "input_source_changed"
TRIGGER_MQTT_CONNECTION_LOST = "mqtt_connection_lost"
TRIGGER_MQTT_CONNECTION_RESTORED = "mqtt_connection_restored"

DEVICE_EVENT_TRIGGER_TYPES: frozenset[str] = frozenset(
    {
        TRIGGER_ACTIVE_APP_CHANGED,
        TRIGGER_INPUT_SOURCE_CHANGED,
        TRIGGER_MQTT_CONNECTION_LOST,
        TRIGGER_MQTT_CONNECTION_RESTORED,
    }
)
TRIGGERS_WITH_TO_FILTER: frozenset[str] = frozenset(
    {
        TRIGGER_ACTIVE_APP_CHANGED,
        TRIGGER_INPUT_SOURCE_CHANGED,
    }
)

__all__ = [
    "DEVICE_EVENT_TRIGGER_TYPES",
    "EVENT_DEVICE_TRIGGER",
    "TRIGGERS_WITH_TO_FILTER",
    "TRIGGER_ACTIVE_APP_CHANGED",
    "TRIGGER_INPUT_SOURCE_CHANGED",
    "TRIGGER_MQTT_CONNECTION_LOST",
    "TRIGGER_MQTT_CONNECTION_RESTORED",
    "async_attach_device_event_trigger",
    "async_get_device_event_description",
    "get_device_event_triggers",
    "register_device_trigger_hooks",
]


def get_device_event_triggers(device_id: str) -> list[dict[str, str]]:
    """Return UI device trigger definitions for app, source, and MQTT connection events."""
    return [
        {
            CONF_PLATFORM: "device",
            CONF_DEVICE_ID: device_id,
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: trigger_type,
        }
        for trigger_type in (
            TRIGGER_ACTIVE_APP_CHANGED,
            TRIGGER_INPUT_SOURCE_CHANGED,
            TRIGGER_MQTT_CONNECTION_LOST,
            TRIGGER_MQTT_CONNECTION_RESTORED,
        )
    ]


@callback
def async_get_device_event_description(hass: HomeAssistant, device_id: str, trigger_type: str) -> str:
    """Return a human-readable description for a device event trigger."""
    name = "VIDAA TV"
    with contextlib.suppress(ValueError):
        device = async_get_device_entry_by_device_id(hass, device_id)
        name = str(getattr(device, "name_by_user", None) or getattr(device, "name", None) or name)
    return f"{DOMAIN} {trigger_type} trigger for {name}"


def _resolve_entry_device_id(hass: HomeAssistant, entry_id: str) -> str | None:
    with contextlib.suppress(Exception):
        dev_reg = dr.async_get(hass)
        device = None
        if hasattr(dev_reg, "async_get_device_by_identifier"):
            device = dev_reg.async_get_device_by_identifier((DOMAIN, entry_id), entry_id)
        if device is None and hasattr(dev_reg, "async_get_device"):
            device = dev_reg.async_get_device(identifiers={(DOMAIN, entry_id)})
        if device is not None:
            dev_id = getattr(device, "id", None)
            return str(dev_id) if dev_id else None
    return None


def register_device_trigger_hooks(hass: HomeAssistant, entry: VidaaConfigEntry, client: VidaaClient) -> None:
    """Attach client callbacks that fire Home Assistant device trigger events on transitions."""
    last_app: list[str | None] = [getattr(client, "current_app", None)]
    last_source: list[str | None] = [getattr(client, "current_source", None)]
    last_connected: list[bool] = [bool(getattr(client, "connected", False))]
    cached_device_id: list[str | None] = [None]

    def _fire(trigger_type: str, **payload: Any) -> None:
        bus = getattr(hass, "bus", None)
        if bus is None or not hasattr(bus, "async_fire"):
            return
        if cached_device_id[0] is None:
            cached_device_id[0] = _resolve_entry_device_id(hass, entry.entry_id)
        if not cached_device_id[0]:
            return
        event_data: dict[str, Any] = {
            ATTR_DEVICE_ID: cached_device_id[0],
            CONF_TYPE: trigger_type,
            **payload,
        }
        with contextlib.suppress(Exception):
            bus.async_fire(EVENT_DEVICE_TRIGGER, event_data)

    def _on_state_change(_data: Any = None) -> None:
        cur_app = getattr(client, "current_app", None)
        cur_source = getattr(client, "current_source", None)
        if cur_app != last_app[0]:
            prev_app = last_app[0]
            last_app[0] = cur_app
            _fire(TRIGGER_ACTIVE_APP_CHANGED, from_app=prev_app, to_app=cur_app)
        if cur_source != last_source[0]:
            prev_source = last_source[0]
            last_source[0] = cur_source
            _fire(TRIGGER_INPUT_SOURCE_CHANGED, from_source=prev_source, to_source=cur_source)

    def _on_connected(*_args: Any) -> None:
        if not last_connected[0]:
            last_connected[0] = True
            _fire(TRIGGER_MQTT_CONNECTION_RESTORED)

    def _on_disconnected(*_args: Any) -> None:
        if last_connected[0]:
            last_connected[0] = False
            _fire(TRIGGER_MQTT_CONNECTION_LOST)

    client.register_state_callback(_on_state_change)
    client.register_connected_callback(_on_connected)
    client.register_disconnected_callback(_on_disconnected)
    entry.async_on_unload(lambda: client.unregister_state_callback(_on_state_change))
    entry.async_on_unload(lambda: client.unregister_connected_callback(_on_connected))
    entry.async_on_unload(lambda: client.unregister_disconnected_callback(_on_disconnected))


async def async_attach_device_event_trigger(
    hass: HomeAssistant,
    config: dict[str, Any],
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Listen for VIDAA device trigger bus events matching device_id, type, and optional target."""
    device_id = str(config[CONF_DEVICE_ID])
    trigger_type = str(config[CONF_TYPE])
    raw_to = config.get("to")
    target_to = str(raw_to).strip().lower() if isinstance(raw_to, str) and raw_to.strip() else None
    trigger_data = trigger_info.get("trigger_data", {}) if isinstance(trigger_info, dict) else {}
    description = async_get_device_event_description(hass, device_id, trigger_type)

    @callback
    def _handle_event(event: Event) -> None:
        data = getattr(event, "data", None)
        if not isinstance(data, dict):
            return
        if data.get(ATTR_DEVICE_ID) != device_id or data.get(CONF_TYPE) != trigger_type:
            return
        if target_to is not None:
            actual_val = data.get("to_app") if trigger_type == TRIGGER_ACTIVE_APP_CHANGED else data.get("to_source")
            if str(actual_val or "").strip().lower() != target_to:
                return

        variables: dict[str, Any] = {
            **trigger_data,
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_TYPE: trigger_type,
            ATTR_DEVICE_ID: device_id,
            "description": description,
            **{k: v for k, v in data.items() if k not in (ATTR_DEVICE_ID, CONF_TYPE)},
        }
        payload = {"trigger": variables}
        context = getattr(event, "context", None)

        res = action(payload, context)
        if asyncio.iscoroutine(res):
            hass.async_create_task(res)

    return hass.bus.async_listen(EVENT_DEVICE_TRIGGER, _handle_event)
