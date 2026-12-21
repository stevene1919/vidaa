"""Client for connecting to VIDAA Smart TV MQTT broker over TLS."""

from __future__ import annotations

import asyncio
import logging
from typing import TYPE_CHECKING, Any

from .client_helpers import ClientDiagnosticsAuthMixin
from .const import BRAND_MAP, DEFAULT_WOL_TIMEOUT
from .protocol import generate_initial_credentials, resolve_certificates
from .protocol.auth import (
    async_perform_token_refresh,
    async_probe_tv_auth_methods,
    is_token_expired,
)
from .protocol.auth_lifecycle import TokenLifecycleManager
from .protocol.connection import ConnectionManagerMixin, MqttSessionAdapter
from .protocol.topics import build_topic_paths
from .protocol.upnp import VidaaUpnpClient
from .tv.actions import TvActionsMixin
from .tv.callbacks import CallbackRegistryMixin
from .tv.fingerprint import get_tv_timestamp
from .tv.state import TvStateMixin
from .tv.tokens import TvTokenLifecycleMixin
from .tv.upnp_mixin import TvUpnpMixin

if TYPE_CHECKING:
    import aiohttp

__all__ = [
    "HisenseTvClient",
    "VidaaClient",
    "async_perform_token_refresh",
    "async_probe_tv_auth_methods",
    "get_tv_timestamp",
    "is_token_expired",
    "resolve_certificates",
]

_LOGGER = logging.getLogger(__name__)


