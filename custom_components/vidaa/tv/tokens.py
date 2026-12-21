"""Token lifecycle and clock synchronization mixin for VidaaClient."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
import sys
import time
from typing import Any

from ..tv.fingerprint import get_tv_timestamp
from .token_helpers import (
    TokenCompatMixin,
    _get_is_token_expired_fn,
    _get_perform_token_refresh_fn,
    _get_tv_timestamp_fn,
    _run_sync,
)

_LOGGER = logging.getLogger(__name__)


class TvTokenLifecycleMixin(TokenCompatMixin):
    """Delegator properties and methods for token lifecycle and TV clock sync."""

    # --------------------------------------------------------------------------
    # Clock Synchronization & Token Refresh
    # --------------------------------------------------------------------------
    CLOCK_SYNC_COOLDOWN_SECONDS = 5.0

    async def async_sync_clock(self, timeout: float = 2.0, force: bool = False) -> int | None:
        """Queries TV UPnP HTTP header to synchronize system clocks and calculate drift offset."""
        sync_fn = self.__dict__.get("sync_clock")
        if sync_fn is not None and callable(sync_fn):
            res = sync_fn(timeout=timeout)
            if inspect.iscoroutine(res):
                val = await res
                return int(val) if val is not None else None
            return int(res) if res is not None else None

        now = time.monotonic()
        if not force:
            last_attempt = getattr(self, "_last_clock_sync_attempt", None)
            if isinstance(last_attempt, (int, float)) and (now - last_attempt) < self.CLOCK_SYNC_COOLDOWN_SECONDS:
                if getattr(self, "_last_clock_sync_ok", False):
                    return self.clock_offset
                return None

        in_flight = getattr(self, "_clock_sync_task", None)
        if in_flight is not None and not in_flight.done():
            return await asyncio.shield(in_flight)

        async def _do_sync() -> int | None:
            self._last_clock_sync_attempt = time.monotonic()
            tv_timestamp = await self.upnp.async_get_tv_timestamp(timeout=timeout)
            if tv_timestamp is None:
                tokens_mod = sys.modules.get("custom_components.vidaa.tv.tokens")
                get_ts_helper = getattr(tokens_mod, "_get_tv_timestamp_fn", _get_tv_timestamp_fn)
                fn = get_ts_helper()
                # Only run legacy synchronous fallback when explicitly monkeypatched
                # (e.g. unit tests); in runtime, self.upnp.async_get_tv_timestamp
                # already probed the exact same UPnP ports asynchronously via aiohttp.
                if fn is not get_tv_timestamp:
                    try:
                        if inspect.iscoroutinefunction(fn):
                            tv_timestamp = await fn(self.ip, timeout=timeout)
                        else:
                            tv_timestamp = await asyncio.to_thread(fn, self.ip, timeout=timeout)
                    except Exception:
                        tv_timestamp = None
            if tv_timestamp:
                self._last_clock_sync_ok = True
                self.tv_timestamp = tv_timestamp
                self.clock_offset = tv_timestamp - int(time.time())
                self.last_clock_sync = time.time()
                _LOGGER.debug(
                    "[%s] Synchronized TV clock: %d (offset: %d s)",
                    self.ip,
                    tv_timestamp,
                    self.clock_offset,
                )
                self._dispatch_clock_drift_update(self.clock_offset)
                return self.clock_offset
            self._last_clock_sync_ok = False
            return None

        task = asyncio.create_task(_do_sync())
        self._clock_sync_task = task
        try:
            return await task
        finally:
            if getattr(self, "_clock_sync_task", None) is task:
                self._clock_sync_task = None

    def sync_clock(self, timeout: float = 2.0, force: bool = False) -> int | None:
        """Synchronous (CLI) wrapper for async_sync_clock."""
        return _run_sync(self.async_sync_clock(timeout, force=force))

    async def async_check_and_refresh_token(
        self,
        force: bool = False,
        margin_seconds: int = 0,
        clock_offset: int | None = None,
    ) -> bool:
        """Checks access token expiration and triggers refresh via refresh token if necessary."""
        sync_fn = self.__dict__.get("check_and_refresh_token")
        if sync_fn is not None and callable(sync_fn):
            res = sync_fn(force=force, margin_seconds=margin_seconds, clock_offset=clock_offset)
            if asyncio.iscoroutine(res):
                return bool(await res)
            return bool(res)

        if not self.refresh_token:
            return False

        effective_offset = self.clock_offset if clock_offset is None else clock_offset

        if not force and self.access_token:
            exp_fn = _get_is_token_expired_fn()
            if not exp_fn(
                self.access_token_time,
                self.access_token_duration,
                margin_seconds=margin_seconds,
                clock_offset=effective_offset,
            ):
                return False
            _LOGGER.debug(
                "[%s] Access token expired or within margin (clock_offset=%d), initiating refresh",
                self.ip,
                effective_offset,
            )

        return await self.async_refresh_tokens()

    def check_and_refresh_token(
        self,
        force: bool = False,
        margin_seconds: int = 0,
        clock_offset: int | None = None,
    ) -> bool:
        """Synchronous (CLI) wrapper for async_check_and_refresh_token."""
        if not self.refresh_token:
            return False
        return _run_sync(self.async_check_and_refresh_token(force, margin_seconds, clock_offset))

    async def async_refresh_tokens(self) -> bool:
        """Connects with the refresh token to obtain a fresh access token."""
        sync_fn = self.__dict__.get("refresh_tokens")
        if sync_fn is not None and callable(sync_fn):
            res = sync_fn()
            if asyncio.iscoroutine(res):
                return bool(await res)
            return bool(res)

        await self.async_sync_clock(timeout=2.0)

        mqtt_task = getattr(self, "_mqtt_task", None)
        had_session = self.mqtt_client is not None or (mqtt_task is not None and not mqtt_task.done())
        self._refresh_session_paused = True
        refreshed = False
        cancelled = False
        try:
            if had_session:
                await self._async_stop_session()

            refresh_status: dict[str, Any] = {}
            perform_fn = _get_perform_token_refresh_fn()
            updated_data = await perform_fn(
                ip=self.ip,
                client_id=self.client_id,
                username=self.username,
                refresh_token=self.refresh_token or "",
                certfile=self.certfile,
                keyfile=self.keyfile,
                ca_cert=self.ca_cert,
                verify_ssl=self.verify_ssl,
                out_status=refresh_status,
                use_ssl=self.use_ssl,
            )
            self._last_refresh_connect_rc = refresh_status.get("connect_rc")

            new_access = updated_data.get("accesstoken") if isinstance(updated_data, dict) else None
            if isinstance(updated_data, dict) and new_access:
                now_tv = int(time.time()) + self.clock_offset
                self.access_token = str(new_access)
                self.access_token_time = int(updated_data.get("accesstoken_time") or now_tv)
                self.access_token_duration = int(updated_data.get("accesstoken_duration_day") or 2)
                self.refresh_token = str(updated_data.get("refreshtoken") or self.refresh_token or "") or None
                self.refresh_token_time = int(updated_data.get("refreshtoken_time") or now_tv)
                self.refresh_token_duration = int(
                    updated_data.get("refreshtoken_duration_day")
                    or updated_data.get("refresh_token_duration_day")
                    or 30
                )
                self._dispatch_token_refreshed()
                refreshed = True
        except asyncio.CancelledError:
            cancelled = True
            raise
        finally:
            self._refresh_session_paused = False
            if had_session and not cancelled and not getattr(self._token_manager, "token_watch_closed", False):
                if not refreshed:
                    _LOGGER.warning(
                        "[%s] Token refresh failed (TV in standby or unreachable); restoring MQTT connection with the current access token",
                        self.ip,
                    )
                    with contextlib.suppress(Exception):
                        await self.async_connect_and_run()
                else:
                    await self.async_connect_and_run()

        return refreshed

    def refresh_tokens(self) -> bool:
        """Synchronous (CLI) wrapper for async_refresh_tokens."""
        return _run_sync(self.async_refresh_tokens())
