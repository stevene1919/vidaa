"""Media player platform for VIDAA Smart TV integration."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from homeassistant.components.media_player import (
    MediaPlayerDeviceClass,
    MediaPlayerEntity,
    MediaPlayerState,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..artwork import ArtworkReachabilityTracker
from ..client import VidaaClient
from ..const import CONF_CHANNEL_PRESETS
from ..entity import VidaaEntity
from ..tv.channels import channel_infos_to_client_channels, parse_channel_presets
from .browse import MediaPlayerBrowseMixin
from .controls import MediaPlayerControlsMixin
from .properties import MediaPlayerPropertiesMixin
from .state_handler import MediaPlayerStateHandlerMixin

if TYPE_CHECKING:
    from .. import VidaaConfigEntry

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

__all__ = ["HisenseVidaaMediaPlayer", "VidaaMediaPlayer", "async_setup_entry"]


class VidaaMediaPlayer(
    MediaPlayerControlsMixin,
    MediaPlayerStateHandlerMixin,
    MediaPlayerBrowseMixin,
    MediaPlayerPropertiesMixin,
    VidaaEntity,
    MediaPlayerEntity,
):
    """Media player entity representing a VIDAA Smart TV."""

    _attr_name = None
    _attr_device_class = MediaPlayerDeviceClass.TV

    def __init__(
        self,
        client: VidaaClient,
        entry: VidaaConfigEntry,
    ) -> None:
        """Initialize the media player entity."""
        super().__init__(client=client, entry=entry)
        self._attr_unique_id = f"{self._entry_id}_media_player"
        vol = getattr(client, "volume", None)
        self._volume = int(vol) if isinstance(vol, (int, float)) else 0
        vol_type = getattr(client, "volume_type", None)
        self._volume_type = int(vol_type) if isinstance(vol_type, (int, str)) and str(vol_type).isdigit() else 0
        muted = getattr(client, "muted", None)
        self._muted = bool(muted) if isinstance(muted, bool) else False
        src = getattr(client, "current_source", None)
        self._source = src if isinstance(src, str) else None
        app_id = getattr(client, "current_app_id", None)
        self._app_id = app_id if isinstance(app_id, str) else None
        self._source_list: list[str] = []
        src_dict = getattr(client, "source_dict", None)
        self._source_dict = dict(src_dict) if isinstance(src_dict, dict) else {}
        apps = getattr(client, "apps", None)
        self._app_list = list(apps) if isinstance(apps, list) else []
        app_dict = getattr(client, "app_dict", None)
        self._app_dict = dict(app_dict) if isinstance(app_dict, dict) else {}
        preset_channels = parse_channel_presets(self._options.get(CONF_CHANNEL_PRESETS))
        self._preset_channel_numbers: set[str] = set(preset_channels)
        observed = getattr(client, "_observed_channels", None)
        merged_channels = dict(observed) if isinstance(observed, dict) else {}
        merged_channels.update(preset_channels)
        self._channel_infos: dict[str, Any] = merged_channels
        if hasattr(client, "channels"):
            client.channels = channel_infos_to_client_channels(self._channel_infos)
        conn_dev = getattr(client, "connected_device", None)
        self._connected_device = conn_dev if isinstance(conn_dev, str) else None
        ch_name = getattr(client, "current_channel", None)
        self._channel_name = ch_name if isinstance(ch_name, str) else None
        ch_num = getattr(client, "channel_number", None)
        self._channel_num = ch_num if isinstance(ch_num, str) else None
        self._state: MediaPlayerState = (
            MediaPlayerState.ON
            if (getattr(client, "connected", False) is True and getattr(client, "is_on", False) is True)
            else MediaPlayerState.OFF
        )
        self._paused = False
        self._debounce_handle: asyncio.TimerHandle | None = None
        self._background_tasks: set[asyncio.Future[Any]] = set()

    async def async_added_to_hass(self) -> None:
        """Register callbacks and query initial state when entity is added."""
        self._client.register_connected_callback(self._handle_connected)
        self._client.register_state_callback(self._handle_state_update)
        self._client.register_volume_callback(self._handle_volume_update)
        self._client.register_sourcelist_callback(self._handle_sourcelist_update)
        self._client.register_applist_callback(self._handle_applist_update)
        self._client.register_sound_callback(self._handle_sound_update)
        self._client.register_disconnected_callback(self._handle_disconnected)
        self._client.register_auth_failed_callback(self._handle_auth_failed)
        if hasattr(self._client, "register_hotel_mode_callback"):
            self._client.register_hotel_mode_callback(self._handle_hotel_mode_update)
        tracker = getattr(getattr(self._entry, "runtime_data", None), "artwork_tracker", None)
        if isinstance(tracker, ArtworkReachabilityTracker):
            tracker.register_listener(self._schedule_ha_update)

        # Sync state now that callbacks are registered and active.
        # Do not assume "on": the broker is also reachable in standby (fake_sleep).
        if getattr(self._client, "connected", False) is True:
            self._state = MediaPlayerState.ON if getattr(self._client, "is_on", False) is True else MediaPlayerState.OFF
            if isinstance(getattr(self._client, "volume", None), (int, float)):
                self._volume = int(self._client.volume)
            if isinstance(getattr(self._client, "muted", None), bool):
                self._muted = self._client.muted
            if isinstance(getattr(self._client, "current_source", None), str):
                self._source = self._client.current_source
            if isinstance(getattr(self._client, "current_app_id", None), str):
                self._app_id = self._client.current_app_id
            if isinstance(getattr(self._client, "connected_device", None), str):
                self._connected_device = self._client.connected_device
            if isinstance(getattr(self._client, "current_channel", None), str):
                self._channel_name = self._client.current_channel
            if isinstance(getattr(self._client, "channel_number", None), str):
                self._channel_num = self._client.channel_number
            if not self._source_dict or not self._app_dict:
                await self._client.async_query_initial_state()

        if (entry := getattr(self, "registry_entry", None)) and getattr(entry, "device_id", None):
            runtime_data = getattr(self._entry, "runtime_data", None)
            if runtime_data and getattr(runtime_data, "turn_on", None) is not None:
                from ..triggers.turn_on import async_get_turn_on_trigger

                self.async_on_remove(
                    runtime_data.turn_on.async_register(self.hass, async_get_turn_on_trigger(entry.device_id))
                )

    async def async_will_remove_from_hass(self) -> None:
        """Unregister callbacks when entity is removed."""
        if self._debounce_handle:
            self._debounce_handle.cancel()
            self._debounce_handle = None
        bg_tasks = getattr(self, "_background_tasks", None)
        if bg_tasks:
            pending = [t for t in list(bg_tasks) if isinstance(t, asyncio.Future)]
            bg_tasks.clear()
            for task in pending:
                if not task.done():
                    task.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
        self._client.unregister_connected_callback(self._handle_connected)
        self._client.unregister_state_callback(self._handle_state_update)
        self._client.unregister_volume_callback(self._handle_volume_update)
        self._client.unregister_sourcelist_callback(self._handle_sourcelist_update)
        self._client.unregister_applist_callback(self._handle_applist_update)
        self._client.unregister_sound_callback(self._handle_sound_update)
        self._client.unregister_disconnected_callback(self._handle_disconnected)
        self._client.unregister_auth_failed_callback(self._handle_auth_failed)
        if hasattr(self._client, "unregister_hotel_mode_callback"):
            self._client.unregister_hotel_mode_callback(self._handle_hotel_mode_update)
        tracker = getattr(getattr(self._entry, "runtime_data", None), "artwork_tracker", None)
        if isinstance(tracker, ArtworkReachabilityTracker):
            tracker.unregister_listener(self._schedule_ha_update)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: VidaaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up VIDAA media player from a config entry."""
    client: VidaaClient = config_entry.runtime_data.client
    async_add_entities([VidaaMediaPlayer(client=client, entry=config_entry)])


# Backwards-compatible alias during migration
HisenseVidaaMediaPlayer = VidaaMediaPlayer
