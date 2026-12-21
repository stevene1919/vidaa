"""Internal typing attribute base for VIDAA client mixins (Layer 0)."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .auth_lifecycle import TokenLifecycleManager
    from .mqtt_session import MqttSessionAdapter
    from .topics import TopicPaths
    from .upnp import VidaaUpnpClient


class _ClientAttrBase:
    """Base providing TYPE_CHECKING-only attribute and method declarations for client mixins."""

    if TYPE_CHECKING:
        ip: str
        mac: str | None
        secondary_mac: str | None
        brand: str
        name: str
        client_id: str
        username: str
        password: str
        access_token: str | None
        access_token_time: int
        access_token_duration: int
        refresh_token: str | None
        refresh_token_time: int
        refresh_token_duration: int
        auth_profile: str
        refresh_in_standby: bool
        use_ssl: bool
        verify_ssl: bool
        certfile: str | None
        keyfile: str | None
        ca_cert: str | None

        connected: bool
        is_on: bool
        auth_failed: bool
        hotel_mode: bool
        state: str
        tv_timestamp: int | None
        clock_offset: int
        last_clock_sync: float

        device_name: str | None
        model_name: str | None
        manufacturer: str | None
        firmware_version: str | None
        mac_ethernet: str | None
        mac_wifi: str | None
        volume: int
        volume_type: int
        muted: bool
        picture_mode: str | None
        picture_settings: dict[int, Any]
        backlight: int | None
        brightness: int | None
        contrast: int | None
        color: int | None
        sharpness: int | None
        sound_mode: str | None
        sound_settings: dict[int, Any]
        bass: int | None
        treble: int | None
        audio_output_mode: str | None
        hdr_mode: str | None
        audio_format: str | None
        sleep_timer: int | None
        has_active_signal: bool

        _connected_time: float
        _last_standby_time: float
        _last_wake_time: float
        _last_power_toggle_time: float
        _last_reconnect_time: float
        _last_initial_query_time: float
        _last_clock_sync_attempt: float | None
        _last_clock_sync_ok: bool
        _clock_sync_task: asyncio.Task[int | None] | None
        _logged_connect_failure: bool
        _logged_unavailable: bool
        _refresh_session_paused: bool

        mqtt_client: MqttSessionAdapter | None
        _loop: asyncio.AbstractEventLoop | None
        _mqtt_task: asyncio.Task[Any] | None
        _query_task: asyncio.Task[Any] | None
        _disconnect_debounce_handle: asyncio.TimerHandle | None
        _background_tasks: set[asyncio.Task[Any]]
        _pending_queries: dict[str, list[asyncio.Future[Any]]]
        _auth_future: asyncio.Future[Any] | None
        _auth_code_future: asyncio.Future[Any] | None
        _token_future: asyncio.Future[Any] | None
        _pairing_event_future: asyncio.Future[Any] | None
        _connect_ack_future: asyncio.Future[Any] | None
        _wake_event: asyncio.Event
        _reconnect_event: asyncio.Event
        _reconnect_lock: asyncio.Lock

        topics: TopicPaths
        upnp: VidaaUpnpClient
        _token_manager: TokenLifecycleManager

        sources: list[dict[str, Any]]
        source_dict: dict[str, dict[str, Any]]
        apps: list[dict[str, Any]]
        app_dict: dict[str, dict[str, Any]]
        channels: list[dict[str, Any]]
        _observed_channels: dict[str, dict[str, str]]
        current_source: str | None
        current_source_id: str | None
        current_app: str | None
        current_app_id: str | None
        connected_device: str | None
        current_channel: str | None
        channel_number: str | None
        channel_param: str | None
        current_program: str | None
        keyboard_active: bool
        _callbacks: dict[str, list[Callable[..., Any]]]

        def _dispatch(self, event: str, *args: Any) -> None: ...
        def _dispatch_connected(self) -> None: ...
        def _dispatch_disconnected(self) -> None: ...
        def _dispatch_auth_failed(self) -> None: ...
        def _dispatch_token_refreshed(self) -> None: ...
        def _dispatch_clock_drift_update(self, offset: int) -> None: ...
        def _dispatch_state_update(self, data: Any) -> None: ...
        def _dispatch_volume_update(self, data: Any) -> None: ...
        def _dispatch_sourcelist_update(self, data: Any) -> None: ...
        def _dispatch_applist_update(self, data: Any) -> None: ...
        def _dispatch_picture_update(self, data: Any) -> None: ...
        def _dispatch_sound_update(self, data: Any) -> None: ...
        def _dispatch_device_info_update(self, data: Any) -> None: ...
        def _dispatch_keyboard_update(self, active: bool) -> None: ...
        def _dispatch_channellist_info_update(self, data: Any) -> None: ...
        def _dispatch_channellist_update(self, data: Any) -> None: ...
        def _schedule_list_refresh(self, kind: str) -> None: ...
        def _safe_set_future_result(self, future: asyncio.Future[Any] | None, result: Any) -> None: ...
        def _update_wake_event(self) -> None: ...
        def _spawn(self, coro: Any) -> asyncio.Task[Any] | None: ...
        def _handle_connected(self, adapter: Any = None, standard: bool = True) -> None: ...
        def _handle_disconnected(self, *, debounce: bool = True, notify: bool = True) -> None: ...
        def _handle_message(self, topic: str, payload: str) -> None: ...
        async def _async_build_ssl_context(self) -> Any: ...
        async def _async_stop_session(self) -> None: ...
        async def _mqtt_session_loop(
            self,
            client_id: str,
            username: str,
            password: str,
            ssl_ctx: Any,
            *,
            reconnect: bool,
            standard: bool,
            ready: asyncio.Future[Any] | None = None,
        ) -> None: ...
        async def _async_delayed_initial_query(self) -> None: ...
        async def async_connect_and_run(self) -> None: ...
        async def async_disconnect(self) -> None: ...
        async def async_ensure_connected(self, min_interval: float = 5.0) -> bool: ...
        def nudge_reconnect(self) -> None: ...
        async def async_publish(self, topic: str, payload: Any = None, timeout: float = 10.0) -> bool: ...
        async def async_subscribe(self, topics: Any, timeout: float = 10.0) -> bool: ...
        async def async_query(
            self, publish_topic: str, subscribe_topic: str, payload: str | None = None, timeout: float = 10.0
        ) -> Any: ...
        async def async_query_initial_state(self, min_interval: float = 3.0) -> None: ...
        async def async_sync_clock(self, timeout: float = 2.0, force: bool = False) -> int | None: ...
        async def async_check_and_refresh_token(
            self, force: bool = False, margin_seconds: int = 0, clock_offset: int | None = None
        ) -> bool: ...
        async def async_refresh_tokens(self) -> bool: ...
        def _schedule_rejected_retry(self, delay: float) -> None: ...
        @staticmethod
        def send_wake_on_lan(
            mac: str | list[str] | tuple[str, ...],
            broadcast_ip: str | None = None,
            port: int = 9,
            ip: str | None = None,
        ) -> bool: ...
        async def async_send_key(self, key: str) -> bool: ...
        async def async_send_command(self, command: str) -> bool: ...
        async def async_cycle_source(self) -> bool: ...
        async def async_launch_app_by_name(self, name_or_id: str) -> bool: ...
        async def async_change_source_by_name_or_id(self, target: str) -> bool: ...
        async def async_change_source(self, source_id: str, source_name: str | None = None) -> bool: ...
        async def async_launch_app(self, app_id: str, app_name: str, url: str) -> bool: ...
        async def async_send_text_input(self, text: str, action: str = "insert") -> bool: ...
        async def async_get_channel_list_info(self) -> bool: ...
        async def async_get_channel_list(self, list_para: str, list_name: str = "") -> bool: ...
        async def async_change_channel_param(self, channel_param: str) -> bool: ...
        async def async_set_picture_setting(self, menu_id: int, menu_value: str | int | float) -> bool: ...
        async def async_set_sound_setting(self, menu_id: int, menu_value: str | int | float) -> bool: ...
        async def async_upnp_play_uri(self, uri: str, metadata: str = "") -> bool: ...
