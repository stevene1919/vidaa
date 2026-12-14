"""Internal typing attribute base for VIDAA media_player mixins."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.components.media_player import BrowseMedia, MediaPlayerState, MediaType

    from ..entity import VidaaEntity

    class _EntityBase(VidaaEntity):
        pass
else:

    class _EntityBase:
        pass


class _MediaPlayerAttrBase(_EntityBase):
    """Base providing TYPE_CHECKING-only attribute and method declarations for media_player mixins."""

    if TYPE_CHECKING:
        _context: Any
        _state: MediaPlayerState
        _volume: int
        _volume_type: int
        _muted: bool
        _paused: bool
        _source: str | None
        _app_id: str | None
        _source_list: list[str]
        _source_dict: dict[str, Any]
        _app_list: list[Any]
        _app_dict: dict[str, Any]
        _channel_infos: dict[str, Any]
        _preset_channel_numbers: set[str]
        _connected_device: str | None
        _channel_name: str | None
        _channel_num: str | None
        _debounce_handle: asyncio.TimerHandle | None
        _background_tasks: set[asyncio.Future[Any]]

        def _apply_state_payload(self, parsed: dict[str, Any]) -> None: ...
        def _resolve_connected_device(self) -> str | None: ...
        def is_live_tv(self) -> bool: ...
        async def async_turn_on(self) -> None: ...
        def _build_root_browser(self) -> BrowseMedia: ...
        def _build_apps_browser(self) -> BrowseMedia: ...
        def _build_inputs_browser(self) -> BrowseMedia: ...
        def _build_channels_browser(self) -> BrowseMedia: ...
        async def async_browse_media(
            self,
            media_content_type: MediaType | str | None = None,
            media_content_id: str | None = None,
        ) -> BrowseMedia: ...
