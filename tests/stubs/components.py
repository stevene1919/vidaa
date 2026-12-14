"""Mock stubs for Home Assistant component modules."""

from __future__ import annotations

import sys
import types

from tests.stubs.components_extra import register_extra_components

if "homeassistant" not in sys.modules:
    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha
else:
    ha = sys.modules["homeassistant"]

components = types.ModuleType("homeassistant.components")

# media_player
media_player = types.ModuleType("homeassistant.components.media_player")


class MediaPlayerDeviceClass:
    TV = "tv"
    RECEIVER = "receiver"
    SPEAKER = "speaker"


class MediaPlayerEntity:
    _attr_device_class = None

    @property
    def device_class(self):
        return getattr(self, "_attr_device_class", None)

    def schedule_update_ha_state(self):
        pass

    def async_write_ha_state(self):
        pass


class MediaPlayerEntityFeature:
    PAUSE = 1
    SEEK = 2
    VOLUME_SET = 4
    VOLUME_MUTE = 8
    PREVIOUS_TRACK = 16
    NEXT_TRACK = 32
    TURN_ON = 128
    TURN_OFF = 256
    PLAY_MEDIA = 512
    VOLUME_STEP = 1024
    SELECT_SOURCE = 2048
    STOP = 4096
    PLAY = 16384
    SELECT_SOUND_MODE = 65536
    BROWSE_MEDIA = 131072
    SEARCH_MEDIA = 2097152


class MediaClass:
    APP = "app"
    DIRECTORY = "directory"
    CHANNEL = "channel"
    TV_SHOW = "tv_show"


class BrowseMedia:
    def __init__(
        self,
        *,
        media_class: str,
        media_content_id: str,
        media_content_type: str,
        title: str,
        can_play: bool,
        can_expand: bool,
        children: list[BrowseMedia] | None = None,
        children_media_class: str | None = None,
        thumbnail: str | None = None,
    ) -> None:
        self.media_class = media_class
        self.media_content_id = media_content_id
        self.media_content_type = media_content_type
        self.title = title
        self.can_play = can_play
        self.can_expand = can_expand
        self.children = children or []
        self.children_media_class = children_media_class
        self.thumbnail = thumbnail


class MediaType:
    CHANNEL = "channel"
    APP = "app"
    URL = "url"
    MUSIC = "music"
    VIDEO = "video"
    TVSHOW = "tvshow"


class MediaPlayerState:
    OFF = "off"
    ON = "on"
    PLAYING = "playing"
    PAUSED = "paused"
    IDLE = "idle"
    STANDBY = "standby"


media_player.MediaPlayerState = MediaPlayerState
media_player.MediaType = MediaType
media_player.MediaClass = MediaClass
media_player.BrowseMedia = BrowseMedia
media_player.MediaPlayerEntity = MediaPlayerEntity
media_player.MediaPlayerDeviceClass = MediaPlayerDeviceClass
media_player.MediaPlayerEntityFeature = MediaPlayerEntityFeature
components.media_player = media_player
sys.modules["homeassistant.components.media_player"] = media_player

# remote
remote = types.ModuleType("homeassistant.components.remote")


class RemoteEntity:
    def schedule_update_ha_state(self):
        pass

    def async_write_ha_state(self):
        pass


class RemoteEntityFeature:
    ACTIVITY = 1


remote.RemoteEntity = RemoteEntity
remote.RemoteEntityFeature = RemoteEntityFeature
components.remote = remote
sys.modules["homeassistant.components.remote"] = remote

# sensor
sensor = types.ModuleType("homeassistant.components.sensor")


class SensorEntity:
    _attr_has_entity_name = True
    _attr_should_poll = False

    def async_write_ha_state(self):
        pass

    @property
    def native_value(self):
        return getattr(self, "_attr_native_value", None)

    @property
    def extra_state_attributes(self):
        return getattr(self, "_attr_extra_state_attributes", {})


class SensorDeviceClass:
    TIMESTAMP = "timestamp"
    ENUM = "enum"
    DURATION = "duration"


sensor.SensorEntity = SensorEntity
sensor.SensorDeviceClass = SensorDeviceClass
components.sensor = sensor
sys.modules["homeassistant.components.sensor"] = sensor

# binary_sensor
binary_sensor = types.ModuleType("homeassistant.components.binary_sensor")


class BinarySensorEntity:
    _attr_has_entity_name = True
    _attr_should_poll = False

    def async_write_ha_state(self):
        pass

    @property
    def is_on(self):
        return getattr(self, "_attr_is_on", None)


class BinarySensorDeviceClass:
    CONNECTIVITY = "connectivity"
    RUNNING = "running"
    POWER = "power"
    PROBLEM = "problem"


binary_sensor.BinarySensorEntity = BinarySensorEntity
binary_sensor.BinarySensorDeviceClass = BinarySensorDeviceClass
components.binary_sensor = binary_sensor
sys.modules["homeassistant.components.binary_sensor"] = binary_sensor

# button
button = types.ModuleType("homeassistant.components.button")


class ButtonEntity:
    _attr_has_entity_name = True
    _attr_should_poll = False

    def async_write_ha_state(self):
        pass


class ButtonDeviceClass:
    RESTART = "restart"
    UPDATE = "update"


button.ButtonEntity = ButtonEntity
button.ButtonDeviceClass = ButtonDeviceClass
components.button = button
sys.modules["homeassistant.components.button"] = button

# repairs
repairs = types.ModuleType("homeassistant.components.repairs")


class RepairsFlow:
    def async_show_form(self, *, step_id, data_schema=None, errors=None, description_placeholders=None):
        return {
            "type": "form",
            "step_id": step_id,
            "data_schema": data_schema,
            "errors": errors,
            "description_placeholders": description_placeholders,
        }

    def async_create_entry(self, *, data=None):
        return {"type": "create_entry", "data": data or {}}


repairs.RepairsFlow = RepairsFlow
components.repairs = repairs
sys.modules["homeassistant.components.repairs"] = repairs

# diagnostics
diagnostics = types.ModuleType("homeassistant.components.diagnostics")


def async_redact_data(data, to_redact):
    if isinstance(data, dict):
        return {k: ("**REDACTED**" if k in to_redact else async_redact_data(v, to_redact)) for k, v in data.items()}
    return data


diagnostics.async_redact_data = async_redact_data
components.diagnostics = diagnostics
sys.modules["homeassistant.components.diagnostics"] = diagnostics

# persistent_notification
persistent_notification = types.ModuleType("homeassistant.components.persistent_notification")


def _pn_async_create(hass, message, title=None, notification_id=None):
    if hasattr(hass, "data") and isinstance(hass.data, dict):
        notifications = hass.data.setdefault("persistent_notification", {})
        notifications[notification_id or "default"] = {
            "message": message,
            "title": title,
            "notification_id": notification_id,
        }


def _pn_async_dismiss(hass, notification_id):
    if hasattr(hass, "data") and isinstance(hass.data, dict):
        hass.data.get("persistent_notification", {}).pop(notification_id, None)


persistent_notification.async_create = _pn_async_create
persistent_notification.async_dismiss = _pn_async_dismiss
components.persistent_notification = persistent_notification
sys.modules["homeassistant.components.persistent_notification"] = persistent_notification

register_extra_components(components)

components.__path__ = []
ha.components = components
sys.modules["homeassistant.components"] = components
