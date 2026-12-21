"""State models and telemetry parsers for VIDAA Smart TV."""

from __future__ import annotations

import contextlib
import time
from typing import TYPE_CHECKING, Any

from .channels import channel_infos_to_client_channels, record_observed_channel
from .state_updates import (
    _upsert_setting_item,
    apply_device_info_update,
    apply_picture_update,
    apply_sound_update,
    apply_volume_update,
)

if TYPE_CHECKING:
    from ..protocol._types import _ClientAttrBase

__all__ = [
    "TvStateMixin",
    "_upsert_setting_item",
    "apply_device_info_update",
    "apply_picture_update",
    "apply_sound_update",
    "apply_state_update",
    "apply_volume_update",
]


def apply_state_update(client: _ClientAttrBase, data: Any) -> None:
    """Updates client runtime state attributes from TV state payload."""
    if not isinstance(data, dict):
        return

    statetype = str(data.get("statetype", "")).lower()
    # Match fake_sleep_0 exactly: fake_sleep_1 means the TV is waking up (immediately
    # followed by remote_launcher) and must be reported ON, not off.
    if "off" in statetype or statetype == "fake_sleep_0":
        client.state = "off"
        client._last_standby_time = time.time()
        client._last_power_toggle_time = 0.0
        client.current_app = None
        client.current_app_id = None
        client.connected_device = None
        client.current_channel = None
        client.channel_number = None
        client.channel_param = None
        client.current_program = None
        if isinstance(getattr(client, "sources", None), list):
            for s in client.sources:
                if isinstance(s, dict):
                    s["is_signal"] = "0"
                    s["is_active"] = False
                    s["isactive"] = False
                    s["active"] = False
    elif statetype in ("screen_saver", "screensaver"):
        client.state = "screensaver"
        client._last_wake_time = time.time()
    elif statetype or data.get("is_power_on") in (1, "1", True):
        client.state = "on"
        client._last_wake_time = time.time()

    if statetype == "sourceswitch":
        client.current_app = None
        client.current_app_id = None
        client.current_channel = None
        client.channel_number = None
        client.channel_param = None
        client.current_program = None
        client.connected_device = data.get("displayname2") or data.get("source_detail")
    elif statetype == "livetv":
        client.current_source = "TV"
        client.current_source_id = "TV"
        client.current_app = None
        client.current_app_id = None
        client.connected_device = None
    elif statetype == "app":
        from .navigation import resolve_canonical_app

        raw_name = data.get("name") or data.get("appName") or data.get("appname")
        raw_app_id = data.get("appId") or data.get("activeAppId") or data.get("appid")
        canonical_name, canonical_id = resolve_canonical_app(
            str(raw_name) if raw_name else None,
            getattr(client, "apps", None),
            str(raw_app_id) if raw_app_id is not None and str(raw_app_id) else None,
            data.get("url"),
        )
        if canonical_name:
            client.current_app = canonical_name
        if canonical_id:
            client.current_app_id = canonical_id
        client.connected_device = None
        client.current_channel = None
        client.channel_number = None
        client.channel_param = None
        client.current_program = None
    elif statetype in ("launcher", "remote_launcher"):
        client.current_app = "Home Launcher"
        client.current_app_id = None
        client.connected_device = None
        client.current_channel = None
        client.channel_number = None
        client.channel_param = None
        client.current_program = None

    if "sourcename" in data:
        client.current_source = data["sourcename"]
    elif "sourceid" in data:
        source_id_str = str(data["sourceid"])
        if source_id_str.upper() == "TV" or statetype == "livetv":
            client.current_source = "TV"
        else:
            sources = getattr(client, "sources", [])
            matched_name = None
            if sources:
                for source in sources:
                    if (
                        isinstance(source, dict)
                        and str(source.get("sourceid", "")).strip().lower() == source_id_str.strip().lower()
                    ):
                        matched_name = source.get("sourcename") or source.get("displayname")
                        break
            client.current_source = matched_name or source_id_str
    elif statetype == "livetv":
        client.current_source = "TV"

    if "sourceid" in data:
        client.current_source_id = str(data["sourceid"])
    elif statetype == "livetv":
        client.current_source_id = "TV"

    if not client.current_app and "appname" in data:
        client.current_app = data["appname"]
    if not client.current_app_id and "appid" in data:
        client.current_app_id = str(data["appid"])
    if "channel_name" in data:
        client.current_channel = data["channel_name"]
    if "program_title" in data:
        client.current_program = data["program_title"]
    if "channel_num" in data:
        client.channel_number = str(data["channel_num"])
    if "channel_param" in data:
        client.channel_param = str(data["channel_param"])
    if (statetype == "livetv" or "channel_num" in data or "channel_name" in data) and client.channel_number:
        observed = getattr(client, "_observed_channels", None)
        if not isinstance(observed, dict):
            observed = {}
            client._observed_channels = observed
        if record_observed_channel(observed, client.channel_number, client.current_channel):
            merged: dict[str, Any] = dict(observed)
            for existing in getattr(client, "channels", []) or []:
                if isinstance(existing, dict):
                    ex_num = str(existing.get("channel_num") or existing.get("num") or "").strip()
                    if ex_num and ex_num not in merged:
                        merged[ex_num] = {
                            "number": ex_num,
                            "name": str(existing.get("channel_name") or existing.get("name") or "").strip(),
                        }
            client.channels = channel_infos_to_client_channels(merged)
    if "audio_output" in data:
        client.audio_output_mode = str(data["audio_output"])
    if "hdr_mode" in data:
        client.hdr_mode = str(data["hdr_mode"])
    if "audio_format" in data:
        client.audio_format = str(data["audio_format"])
    if "devicename" in data or "device_name" in data or "friendly_name" in data:
        name = data.get("devicename") or data.get("device_name") or data.get("friendly_name")
        if name and str(name).strip() and str(name).strip() != "Renderer":
            client.device_name = str(name).strip()
    if "sleep_time" in data:
        with contextlib.suppress(ValueError, TypeError):
            client.sleep_timer = int(data["sleep_time"])
    if hasattr(client, "_update_wake_event"):
        client._update_wake_event()


