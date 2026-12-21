"""Coverage tests for protocol/connection.py, mqtt_session.py, auth_lifecycle.py, and dispatcher.py."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, patch

import pytest

from tests.protocol.test_connection import (
    _make_client,
)


@pytest.mark.anyio
async def test_stop_session_suppresses_debounce_and_disconnect_cancels_clock_sync() -> None:
    """Intentional _async_stop_session leaves no debounce handle; async_disconnect cancels _clock_sync_task."""
    client = _make_client("legacy")
    disconnected: list[str] = []
    client.register_disconnected_callback(lambda: disconnected.append("disc"))

    async def _fake_session_loop(*_args, **_kwargs):
        client.connected = True
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            client._handle_disconnected(debounce=False, notify=False)
            raise

    client._mqtt_task = asyncio.create_task(_fake_session_loop())
    await asyncio.sleep(0)
    assert client.connected is True

    await client._async_stop_session()
    assert client._disconnect_debounce_handle is None
    assert disconnected == []

    # _clock_sync_task is cancelled before upnp.close()
    order: list[str] = []

    async def _slow_clock():
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            order.append("clock_cancelled")
            raise

    async def _close_upnp():
        order.append("upnp_closed")

    client._clock_sync_task = asyncio.create_task(_slow_clock())
    await asyncio.sleep(0)
    with patch.object(client.upnp, "close", side_effect=_close_upnp):
        await client.async_disconnect()
    assert order == ["clock_cancelled", "upnp_closed"]
    assert client._clock_sync_task is None


@pytest.mark.anyio
async def test_auth_rejection_resets_refreshing_token_on_none_spawn_and_prestart_cancel() -> None:
    """refreshing_token must not stay stuck True if _spawn_task returns None or task is cancelled pre-start."""
    client = _make_client("modern")
    client.refresh_token = "valid_refresh"
    client.refresh_token_time = int(time.time())
    client.refresh_token_duration = 30
    mgr = client._token_manager

    # 1. _spawn_task returns None
    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch.object(mgr, "_spawn_task", return_value=None),
    ):
        await mgr.async_handle_auth_rejection(5)
    assert mgr.refreshing_token is False

    # 2. Task is cancelled before its coroutine body executes
    mgr.last_refresh_attempt = 0.0
    with patch.object(client, "async_sync_clock", AsyncMock(return_value=0)):
        await mgr.async_handle_auth_rejection(5)
        task = mgr.auth_refresh_task
        assert task is not None
        mgr.cancel_rejected_retry()
        await asyncio.gather(task, return_exceptions=True)

    assert mgr.refreshing_token is False
    assert mgr.auth_refresh_task is None
    await client.async_disconnect()


@pytest.mark.anyio
async def test_async_disconnect_awaits_cancelled_background_tasks_before_upnp_close() -> None:
    """async_disconnect must await cancelled background/tracked tasks before closing UPnP."""
    client = _make_client("legacy")
    events: list[str] = []

    async def _bg_worker() -> None:
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            events.append("bg_cancelled")
            raise

    async def _close_upnp() -> None:
        events.append("upnp_closed")

    client._spawn(_bg_worker())
    await asyncio.sleep(0)
    with patch.object(client.upnp, "close", side_effect=_close_upnp):
        await client.async_disconnect()

    assert events == ["bg_cancelled", "upnp_closed"]


@pytest.mark.anyio
async def test_async_ensure_connected_serializes_token_refresh_with_lock() -> None:
    """Concurrent async_ensure_connected must not start overlapping token refreshes."""
    client = _make_client("modern")
    entered = asyncio.Event()
    release = asyncio.Event()
    refresh_calls = 0

    async def _slow_refresh(*_args, **_kwargs) -> bool:
        nonlocal refresh_calls
        refresh_calls += 1
        entered.set()
        await release.wait()
        return False

    with (
        patch.object(client, "async_check_and_refresh_token", side_effect=_slow_refresh),
        patch.object(client, "async_connect_and_run", AsyncMock()),
    ):
        first = asyncio.create_task(client.async_ensure_connected(min_interval=0.0))
        await entered.wait()
        second_result = await client.async_ensure_connected(min_interval=0.0)
        assert second_result is False
        release.set()
        first_result = await first
        assert first_result is True

    assert refresh_calls == 1
    assert client._token_manager.refreshing_token is False
    await client.async_disconnect()
