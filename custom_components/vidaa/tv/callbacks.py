"""Callback registry and event dispatcher mixin for VIDAA Smart TV client."""

from __future__ import annotations

import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from ..protocol._types import _ClientAttrBase
from .channels import (
    merge_tv_channels,
    parse_channellist_info_payload,
    parse_channellist_payload,
)
from .media import parse_applist_data, parse_sourcelist_data
from .state import (
    apply_device_info_update,
    apply_picture_update,
    apply_sound_update,
    apply_state_update,
    apply_volume_update,
)

_LOGGER = logging.getLogger(__name__)

__all__ = ["CallbackRegistryMixin"]


class CallbackRegistryMixin(_ClientAttrBase):
    """Mixin managing event subscription callbacks and dispatching for VidaaClient."""

    _callbacks: dict[str, list[Callable[..., Any]]]

    def _init_callbacks(self) -> None:
        """Initializes callback storage dictionary."""
        self._callbacks = defaultdict(list)

    def _register_callback(self, event: str, callback: Callable[..., Any]) -> None:
        if not hasattr(self, "_callbacks"):
            self._init_callbacks()
        if callback not in self._callbacks[event]:
            self._callbacks[event].append(callback)

    def _unregister_callback(self, event: str, callback: Callable[..., Any]) -> None:
        if hasattr(self, "_callbacks") and callback in self._callbacks[event]:
            self._callbacks[event].remove(callback)

    def _dispatch(self, event: str, *args: Any) -> None:
        if not hasattr(self, "_callbacks"):
            return
        for callback in list(self._callbacks[event]):
            try:
                callback(*args)
            except Exception as error:
                _LOGGER.error("Error in callback for %s: %s", event, error)

    def register_state_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("state", callback)

    def unregister_state_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("state", callback)

    def register_volume_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("volume", callback)

    def unregister_volume_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("volume", callback)

    def register_sourcelist_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("sourcelist", callback)

    def unregister_sourcelist_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("sourcelist", callback)

    def register_applist_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("applist", callback)

    def unregister_applist_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("applist", callback)

    def register_connected_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("connected", callback)

    def unregister_connected_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("connected", callback)

    def register_disconnected_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("disconnected", callback)

    def unregister_disconnected_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("disconnected", callback)

    def register_token_refreshed_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("token_refreshed", callback)

    def unregister_token_refreshed_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("token_refreshed", callback)

    def register_auth_failed_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("auth_failed", callback)

    def unregister_auth_failed_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("auth_failed", callback)

    def register_picture_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("picture", callback)

    def unregister_picture_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("picture", callback)

    def register_sound_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("sound", callback)

    def unregister_sound_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("sound", callback)

    def register_hotel_mode_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("hotel_mode", callback)

    def unregister_hotel_mode_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("hotel_mode", callback)

    def register_keyboard_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("keyboard", callback)

    def unregister_keyboard_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("keyboard", callback)

    def register_raw_message_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("raw_message", callback)

    def unregister_raw_message_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("raw_message", callback)

    def register_device_info_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("device_info", callback)

    def unregister_device_info_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("device_info", callback)

    def register_clock_drift_callback(self, callback: Callable[..., Any]) -> None:
        self._register_callback("clock_drift", callback)

    def unregister_clock_drift_callback(self, callback: Callable[..., Any]) -> None:
        self._unregister_callback("clock_drift", callback)

    def _dispatch_clock_drift_update(self, offset: int) -> None:
        self._dispatch("clock_drift", offset)

    def _dispatch_auth_failed(self) -> None:
        if hasattr(self, "_token_manager") and hasattr(self._token_manager, "cancel_rejected_retry"):
            self._token_manager.cancel_rejected_retry()
        self.auth_failed = True
        self._dispatch("auth_failed", self)

    def _dispatch_connected(self) -> None:
        self._dispatch("connected")

    def _dispatch_disconnected(self) -> None:
        self._dispatch("disconnected")

    def _dispatch_state_update(self, data: Any) -> None:
        apply_state_update(self, data)
        self._dispatch("state", data)

    def _dispatch_device_info_update(self, data: Any) -> None:
        was_on = getattr(self, "is_on", False)
        apply_device_info_update(self, data)
        self._dispatch("device_info", data)
        is_now_on = getattr(self, "is_on", False)
        if is_now_on != was_on:
            if is_now_on:
                synth_state: dict[str, Any] = {"statetype": "fake_sleep_1"}
                if getattr(self, "current_source", None):
                    synth_state["sourcename"] = self.current_source
                self._dispatch("state", synth_state)
                if getattr(self, "sources", None):
                    self._dispatch("sourcelist", self.sources)
            else:
                self._dispatch("state", {"statetype": "fake_sleep_0"})

    def _dispatch_volume_update(self, data: Any) -> None:
        apply_volume_update(self, data)
        self._dispatch("volume", data)

    def _dispatch_hotel_mode_update(self, is_hotel_mode: bool) -> None:
        self.hotel_mode = bool(is_hotel_mode)
        self._dispatch("hotel_mode", self.hotel_mode)

    def _dispatch_sourcelist_update(self, data: Any) -> None:
        if isinstance(data, list):
            self.sources = data
        elif isinstance(data, dict) and "sourcelist" in data:
            self.sources = data["sourcelist"]
        if isinstance(data, dict) and "hotel_mode" in data:
            self._dispatch_hotel_mode_update(str(data["hotel_mode"]).lower() in ("1", "on", "true"))
        elif isinstance(self.sources, list) and self.sources:
            first_src = self.sources[0]
            if isinstance(first_src, dict) and "hotel_mode" in first_src:
                self._dispatch_hotel_mode_update(str(first_src["hotel_mode"]).lower() in ("1", "on", "true"))
        if isinstance(self.sources, list):
            for source in self.sources:
                if isinstance(source, dict) and (
                    source.get("is_signal") in ("1", 1, True)
                    or source.get("is_active")
                    or source.get("isactive")
                    or source.get("active")
                ):
                    src_name = (
                        source.get("sourcename")
                        or source.get("sourceName")
                        or source.get("displayname")
                        or source.get("name")
                    )
                    if src_name and not self.current_source:
                        self.current_source = src_name
                    break
        self.sources = list(self.sources) if isinstance(self.sources, list) else []
        self.source_dict = parse_sourcelist_data(self.sources)
        self._dispatch("sourcelist", self.sources)

    def _dispatch_applist_update(self, data: Any) -> None:
        if isinstance(data, list):
            self.apps = data
        elif isinstance(data, dict) and "applist" in data:
            self.apps = data["applist"]
        self.apps = list(self.apps) if isinstance(self.apps, list) else []
        _, self.app_dict = parse_applist_data(self.apps)
        self._dispatch("applist", self.apps)

    def _dispatch_picture_update(self, data: Any) -> None:
        apply_picture_update(self, data)
        self._dispatch("picture", data)

    def _dispatch_sound_update(self, data: Any) -> None:
        apply_sound_update(self, data)
        self._dispatch("sound", data)

    def _dispatch_keyboard_update(self, active: bool) -> None:
        self.keyboard_active = bool(active)
        self._dispatch("keyboard", self.keyboard_active)

    def _dispatch_channellist_info_update(self, data: Any) -> None:
        lists = parse_channellist_info_payload(data)
        if not lists:
            return
        loop = getattr(self, "_loop", None)
        if loop and not loop.is_closed() and hasattr(self, "async_get_channel_list"):
            for item in lists:
                loop.create_task(self.async_get_channel_list(item["list_para"], item["list_name"]))

    def _dispatch_channellist_update(self, data: Any) -> None:
        tv_channels = parse_channellist_payload(data)
        if not tv_channels:
            return
        observed = getattr(self, "_observed_channels", {})
        self.channels = merge_tv_channels(observed if isinstance(observed, dict) else {}, tv_channels)

    def _schedule_list_refresh(self, kind: str) -> None:
        loop = getattr(self, "_loop", None)
        if not loop or loop.is_closed():
            return
        if kind == "sourcelist":
            loop.create_task(self.async_publish(f"{self.topics.ui}actions/sourcelist", ""))
        elif kind == "applist":
            loop.create_task(self.async_publish(f"{self.topics.ui}actions/applist", ""))
        elif kind == "channellist" and hasattr(self, "async_get_channel_list_info"):
            loop.create_task(self.async_get_channel_list_info())

    def _dispatch_token_refreshed(self) -> None:
        self._dispatch("token_refreshed", self)