class VidaaClient(
    CallbackRegistryMixin,
    TvStateMixin,
    ConnectionManagerMixin,
    TvActionsMixin,
    TvTokenLifecycleMixin,
    TvUpnpMixin,
    ClientDiagnosticsAuthMixin,
):
    """Client communicating with VIDAA OS Smart TV over local TLS/MQTT broker."""

    TOKEN_WATCH_INTERVAL = TokenLifecycleManager.TOKEN_WATCH_INTERVAL
    PROACTIVE_REFRESH_SETTLE_SECONDS = TokenLifecycleManager.PROACTIVE_REFRESH_SETTLE_SECONDS
    MAX_BROKER_REJECTION_ATTEMPTS = TokenLifecycleManager.MAX_BROKER_REJECTION_ATTEMPTS
    BROKER_REJECTION_DELAYS = TokenLifecycleManager.BROKER_REJECTION_DELAYS

    def __init__(
        self,
        ip: str,
        mac: str | None = None,
        secondary_mac: str | None = None,
        client_id: str | None = None,
        username: str | None = None,
        password: str | None = None,
        access_token: str | None = None,
        access_token_time: int | None = 0,
        access_token_duration: int | None = 2,
        refresh_token: str | None = None,
        refresh_token_time: int | None = 0,
        refresh_token_duration: int | None = 30,
        certfile: str | None = None,
        keyfile: str | None = None,
        ca_cert: str | None = None,
        use_ssl: bool = True,
        verify_ssl: bool = False,
        auth_profile: str = "auto",
        refresh_in_standby: bool = True,
        name: str | None = None,
        brand: str = "his",
        session: aiohttp.ClientSession | None = None,
    ) -> None:
        """Initialize the client."""
        self.ip = ip
        self.mac = mac
        self.secondary_mac = secondary_mac
        self.brand = "his" if (not brand or brand == "auto") else brand
        self.client_id = client_id or ""
        self.username = username or ""
        self.password = password or ""
        self.access_token = access_token
        self.access_token_time = int(access_token_time or 0)
        self.access_token_duration = int(access_token_duration or 0)
        self.refresh_token = refresh_token
        self.refresh_token_time = int(refresh_token_time or 0)
        self.refresh_token_duration = int(refresh_token_duration or 0)
        self.auth_profile = auth_profile
        # Renew tokens while the TV is in standby (for TVs that keep their MQTT broker up when switched off).
        self.refresh_in_standby = refresh_in_standby

        # If client_id was provided with an embedded brand tag ($<brand>$), verify it matches self.brand
        if (
            self.mac
            and self.brand
            and self.client_id
            and "$" in self.client_id
            and self.auth_profile not in ("legacy", "static")
            and f"${self.brand}$" not in self.client_id
        ):
            _LOGGER.info(
                "[%s] Client ID embedded brand does not match configured brand '%s'; regenerating initial credentials",
                self.ip,
                self.brand,
            )
            self.client_id, self.username, self.password = generate_initial_credentials(
                mac=self.mac,
                auth_profile=self.auth_profile,
                brand=self.brand,
            )
            self.access_token = None
            self.refresh_token = None

        if not name:
            brand_display = BRAND_MAP.get(self.brand, "Hisense")
            self.name = f"{brand_display} TV ({self.ip})"
        else:
            self.name = name

        # Legacy static authentication connects over TLS on port 36669 without presenting client certs
        if auth_profile in ("legacy", "static") and not use_ssl:
            use_ssl = True
        self.use_ssl = use_ssl
        self.verify_ssl = verify_ssl

        self.certfile: str | None = certfile
        self.keyfile: str | None = keyfile
        self.ca_cert: str | None = ca_cert

        # Runtime State
        self._init_runtime_state()

        self.mqtt_client: MqttSessionAdapter | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._mqtt_task: asyncio.Task[Any] | None = None
        self._query_task: asyncio.Task[Any] | None = None
        self._disconnect_debounce_handle: asyncio.TimerHandle | None = None
        self._background_tasks: set[asyncio.Task[Any]] = set()
        self._pending_queries: dict[str, list[asyncio.Future[Any]]] = {}
        self._auth_future: asyncio.Future[Any] | None = None
        self._auth_code_future: asyncio.Future[Any] | None = None
        self._token_future: asyncio.Future[Any] | None = None
        self._pairing_event_future: asyncio.Future[Any] | None = None
        self._connect_ack_future: asyncio.Future[Any] | None = None
        self._clock_sync_task: asyncio.Task[int | None] | None = None
        self._last_clock_sync_attempt: float | None = None
        self._last_clock_sync_ok: bool = False
        self._logged_connect_failure: bool = False
        self._logged_unavailable: bool = False
        self._refresh_session_paused: bool = False
        self._wake_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        self._init_callbacks()

        self._token_manager = TokenLifecycleManager(self)
        self._reconnect_lock = asyncio.Lock()
        self._last_reconnect_time: float = 0.0
        self._last_initial_query_time: float = 0.0

        # Topic paths
        self.topics = build_topic_paths(self.client_id)

        # UPnP Client for zero-cert fast reachability, volume, and playback state
        # (shares Home Assistant's aiohttp session when injected)
        self.upnp = VidaaUpnpClient(self.ip, session=session)

    @property
    def _query_timer(self) -> Any:
        return self._query_task

    @_query_timer.setter
    def _query_timer(self, value: Any) -> None:
        self._query_task = value

    def _update_wake_event(self) -> None:
        """Updates the wake event state based on connection and power telemetry."""
        wake_event = getattr(self, "_wake_event", None)
        if wake_event is not None:
            is_awake = bool(getattr(self, "connected", False) and getattr(self, "is_on", False))
            loop = getattr(self, "_loop", None)
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            action = wake_event.set if is_awake else wake_event.clear
            if running is not None and (loop is None or running is loop):
                action()
            elif loop is not None and loop.is_running():
                loop.call_soon_threadsafe(action)
            else:
                action()

    async def async_wait_until_awake(self, timeout: float = DEFAULT_WOL_TIMEOUT) -> bool:
        """Wait until TV is connected to MQTT and reports an active ON state."""
        if getattr(self, "connected", False) and getattr(self, "is_on", False):
            return True
        wake_event = getattr(self, "_wake_event", None)
        if wake_event is None:
            return bool(getattr(self, "connected", False) and getattr(self, "is_on", False))
        try:
            await asyncio.wait_for(wake_event.wait(), timeout=timeout)
            return bool(getattr(self, "connected", False) and getattr(self, "is_on", False))
        except TimeoutError:
            return bool(getattr(self, "connected", False) and getattr(self, "is_on", False))

    def _on_connect(self, client: Any, userdata: Any, flags: Any, rc: int) -> None:
        """Legacy callback compatibility shim for tests and external callers."""
        if hasattr(client, "loop_stop"):
            client.loop_stop()
        if hasattr(self, "_auth_future") and self._auth_future and not self._auth_future.done():
            self._auth_future.set_exception(Exception(f"MQTT connection rejected with code {rc}"))
            return
        if rc == 0:
            self._handle_connected(client, standard=True)
        else:
            self._token_manager.handle_auth_rejection(rc)

    def _on_disconnect(self, client: Any, userdata: Any, rc: int) -> None:
        """Legacy callback compatibility shim."""
        self._handle_disconnected()

    def _on_message(self, client: Any, userdata: Any, message: Any) -> None:
        """Legacy callback compatibility shim."""
        topic = getattr(message, "topic", "")
        payload = getattr(message, "payload", b"")
        if isinstance(payload, bytes):
            payload = payload.decode("utf-8", errors="ignore")
        self._handle_message(str(topic), payload)

    def _handle_incoming_message(self, topic: str, payload: str) -> None:
        """Alias for _handle_message for backwards compatibility."""
        self._handle_message(topic, payload)


# Backwards-compatible alias for migration
HisenseTvClient = VidaaClient
