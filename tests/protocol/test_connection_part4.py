"""Coverage tests for protocol/connection.py, mqtt_session.py, auth_lifecycle.py, and dispatcher.py."""

from __future__ import annotations

import asyncio
from unittest.mock import patch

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