class TvStateMixin:
    """Mixin holding all live telemetry and settings state for VIDAA Smart TV."""

    def _init_runtime_state(self) -> None:
        """Initializes all live state variables to clean defaults."""
        self.connected: bool = False
        self.auth_failed: bool = False
        self.state: str = "off"
        self.hotel_mode: bool = False
        self.volume: int = 0
        self.muted: bool = False
        self.sources: list[dict[str, Any]] = []
        self.source_dict: dict[str, dict[str, Any]] = {}
        self.current_source: str | None = None
        self.current_source_id: str | None = None
        self.connected_device: str | None = None
        self.apps: list[dict[str, Any]] = []
        self.app_dict: dict[str, dict[str, Any]] = {}
        self.channels: list[dict[str, Any]] = []
        self._observed_channels: dict[str, dict[str, str]] = {}
        self.current_app: str | None = None
        self.current_app_id: str | None = None
        self.current_channel: str | None = None
        self.current_program: str | None = None
        self.channel_number: str | None = None
        self.channel_param: str | None = None
        self.keyboard_active: bool = False
        self.picture_mode: str | None = None
        self.sound_mode: str | None = None
        self.backlight: int | None = None
        self.brightness: int | None = None
        self.contrast: int | None = None
        self.color: int | None = None
        self.sharpness: int | None = None
        self.picture_settings: dict[int, Any] = {}
        self.sound_settings: dict[int, Any] = {}
        self.bass: int | None = None
        self.treble: int | None = None
        self.audio_output_mode: str | None = None
        self.hdr_mode: str | None = None
        self.audio_format: str | None = None
        self.sleep_timer: int | None = None
        self.device_name: str | None = None
        self.model_name: str | None = None
        self.manufacturer: str | None = None
        self.firmware_version: str | None = None
        self.mac_wifi: str | None = None
        self.mac_ethernet: str | None = None
        self.clock_offset: int = 0
        self.last_clock_sync: float = 0.0
        self.tv_timestamp: int | None = None
        self._connected_time: float = 0.0
        self._last_wake_time: float = 0.0
        self._last_standby_time: float = 0.0
        self._last_power_toggle_time: float = 0.0
        self.has_active_signal: bool = False

    @property
    def is_on(self) -> bool:
        """Returns True if the TV is connected and active."""
        return self.state not in ("off", "")

    @is_on.setter
    def is_on(self, value: bool) -> None:
        """Sets the power state."""
        self.state = "on" if value else "off"
        if hasattr(self, "_update_wake_event"):
            self._update_wake_event()
