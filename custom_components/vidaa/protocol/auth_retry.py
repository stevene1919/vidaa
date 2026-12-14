"""Retry scheduling and broker-rejection recovery mixin for TokenLifecycleManager."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from typing import TYPE_CHECKING, Any

from .auth import is_token_expired

if TYPE_CHECKING:
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)


def _get_current_task() -> asyncio.Task[Any] | None:
    """Return the currently running asyncio task, or None outside a task."""
    with contextlib.suppress(RuntimeError):
        return asyncio.current_task()
    return None


def _resolve_is_token_expired() -> Any:
    mod = sys.modules.get("custom_components.vidaa.protocol.auth_lifecycle")
    return getattr(mod, "is_token_expired", is_token_expired)


class AuthRetryMixin:
    """Mixin providing rejected-connection retry scheduling and token refresh recovery."""

    if TYPE_CHECKING:
        client: VidaaClient
        refresh_lock: asyncio.Lock
        refreshing_token: bool
        _auth_refresh_entered: bool
        rejected_refresh_failures: int
        rejected_retry_task: asyncio.Task[Any] | None
        auth_refresh_task: asyncio.Task[Any] | None
        broker_rejection_failures: int
        last_refresh_connect_rc: int | None
        MAX_BROKER_REJECTION_ATTEMPTS: int
        BROKER_REJECTION_DELAYS: tuple[float, ...]

        def _spawn_task(self, coro: Any) -> asyncio.Task[Any] | None: ...
        async def async_handle_auth_rejection(self, rc: int) -> None: ...

    def schedule_rejected_retry(self, delay: float) -> None:
        """Schedules a delayed reconnection attempt after rejection."""
        self.cancel_rejected_retry(include_auth_task=False)
        self.rejected_retry_task = self._spawn_task(self._rejected_retry_runner(delay))
        _LOGGER.debug("[%s] Next reconnect attempt in %.0f s", self.client.ip, delay)

    async def _rejected_retry_runner(self, delay: float) -> None:
        """Waits delay seconds and triggers reconnection or token refresh."""
        await asyncio.sleep(delay)
        self.rejected_retry_task = None
        exp_fn = _resolve_is_token_expired()
        try:
            if self.client.refresh_token and not exp_fn(
                self.client.refresh_token_time,
                self.client.refresh_token_duration,
                clock_offset=self.client.clock_offset,
            ):
                await self.async_handle_auth_rejection(self.last_refresh_connect_rc or 5)
            else:
                await self.client.async_connect_and_run()
        except Exception as e:
            _LOGGER.debug("[%s] Scheduled reconnect failed: %s", self.client.ip, e)

    def _rejected_retry_fire(self) -> None:
        """Immediate retry trigger for tests or manual invocation."""
        exp_fn = _resolve_is_token_expired()
        try:
            asyncio.get_running_loop()
            if self.client.refresh_token and not exp_fn(
                self.client.refresh_token_time,
                self.client.refresh_token_duration,
                clock_offset=self.client.clock_offset,
            ):
                self._retry_fire_task = self._spawn_task(
                    self.async_handle_auth_rejection(self.last_refresh_connect_rc or 5)
                )
            else:
                self._retry_fire_task = self._spawn_task(self.client.async_connect_and_run())
        except RuntimeError:
            if self.client.refresh_token and not exp_fn(
                self.client.refresh_token_time,
                self.client.refresh_token_duration,
                clock_offset=self.client.clock_offset,
            ):
                asyncio.run(self.async_handle_auth_rejection(self.last_refresh_connect_rc or 5))
            else:
                asyncio.run(self.client.async_connect_and_run())

    def cancel_rejected_retry(self, *, include_auth_task: bool = True) -> None:
        """Cancels any pending rejection retry or auth refresh task."""
        current = _get_current_task()
        if self.rejected_retry_task is not None:
            if self.rejected_retry_task is not current:
                self.rejected_retry_task.cancel()
            self.rejected_retry_task = None
        if not include_auth_task:
            return
        auth_task = getattr(self, "auth_refresh_task", None)
        if auth_task is not None:
            if auth_task is not current:
                auth_task.cancel()
            self.auth_refresh_task = None

    async def async_refresh_token_and_update_creds(self) -> None:
        """Attempts token refresh and dispatches reauth if broker repeatedly rejects."""
        self._auth_refresh_entered = True
        client = self.client
        exp_fn = _resolve_is_token_expired()
        try:
            if await client.async_check_and_refresh_token(force=True):
                _LOGGER.info("[%s] Token successfully refreshed on connection failure.", client.ip)
                self.rejected_refresh_failures = 0
                self.broker_rejection_failures = 0
                self.cancel_rejected_retry()
                if not client.connected and client.access_token and client.client_id and client.username:
                    await client.async_connect_and_run()
            else:
                self.rejected_refresh_failures += 1
                if self.last_refresh_connect_rc in (4, 5, 134, 135):
                    self.broker_rejection_failures += 1
                else:
                    self.broker_rejection_failures = 0

                if self.broker_rejection_failures >= self.MAX_BROKER_REJECTION_ATTEMPTS:
                    _LOGGER.warning(
                        "[%s] Refresh token actively rejected by broker %d times (rc: %s). "
                        "TV likely invalidated all tokens (firmware update / power-cycle). "
                        "Triggering reauthentication.",
                        client.ip,
                        self.broker_rejection_failures,
                        self.last_refresh_connect_rc,
                    )
                    self.cancel_rejected_retry()
                    client._dispatch_auth_failed()
                    return
                if not client.refresh_token or exp_fn(
                    client.refresh_token_time,
                    client.refresh_token_duration,
                    clock_offset=client.clock_offset,
                ):
                    _LOGGER.warning("[%s] Refresh token is missing or expired. Reauthentication required.", client.ip)
                    self.cancel_rejected_retry()
                    client._dispatch_auth_failed()
                    return

                if self.broker_rejection_failures > 0:
                    delay_idx = min(self.broker_rejection_failures - 1, len(self.BROKER_REJECTION_DELAYS) - 1)
                    backoff = float(self.BROKER_REJECTION_DELAYS[delay_idx])
                    delay_str = f"{int(backoff)}s"
                    attempt_str = f"{self.broker_rejection_failures}/{self.MAX_BROKER_REJECTION_ATTEMPTS}"
                else:
                    backoff = float(min(60 * (2**self.rejected_refresh_failures), 1800))
                    delay_str = f"{int(backoff // 60)} min" if backoff >= 60 else f"{int(backoff)}s"
                    attempt_str = str(self.rejected_refresh_failures)

                if self.broker_rejection_failures <= 1 and self.rejected_refresh_failures == 1:
                    _LOGGER.warning(
                        "[%s] Token refresh after rejected connection failed (attempt %s); next retry in %s",
                        client.ip,
                        attempt_str,
                        delay_str,
                    )
                else:
                    _LOGGER.debug(
                        "[%s] Token refresh after rejected connection failed (attempt %s); next retry in %s",
                        client.ip,
                        attempt_str,
                        delay_str,
                    )

                if hasattr(self.client, "_schedule_rejected_retry"):
                    self.client._schedule_rejected_retry(backoff)
                else:
                    self.schedule_rejected_retry(backoff)
        except Exception as e:
            _LOGGER.warning("[%s] Background token refresh error: %s", client.ip, e)
            if not client.refresh_token or exp_fn(
                client.refresh_token_time,
                client.refresh_token_duration,
                clock_offset=client.clock_offset,
            ):
                self.cancel_rejected_retry()
                client._dispatch_auth_failed()
        finally:
            async with self.refresh_lock:
                self.refreshing_token = False
            if self.auth_refresh_task is _get_current_task():
                self.auth_refresh_task = None

    def refresh_token_and_update_creds(self) -> None:
        """Synchronous wrapper for async_refresh_token_and_update_creds."""
        try:
            asyncio.get_running_loop()
            self._creds_refresh_task = self._spawn_task(self.async_refresh_token_and_update_creds())
        except RuntimeError:
            asyncio.run(self.async_refresh_token_and_update_creds())
