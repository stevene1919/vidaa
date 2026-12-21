"""Native asyncio MQTT connection supervisor and session lifecycle (aiomqtt)."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
from typing import Any

from aiomqtt import Client, MqttError, ProtocolVersion
from aiomqtt.exceptions import MqttConnectError

from .auth import build_mqtt_ssl_context, extract_connect_rc
from .connection_ops import ConnectionOperationsMixin
from .connection_pairing import ConnectionLifecycleMixin
from .mqtt_session import (
    AUTH_REJECTION_CODES,
    DISCONNECT_DEBOUNCE,
    MQTT_PORT,
    RECONNECT_MAX_DELAY,
    RECONNECT_MIN_DELAY,
    MqttSessionAdapter,
    decode_mqtt_payload,
    standard_tv_topics,
)

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "AUTH_REJECTION_CODES",
    "DISCONNECT_DEBOUNCE",
    "ConnectionManagerMixin",
    "MqttSessionAdapter",
    "standard_tv_topics",
]


class ConnectionManagerMixin(ConnectionOperationsMixin, ConnectionLifecycleMixin):
    """Mixin providing aiomqtt connection supervision and lifecycle management."""

    async def _async_build_ssl_context(self) -> Any:
        """Builds and loads the client TLS context off the event loop (disk I/O)."""

        def _load_ssl() -> Any:
            certfile = self.certfile
            keyfile = self.keyfile
            ca_cert = self.ca_cert
            if self.use_ssl and self.auth_profile not in ("legacy", "static"):
                from ..protocol import resolve_ca_certificate, resolve_certificates

                if (
                    not certfile
                    or not keyfile
                    or (
                        (isinstance(certfile, str) and certfile.lower().endswith((".p12", ".pfx")))
                        or (isinstance(keyfile, str) and keyfile.lower().endswith((".p12", ".pfx")))
                    )
                ):
                    certfile, keyfile = resolve_certificates(
                        auth_profile=self.auth_profile, certfile=certfile, keyfile=keyfile
                    )
                    self.certfile, self.keyfile = certfile, keyfile
                ca_cert = resolve_ca_certificate(ca_cert)
                self.ca_cert = ca_cert

            has_client_cert = bool(
                self.use_ssl
                and certfile
                and keyfile
                and (
                    self.auth_profile not in ("legacy", "static")
                    or (os.path.isfile(certfile) and os.path.isfile(keyfile))
                )
            )
            return build_mqtt_ssl_context(
                certfile if has_client_cert else None,
                keyfile if has_client_cert else None,
                ca_cert,
                self.verify_ssl,
                self.use_ssl,
            )

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _load_ssl)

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
    ) -> None:
        """Runs one or more aiomqtt sessions, routing messages until cancelled."""
        loop = asyncio.get_running_loop()
        delay = RECONNECT_MIN_DELAY
        try:
            while True:
                adapter: MqttSessionAdapter | None = None
                was_cancelled = False
                try:
                    async with Client(
                        hostname=self.ip,
                        port=MQTT_PORT,
                        username=username,
                        password=password,
                        identifier=client_id,
                        tls_context=ssl_ctx,
                        protocol=ProtocolVersion.V311,
                        clean_session=True,
                        keepalive=60,
                        timeout=10,
                    ) as session:
                        adapter = MqttSessionAdapter(session, loop)
                        self.mqtt_client = adapter
                        delay = RECONNECT_MIN_DELAY
                        self._handle_connected(adapter, standard)
                        if ready is not None and not ready.done():
                            ready.set_result(True)
                        async for message in session.messages:
                            self._handle_message(str(message.topic), decode_mqtt_payload(message.payload))
                except asyncio.CancelledError:
                    was_cancelled = True
                    raise
                except MqttConnectError as err:
                    rc = extract_connect_rc(err)
                    self.connected = False
                    if not getattr(self, "_logged_connect_failure", False):
                        self._logged_connect_failure = True
                        _LOGGER.warning("[%s] Failed to connect to TV MQTT broker (return code: %d)", self.ip, rc)
                    else:
                        _LOGGER.debug("[%s] Failed to connect to TV MQTT broker (return code: %d)", self.ip, rc)
                    rejected = Exception(
                        f"MQTT connection rejected with code {rc} (Not authorized / invalid credentials)"
                    )
                    if ready is not None and not ready.done():
                        ready.set_exception(rejected)
                    if self._auth_future and not self._auth_future.done():
                        self._safe_set_future_exception(self._auth_future, rejected)
                        return
                    if rc in AUTH_REJECTION_CODES:
                        if standard:
                            self._spawn(self._token_manager.async_handle_auth_rejection(rc))
                        return
                except (MqttError, OSError) as err:
                    _LOGGER.debug("[%s] MQTT session error: %s", self.ip, err)
                    if ready is not None and not ready.done():
                        ready.set_exception(Exception(f"Cannot connect to TV MQTT Broker: {err}"))
                finally:
                    if adapter is not None:
                        adapter.close()
                        if self.mqtt_client is adapter:
                            self.mqtt_client = None
                    if was_cancelled:
                        self._handle_disconnected(debounce=False, notify=False)
                    else:
                        self._handle_disconnected()
                if not reconnect:
                    return
                try:
                    if getattr(self, "_reconnect_event", None) is None:
                        self._reconnect_event = asyncio.Event()
                    await asyncio.wait_for(self._reconnect_event.wait(), timeout=delay)
                    delay = RECONNECT_MIN_DELAY
                    self._reconnect_event.clear()
                except TimeoutError:
                    delay = min(delay * 2, RECONNECT_MAX_DELAY)
        finally:
            if getattr(self, "_mqtt_task", None) is asyncio.current_task():
                self._mqtt_task = None

    async def _async_stop_session(self) -> None:
        """Cancels the running MQTT supervisor task and waits for teardown."""
        debounce_handle = getattr(self, "_disconnect_debounce_handle", None)
        if debounce_handle is not None:
            debounce_handle.cancel()
            self._disconnect_debounce_handle = None
        task, self._mqtt_task = self._mqtt_task, None
        query_task, self._query_task = self._query_task, None
        if query_task is not None:
            query_task.cancel()
        if task is not None and not task.done():
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        debounce_handle = getattr(self, "_disconnect_debounce_handle", None)
        if debounce_handle is not None:
            debounce_handle.cancel()
            self._disconnect_debounce_handle = None
        if self.mqtt_client is not None:
            with contextlib.suppress(Exception):
                self.mqtt_client.close()
            self.mqtt_client = None
        self.connected = False

    async def async_connect_and_run(self) -> None:
        """Starts the persistent supervised MQTT session using the access token as password.

        Raises ``FileNotFoundError``/``ssl.SSLError`` immediately when the client
        certificate cannot be loaded, so setup can surface ``ConfigEntryNotReady``.
        """
        sync_fn = self.__dict__.get("connect_and_run")
        if sync_fn is not None and callable(sync_fn):
            res = sync_fn()
            if asyncio.iscoroutine(res):
                await res
            return

        if not self.access_token or not self.client_id or not self.username:
            _LOGGER.error(
                "[%s] Cannot connect to TV: missing credentials (client_id, username, or access_token)", self.ip
            )
            self._dispatch_auth_failed()
            return
        async with self._reconnect_lock:
            ssl_ctx = await self._async_build_ssl_context()
            await self._async_stop_session()
            loop = asyncio.get_running_loop()
            self._loop = loop
            _LOGGER.debug("[%s] Starting background MQTT connection task", self.ip)
            self._mqtt_task = loop.create_task(
                self._mqtt_session_loop(
                    self.client_id,
                    self.username,
                    self.access_token,
                    ssl_ctx,
                    reconnect=True,
                    standard=True,
                ),
                name=f"vidaa_mqtt_{self.ip}",
            )
            self._token_manager.start_token_watch()
