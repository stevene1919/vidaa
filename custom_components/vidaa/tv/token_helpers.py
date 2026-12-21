"""Token lifecycle helper functions and backward-compatibility property mixin."""

from __future__ import annotations

import asyncio
import sys
from collections.abc import Coroutine
from typing import Any

from ..protocol._types import _ClientAttrBase
from ..protocol.auth import async_perform_token_refresh, is_token_expired
from ..tv.fingerprint import get_tv_timestamp


def _get_perform_token_refresh_fn() -> Any:
    cl = sys.modules.get("custom_components.vidaa.client") or sys.modules.get("custom_components.hisense_vidaa.client")
    if cl and hasattr(cl, "async_perform_token_refresh"):
        return cl.async_perform_token_refresh
    return async_perform_token_refresh


def _get_is_token_expired_fn() -> Any:
    cl = sys.modules.get("custom_components.vidaa.client") or sys.modules.get("custom_components.hisense_vidaa.client")
    if cl and hasattr(cl, "is_token_expired"):
        return cl.is_token_expired
    return is_token_expired


def _get_tv_timestamp_fn() -> Any:
    cl = sys.modules.get("custom_components.vidaa.client") or sys.modules.get("custom_components.hisense_vidaa.client")
    if cl and hasattr(cl, "get_tv_timestamp"):
        return cl.get_tv_timestamp
    return get_tv_timestamp


def _run_sync[T](coro: Coroutine[Any, Any, T]) -> T:
    """Runs a coroutine to completion from synchronous (CLI) code."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)
    coro.close()
    raise RuntimeError("Synchronous client API called from a running event loop; use the async_* variant")


class TokenCompatMixin(_ClientAttrBase):
    """Backward-compatibility delegator properties for TokenLifecycleManager."""

    @property
    def _refresh_lock(self) -> asyncio.Lock:
        return self._token_manager.refresh_lock

    @property
    def _refreshing_token(self) -> bool:
        return self._token_manager.refreshing_token

    @_refreshing_token.setter
    def _refreshing_token(self, value: bool) -> None:
        self._token_manager.refreshing_token = value

    @property
    def _last_refresh_attempt(self) -> float:
        return self._token_manager.last_refresh_attempt

    @_last_refresh_attempt.setter
    def _last_refresh_attempt(self, value: float) -> None:
        self._token_manager.last_refresh_attempt = value

    @property
    def _last_awake_refresh_attempt(self) -> float:
        return self._token_manager.last_awake_refresh_attempt

    @_last_awake_refresh_attempt.setter
    def _last_awake_refresh_attempt(self, value: float) -> None:
        self._token_manager.last_awake_refresh_attempt = value

    @property
    def _rejected_refresh_failures(self) -> int:
        return self._token_manager.rejected_refresh_failures

    @_rejected_refresh_failures.setter
    def _rejected_refresh_failures(self, value: int) -> None:
        self._token_manager.rejected_refresh_failures = value

    @property
    def _broker_rejection_failures(self) -> int:
        return self._token_manager.broker_rejection_failures

    @_broker_rejection_failures.setter
    def _broker_rejection_failures(self, value: int) -> None:
        self._token_manager.broker_rejection_failures = value

    @property
    def _last_refresh_connect_rc(self) -> int | None:
        return self._token_manager.last_refresh_connect_rc

    @_last_refresh_connect_rc.setter
    def _last_refresh_connect_rc(self, value: int | None) -> None:
        self._token_manager.last_refresh_connect_rc = value

    @property
    def _token_watch(self) -> asyncio.Task[Any] | None:
        return self._token_manager.token_watch_task

    @property
    def _token_watch_closed(self) -> bool:
        return self._token_manager.token_watch_closed

    @_token_watch_closed.setter
    def _token_watch_closed(self, value: bool) -> None:
        self._token_manager.token_watch_closed = value

    def _start_token_watch(self) -> None:
        self._token_manager.start_token_watch()

    def _stop_token_watch(self) -> None:
        self._token_manager.stop_token_watch()

    def _token_watch_tick(self) -> None:
        self._token_manager._token_watch_tick()

    def _maybe_refresh_while_awake(self) -> None:
        self._token_manager.maybe_refresh_while_awake()

    def _proactive_token_refresh(self) -> None:
        self._token_manager.proactive_token_refresh()

    def _schedule_rejected_retry(self, delay: float) -> None:
        self._token_manager.schedule_rejected_retry(delay)

    def _rejected_retry_fire(self) -> None:
        self._token_manager._rejected_retry_fire()

    def _cancel_rejected_retry(self) -> None:
        self._token_manager.cancel_rejected_retry()

    def _refresh_token_and_update_creds(self) -> None:
        self._token_manager.refresh_token_and_update_creds()
