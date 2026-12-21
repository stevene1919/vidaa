"""MQTT connection lifecycle callbacks, message routing, and publish/query operations."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from typing import Any

from ._types import _ClientAttrBase
from .dispatcher import dispatch_incoming_mqtt_message
from .mqtt_session import DISCONNECT_DEBOUNCE, standard_tv_topics

_LOGGER = logging.getLogger(__name__)

__all__ = ["ConnectionOperationsMixin"]


class ConnectionOperationsMixin(_ClientAttrBase):
    """Mixin providing MQTT callback dispatch, background task spawning, and publish/query ops."""

    # ------------------------------------------------------------------
    # Future helpers (all callers run on the event loop)
    # ------------------------------------------------------------------
    def _safe_set_future_result(self, future: asyncio.Future[Any] | None, result: Any) -> None:
        if future and not future.done():
            future.set_result(result)

    def _safe_set_future_exception(self, future: asyncio.Future[Any] | None, exception: Exception) -> None:
        if future and not future.done():
            future.set_exception(exception)

    # ------------------------------------------------------------------
    # Connection lifecycle callbacks
    # ------------------------------------------------------------------
    def _handle_connected(self, adapter: Any = None, standard: bool = True) -> None:
        debounce_handle = getattr(self, "_disconnect_debounce_handle", None)
        if debounce_handle is not None:
            debounce_handle.cancel()
            self._disconnect_debounce_handle = None
            _LOGGER.debug("[%s] Reconnected within debounce window; cancelled pending disconnect dispatch", self.ip)

        self.connected = True
        self._connected_time = time.time()
        self.auth_failed = False
        self._logged_connect_failure = False
        if getattr(self, "_logged_unavailable", False):
            self._logged_unavailable = False
            _LOGGER.info("[%s] Reconnected to TV MQTT broker", self.ip)
        else:
            _LOGGER.info("[%s] Connected to TV MQTT broker", self.ip)
        if hasattr(self, "_update_wake_event"):
            self._update_wake_event()
        self._dispatch_connected()
        if not standard:
            return
        if adapter is not None and hasattr(adapter, "subscribe"):
            with contextlib.suppress(Exception):
                adapter.subscribe(standard_tv_topics(self.topics.broadcast, self.topics.mobile))
        self._spawn(self.async_sync_clock(2.0))
        if self.refresh_token and not self._token_manager.refreshing_token:
            self._spawn(self._token_manager.async_proactive_token_refresh())
        prev_query = getattr(self, "_query_task", None)
        if prev_query is not None and not prev_query.done():
            prev_query.cancel()
        self._query_task = self._spawn(self._async_delayed_initial_query())

    async def _async_delayed_initial_query(self) -> None:
        await asyncio.sleep(0.5)
        await self.async_query_initial_state(min_interval=0.0)

        # Cold-boot query retry: On cold boot (or power on with Fast Power disabled),
        # Mosquitto starts 10-20 seconds before ui_service and platform_service.
        # Querying at 0.5s may be ignored. Retry queries until state is confirmed or max retries.
        for delay in (2.0, 3.0, 5.0, 10.0, 15.0):
            await asyncio.sleep(delay)
            if not self.connected:
                break
            if self.is_on:
                break
            last_standby = getattr(self, "_last_standby_time", 0.0)
            conn_time = getattr(self, "_connected_time", 0.0)
            if (
                isinstance(last_standby, (int, float))
                and isinstance(conn_time, (int, float))
                and last_standby >= conn_time > 0
            ):
                break
            _LOGGER.debug(
                "[%s] Retrying initial state query (cold-boot wait, elapsed %.1fs)",
                self.ip,
                delay,
            )
            await self.async_query_initial_state(min_interval=0.0)

    def _handle_disconnected(self, *, debounce: bool = True, notify: bool = True) -> None:
        was_connected = self.connected
        self.connected = False
        self._connected_time = 0.0
        self._last_initial_query_time = 0.0
        if hasattr(self, "_update_wake_event"):
            self._update_wake_event()

        debounce_handle = getattr(self, "_disconnect_debounce_handle", None)
        if debounce_handle is not None:
            debounce_handle.cancel()
            self._disconnect_debounce_handle = None

        for _topic, waiters in list(self._pending_queries.items()):
            for fut in waiters:
                self._safe_set_future_exception(fut, ConnectionError("Disconnected from TV MQTT broker"))
        self._pending_queries.clear()

        if not was_connected or not notify:
            return

        def _log_disconnect(suffix: str = "") -> None:
            if not getattr(self, "_logged_unavailable", False):
                self._logged_unavailable = True
                _LOGGER.info("[%s] Disconnected from TV MQTT broker%s", self.ip, suffix)
            else:
                _LOGGER.debug("[%s] Disconnected from TV MQTT broker%s", self.ip, suffix)

        def _fire_disconnect() -> None:
            self._disconnect_debounce_handle = None
            _log_disconnect(" (debounce elapsed)")
            self._dispatch_disconnected()

        loop = getattr(self, "_loop", None)
        if not loop:
            with contextlib.suppress(RuntimeError):
                loop = asyncio.get_running_loop()

        if debounce and loop and loop.is_running() and DISCONNECT_DEBOUNCE > 0:
            self._disconnect_debounce_handle = loop.call_later(DISCONNECT_DEBOUNCE, _fire_disconnect)
        else:
            _log_disconnect()
            self._dispatch_disconnected()

    def _handle_message(self, topic: str, payload: str) -> None:
        if hasattr(self, "_dispatch"):
            self._dispatch("raw_message", topic, payload)
        waiters = self._pending_queries.pop(topic, None)
        if waiters:
            for fut in waiters:
                self._safe_set_future_result(fut, payload)
        dispatch_incoming_mqtt_message(self, topic=topic, payload=payload)

    def _spawn(self, coro: Any) -> asyncio.Task[Any] | None:
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            if asyncio.iscoroutine(coro):
                coro.close()
            return None
        task = loop.create_task(coro)
        self._background_tasks.add(task)
        task.add_done_callback(self._background_tasks.discard)
        return task

    # ------------------------------------------------------------------
    # Publish / subscribe / query
    # ------------------------------------------------------------------
    async def async_publish(self, topic: str, payload: Any = None, timeout: float = 10.0) -> bool:
        """Publishes a message on the live session (returns False when disconnected)."""
        adapter = self.mqtt_client
        if not adapter or getattr(adapter, "closed", False) is True:
            return False
        try:
            res: Any = adapter.async_publish(topic, payload)
            if asyncio.iscoroutine(res) or isinstance(res, asyncio.Future):
                await asyncio.wait_for(res, timeout=timeout)
            return True
        except Exception as err:
            _LOGGER.debug("[%s] Publish to %s failed: %s", self.ip, topic, err)
            return False

    async def async_subscribe(self, topics: Any, timeout: float = 10.0) -> bool:
        """Subscribes on the live session (returns False when disconnected)."""
        adapter = self.mqtt_client
        if not adapter or getattr(adapter, "closed", False) is True:
            return False
        try:
            res: Any = adapter.async_subscribe(topics)
            if asyncio.iscoroutine(res) or isinstance(res, asyncio.Future):
                await asyncio.wait_for(res, timeout=timeout)
            return True
        except Exception as err:
            _LOGGER.debug("[%s] Subscribe to %s failed: %s", self.ip, topics, err)
            return False

    async def async_query(
        self, publish_topic: str, subscribe_topic: str, payload: str | None = None, timeout: float = 10.0
    ) -> Any:
        """Publishes a query and awaits the JSON response on ``subscribe_topic``."""
        if not self.mqtt_client or getattr(self.mqtt_client, "closed", False) is True:
            raise Exception("MQTT client not initialized")
        loop = asyncio.get_running_loop()
        future: asyncio.Future[Any] = loop.create_future()
        self._pending_queries.setdefault(subscribe_topic, []).append(future)
        try:
            await self.async_subscribe(subscribe_topic)
            await self.async_publish(publish_topic, payload)
            result = await asyncio.wait_for(future, timeout=timeout)
            return json.loads(result)
        except Exception as error:
            _LOGGER.error("Error querying %s: %s", publish_topic, error)
            raise
        finally:
            waiters = self._pending_queries.get(subscribe_topic)
            if waiters and future in waiters:
                waiters.remove(future)
                if not waiters:
                    self._pending_queries.pop(subscribe_topic, None)
