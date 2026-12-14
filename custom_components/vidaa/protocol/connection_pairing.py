"""Pairing session and lifecycle convenience mixin for MQTT connections."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from typing import Any

from ._types import _ClientAttrBase

_LOGGER = logging.getLogger(__name__)


class ConnectionLifecycleMixin(_ClientAttrBase):
    """Mixin providing pairing session, reconnect, disconnect, and CLI sync wrappers."""

    async def async_open_pairing_session(
        self,
        client_id: str,
        username: str,
        password: str,
        timeout: float = 10.0,
    ) -> None:
        """Opens a single (non-reconnecting) session for PIN pairing and awaits CONNACK.

        Raises the CONNACK rejection immediately (so the profile cascade can fall
        back) or a timeout error. The session stays open until ``async_disconnect``.
        """
        ssl_ctx = await self._async_build_ssl_context()
        await self._async_stop_session()
        loop = asyncio.get_running_loop()
        self._loop = loop
        ready: asyncio.Future[Any] = loop.create_future()
        self._mqtt_task = loop.create_task(
            self._mqtt_session_loop(
                client_id, username, password, ssl_ctx, reconnect=False, standard=False, ready=ready
            ),
            name=f"vidaa_pairing_{self.ip}",
        )
        try:
            await asyncio.wait_for(asyncio.shield(ready), timeout=timeout)
        except TimeoutError:
            await self._async_stop_session()
            raise Exception("Cannot connect to TV MQTT Broker (connection timeout)") from None
        except Exception:
            await self._async_stop_session()
            raise

    def nudge_reconnect(self) -> None:
        """Nudge the background MQTT supervisor to attempt immediate reconnection."""
        event = getattr(self, "_reconnect_event", None)
        if event is not None:
            loop = getattr(self, "_loop", None)
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is not None and (loop is None or running is loop):
                event.set()
            elif loop is not None and loop.is_running():
                loop.call_soon_threadsafe(event.set)
            else:
                event.set()

    async def async_ensure_connected(self, min_interval: float = 5.0) -> bool:
        """Ensures the MQTT session is running, rate-limiting reconnect attempts."""
        sync_fn = self.__dict__.get("ensure_connected")
        if sync_fn is not None and callable(sync_fn):
            res = sync_fn(min_interval=min_interval)
            if asyncio.iscoroutine(res):
                return bool(await res)
            return bool(res)

        if self.connected and self.mqtt_client:
            return True

        if getattr(self, "_refresh_session_paused", False) or getattr(self._token_manager, "refreshing_token", False):
            _LOGGER.debug("[%s] Skipping reconnection attempt: token refresh in progress", self.ip)
            return False

        mqtt_task = getattr(self, "_mqtt_task", None)
        if mqtt_task is not None and not mqtt_task.done():
            self.nudge_reconnect()
            return True

        now = time.time()
        if now - self._last_reconnect_time < min_interval:
            _LOGGER.debug(
                "[%s] Skipping reconnection attempt: last attempt was %.1fs ago (min interval: %.1fs)",
                self.ip,
                now - self._last_reconnect_time,
                min_interval,
            )
            return False
        token_mgr = getattr(self, "_token_manager", None)
        refresh_lock = getattr(token_mgr, "refresh_lock", None)
        claimed_refresh = False
        refresh_gen = 0
        if token_mgr is not None and refresh_lock is not None:
            async with refresh_lock:
                if getattr(self, "_refresh_session_paused", False) or getattr(token_mgr, "refreshing_token", False):
                    _LOGGER.debug("[%s] Skipping reconnection attempt: token refresh in progress", self.ip)
                    return False
                token_mgr.refreshing_token = True
                refresh_gen = getattr(token_mgr, "_refresh_generation", 0) + 1
                token_mgr._refresh_generation = refresh_gen
                claimed_refresh = True

        self._last_reconnect_time = now
        _LOGGER.debug("[%s] Ensuring MQTT connection to TV...", self.ip)
        try:
            try:
                await self.async_check_and_refresh_token()
            finally:
                if claimed_refresh and token_mgr is not None and refresh_lock is not None:
                    async with refresh_lock:
                        if getattr(token_mgr, "_refresh_generation", 0) == refresh_gen:
                            token_mgr.refreshing_token = False
            await self.async_connect_and_run()
            return True
        except Exception as e:
            _LOGGER.error("[%s] Error during ensure_connected: %s", self.ip, e)
            return False

    def ensure_connected(self, min_interval: float = 5.0) -> bool:
        """Synchronous wrapper for async_ensure_connected (CLI usage)."""
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                running = asyncio.get_running_loop()
            except RuntimeError:
                running = None
            if running is loop:
                raise RuntimeError("Synchronous ensure_connected called from event loop")
            return asyncio.run_coroutine_threadsafe(self.async_ensure_connected(min_interval), loop).result(timeout=10)
        return asyncio.run(self.async_ensure_connected(min_interval))

    async def async_disconnect(self) -> None:
        """Cleanly stops the MQTT session and all background tasks."""
        current = None
        with contextlib.suppress(RuntimeError):
            current = asyncio.current_task()
        self._token_manager.stop_token_watch()
        self._token_manager.cancel_rejected_retry()
        clock_task = getattr(self, "_clock_sync_task", None)
        if clock_task is not None and clock_task is not current:
            if not clock_task.done():
                clock_task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await clock_task
            self._clock_sync_task = None
        await self._async_stop_session()
        pending: list[asyncio.Future[Any]] = []
        tracked_tasks = list(self._background_tasks) + list(getattr(self._token_manager, "_tracked_tasks", ()))
        for task in tracked_tasks:
            if task is not current:
                if not task.done():
                    task.cancel()
                if isinstance(task, asyncio.Future) and task not in pending:
                    pending.append(task)
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        if hasattr(self, "upnp") and self.upnp:
            await self.upnp.close()

    def connect_and_run(self) -> None:
        """Starts the MQTT session; for standalone CLI tools outside HA."""
        loop = self._loop
        if loop is None or loop.is_closed():
            try:
                loop = asyncio.get_running_loop()
            except RuntimeError:
                import threading

                loop = asyncio.new_event_loop()
                self._loop = loop
                t = threading.Thread(target=loop.run_forever, daemon=True, name=f"hisense_loop_{self.ip}")
                t.start()
        if loop.is_running():
            asyncio.run_coroutine_threadsafe(self.async_connect_and_run(), loop).result(timeout=10)
        else:
            loop.run_until_complete(self.async_connect_and_run())

    def disconnect(self) -> None:
        """Non-blocking disconnect: schedules teardown on the client's loop."""
        loop = self._loop
        if loop is None or loop.is_closed():
            self.mqtt_client = None
            self.connected = False
            return
        try:
            running = asyncio.get_running_loop()
        except RuntimeError:
            running = None
        if running is loop:
            loop.create_task(self.async_disconnect())
        elif loop.is_running():
            asyncio.run_coroutine_threadsafe(self.async_disconnect(), loop).result(timeout=10)
        else:
            loop.run_until_complete(self.async_disconnect())
