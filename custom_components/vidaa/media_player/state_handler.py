"""State updates and broadcast callbacks mixin for VIDAA media player platform."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from homeassistant.components.media_player import MediaPlayerState

from ..const import CONF_PLAYBACK_DEBOUNCE, DEFAULT_PLAYBACK_DEBOUNCE
from ..tv.channels import channel_infos_to_client_channels, record_observed_channel
from ..tv.media import (
    parse_applist_data,
    parse_media_state_broadcast,
    parse_sourcelist_data,
    parse_sourcelist_payload,
    parse_volume_broadcast,
)
from ..tv.navigation import resolve_canonical_app
from ._types import _MediaPlayerAttrBase

_LOGGER = logging.getLogger(__name__)


class MediaPlayerStateHandlerMixin(_MediaPlayerAttrBase):
    """Telemetry and broadcast handling mixin for VidaaMediaPlayer."""

    def _schedule_ha_update(self) -> None:
        """Schedules a Home Assistant state update if the entity is added to hass."""
        if getattr(self, "hass", None):
            self.schedule_update_ha_state()

    def _handle_sound_update(self, data: dict[str, Any]) -> None:
        """Handle sound setting updates from TV."""
        self._schedule_ha_update()

    def _handle_hotel_mode_update(self, *_args: Any) -> None:
        """Handle hotel mode updates from TV."""
        self._schedule_ha_update()

    def _apply_state_payload(self, parsed: dict[str, Any]) -> None:
        """Applies parsed state broadcast payload."""
        statetype = parsed["statetype"]
        was_off = self._state == MediaPlayerState.OFF
        self._state = MediaPlayerState.ON if parsed["is_on"] else MediaPlayerState.OFF

        if parsed["is_on"] and statetype not in ("fake_sleep_0", "fake_sleep_1"):
            if statetype in ("sourceswitch", "app", "livetv"):
                new_app_id = parsed.get("app_id") if statetype == "app" else None
                if parsed["source"] != self._source or new_app_id != self._app_id:
                    self._paused = False
                self._source = parsed["source"]
                self._app_id = new_app_id
                self._connected_device = parsed["connected_device"]
                self._channel_name = parsed["channel_name"]
                self._channel_num = parsed["channel_num"]
                if (
                    statetype == "livetv"
                    and (parsed["channel_num"] or parsed["channel_name"])
                    and record_observed_channel(
                        self._channel_infos,
                        parsed["channel_num"],
                        parsed["channel_name"],
                        protected_numbers=getattr(self, "_preset_channel_numbers", None),
                    )
                    and self._client
                ):
                    self._client.channels = channel_infos_to_client_channels(self._channel_infos)
            elif statetype in ("launcher", "remote_launcher"):
                self._paused = False
                self._source = parsed.get("source") or "Home Launcher"
                self._app_id = None
                self._connected_device = None
                self._channel_name = None
                self._channel_num = None
            elif parsed.get("source"):
                self._source = parsed["source"]
                self._app_id = parsed.get("app_id")
        elif not parsed["is_on"]:
            self._paused = False
            self._app_id = None
            self._connected_device = None
            self._channel_name = None
            self._channel_num = None

        if parsed["is_on"] and (was_off or not self._source_dict or not self._app_dict) and self.hass:
            task = self.hass.async_create_background_task(
                self._client.async_query_initial_state(),
                "vidaa_media_player_initial_state",
            )
            bg_tasks = getattr(self, "_background_tasks", None)
            if isinstance(task, asyncio.Future) and bg_tasks is not None:
                bg_tasks.add(task)
                task.add_done_callback(bg_tasks.discard)

        self._schedule_ha_update()

    def _handle_state_update(self, data: Any) -> None:
        if not isinstance(data, dict):
            return

        parsed = parse_media_state_broadcast(data)
        if parsed.get("statetype") == "app" and self._client:
            canonical_name, canonical_id = resolve_canonical_app(
                parsed.get("source"),
                getattr(self._client, "apps", None),
                parsed.get("app_id"),
                data.get("url"),
            )
            if canonical_name:
                parsed["source"] = canonical_name
            if canonical_id:
                parsed["app_id"] = canonical_id
        if self._client:
            self._client.is_on = parsed["is_on"]
            if not parsed["is_on"]:
                self._client._last_power_toggle_time = 0.0

        # Cancel any pending debounce timer
        if self._debounce_handle:
            self._debounce_handle.cancel()
            self._debounce_handle = None

        # Power off or waking from sleep transitions apply immediately
        debounce = float(self._options.get(CONF_PLAYBACK_DEBOUNCE, DEFAULT_PLAYBACK_DEBOUNCE))
        loop = getattr(self.hass, "loop", None)
        if not parsed["is_on"] or self._state == MediaPlayerState.OFF or debounce <= 0 or not self.hass or not loop:
            self._apply_state_payload(parsed)
            return

        def _timed_apply() -> None:
            self._debounce_handle = None
            self._apply_state_payload(parsed)

        self._debounce_handle = loop.call_later(debounce, _timed_apply)

    def _handle_volume_update(self, data: Any) -> None:
        if not isinstance(data, dict):
            return
        self._volume, self._volume_type, self._muted = parse_volume_broadcast(
            data, self._volume, self._volume_type, self._muted
        )
        self._schedule_ha_update()

    def _handle_sourcelist_update(self, data: list[dict[str, Any]]) -> None:
        if not data:
            return
        self._source_dict = parse_sourcelist_data(data)
        _, _, _, active_source = parse_sourcelist_payload(data)
        if active_source and self._client and self._client.connected:
            if not self._client.current_source:
                self._client.current_source = active_source
            if not self._source:
                self._source = active_source
            if self._client.is_on:
                self._state = MediaPlayerState.ON
        self._schedule_ha_update()

    def _handle_applist_update(self, data: list[dict[str, Any]]) -> None:
        if not data:
            return
        self._app_list, self._app_dict = parse_applist_data(data)
        self._schedule_ha_update()

    def _handle_connected(self) -> None:
        # Power state is set by the retained state broadcast that follows the connect.
        self._state = MediaPlayerState.ON if (self._client and self._client.is_on) else MediaPlayerState.OFF
        self._schedule_ha_update()

    def _handle_disconnected(self) -> None:
        if self._client:
            self._client.is_on = False
        self._paused = False
        self._state = MediaPlayerState.OFF
        self._schedule_ha_update()

    def _handle_auth_failed(self, *args: Any) -> None:
        if self._client:
            self._client.is_on = False
        self._paused = False
        self._state = MediaPlayerState.OFF
        self._schedule_ha_update()
