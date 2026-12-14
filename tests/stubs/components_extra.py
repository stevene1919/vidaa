"""Extended mock stubs for Home Assistant component modules (switch, select, number, etc.)."""

from __future__ import annotations

import sys
import types
from contextlib import contextmanager
from pathlib import Path

import voluptuous as vol


def register_extra_components(components: types.ModuleType) -> None:
    """Register notify, switch, select, number, device_automation, file_upload, and mqtt component stubs."""
    # media_player SearchMedia / SearchMediaQuery stubs
    mp_mod = getattr(components, "media_player", None) or sys.modules.get("homeassistant.components.media_player")
    if mp_mod is not None:

        class SearchMedia:
            def __init__(self, *, result, version: int = 1) -> None:
                self.version = version
                self.result = list(result)

            def as_dict(self, *, parent: bool = True) -> dict[str, object]:
                return {"result": [item for item in self.result]}

        class SearchMediaQuery:
            def __init__(
                self,
                *,
                search_query: str,
                media_content_type: str | None = None,
                media_content_id: str | None = None,
                media_filter_classes: list[str] | None = None,
            ) -> None:
                self.search_query = search_query
                self.media_content_type = media_content_type
                self.media_content_id = media_content_id
                self.media_filter_classes = media_filter_classes

        mp_mod.SearchMedia = SearchMedia
        mp_mod.SearchMediaQuery = SearchMediaQuery

    # notify
    notify = types.ModuleType("homeassistant.components.notify")

    class NotifyEntity:
        _attr_has_entity_name = True

        def async_write_ha_state(self):
            pass

    notify.NotifyEntity = NotifyEntity
    components.notify = notify
    sys.modules["homeassistant.components.notify"] = notify

    # switch
    switch = types.ModuleType("homeassistant.components.switch")

    class SwitchEntity:
        _attr_has_entity_name = True
        _attr_should_poll = False

        def schedule_update_ha_state(self):
            pass

        def async_write_ha_state(self):
            pass

        @property
        def is_on(self):
            return getattr(self, "_attr_is_on", False)

    class SwitchDeviceClass:
        SWITCH = "switch"

    switch.SwitchEntity = SwitchEntity
    switch.SwitchDeviceClass = SwitchDeviceClass
    components.switch = switch
    sys.modules["homeassistant.components.switch"] = switch

    # select
    select = types.ModuleType("homeassistant.components.select")

    class SelectEntity:
        _attr_has_entity_name = True
        _attr_should_poll = False

        def schedule_update_ha_state(self):
            pass

        def async_write_ha_state(self):
            pass

        @property
        def current_option(self):
            return getattr(self, "_attr_current_option", None)

        @property
        def options(self):
            return getattr(self, "_attr_options", [])

    select.SelectEntity = SelectEntity
    components.select = select
    sys.modules["homeassistant.components.select"] = select

    # number
    number = types.ModuleType("homeassistant.components.number")

    class NumberMode:
        AUTO = "auto"
        BOX = "box"
        SLIDER = "slider"

    class NumberEntity:
        _attr_has_entity_name = True
        _attr_should_poll = False

        def schedule_update_ha_state(self):
            pass

        def async_write_ha_state(self):
            pass

        @property
        def native_value(self):
            return getattr(self, "_attr_native_value", None)

        @property
        def native_min_value(self):
            return getattr(self, "_attr_native_min_value", 0.0)

        @property
        def native_max_value(self):
            return getattr(self, "_attr_native_max_value", 100.0)

        @property
        def native_step(self):
            return getattr(self, "_attr_native_step", 1.0)

        @property
        def mode(self):
            return getattr(self, "_attr_mode", NumberMode.AUTO)

    number.NumberEntity = NumberEntity
    number.NumberMode = NumberMode
    components.number = number
    sys.modules["homeassistant.components.number"] = number

    # device_automation
    device_automation = types.ModuleType("homeassistant.components.device_automation")

    class InvalidDeviceAutomationConfig(Exception):
        def __init__(self, *args, **kwargs):
            super().__init__(*args)
            self.kwargs = kwargs

    DEVICE_TRIGGER_BASE_SCHEMA = vol.Schema(
        {
            vol.Required("platform"): "device",
            vol.Required("domain"): str,
            vol.Required("device_id"): str,
        }
    )
    device_automation.InvalidDeviceAutomationConfig = InvalidDeviceAutomationConfig
    device_automation.DEVICE_TRIGGER_BASE_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA
    components.device_automation = device_automation
    sys.modules["homeassistant.components.device_automation"] = device_automation

    # file_upload
    file_upload = types.ModuleType("homeassistant.components.file_upload")

    @contextmanager
    def process_uploaded_file(hass, file_id):
        yield Path(file_id)

    file_upload.process_uploaded_file = process_uploaded_file
    components.file_upload = file_upload
    sys.modules["homeassistant.components.file_upload"] = file_upload

    # mqtt
    mqtt = types.ModuleType("homeassistant.components.mqtt")

    class ReceiveMessage:
        def __init__(self, topic: str, payload: bytes | str, qos: int = 0, retain: bool = False) -> None:
            self.topic = topic
            self.payload = payload
            self.qos = qos
            self.retain = retain

    async def mqtt_async_publish(hass, topic, payload, qos=0, retain=False, encoding="utf-8", **_kwargs):
        return None

    async def mqtt_async_subscribe(hass, topic, msg_callback, qos=0, encoding="utf-8"):
        return lambda: None

    async def mqtt_async_wait_for_mqtt_client(hass):
        return True

    def mqtt_async_subscribe_connection_status(hass, connection_status_callback):
        return lambda: None

    mqtt.ReceiveMessage = ReceiveMessage
    mqtt.async_publish = mqtt_async_publish
    mqtt.async_subscribe = mqtt_async_subscribe
    mqtt.async_wait_for_mqtt_client = mqtt_async_wait_for_mqtt_client
    mqtt.async_subscribe_connection_status = mqtt_async_subscribe_connection_status
    components.mqtt = mqtt
    sys.modules["homeassistant.components.mqtt"] = mqtt
