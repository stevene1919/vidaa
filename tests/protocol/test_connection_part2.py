"""Coverage tests for protocol/connection.py, mqtt_session.py, auth_lifecycle.py, and dispatcher.py."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiomqtt.exceptions import MqttError

from custom_components.vidaa.protocol.mqtt_session import (
    MqttSessionAdapter,
    decode_mqtt_payload,
)
from tests.protocol.test_connection import (
    _make_client,
)


def test_connection_sync_wrappers() -> None:
    """Cover synchronous CLI wrappers ensure_connected, connect_and_run, and disconnect."""
    client = _make_client("legacy")

    # ensure_connected: in-loop RuntimeError
    fake_loop = MagicMock()
    fake_loop.is_running.return_value = True
    client._loop = fake_loop
    with (
        patch("custom_components.vidaa.protocol.connection.asyncio.get_running_loop", return_value=fake_loop),
        pytest.raises(RuntimeError, match="event loop"),
    ):
        client.ensure_connected()

    # ensure_connected: cross-thread
    with (
        patch("custom_components.vidaa.protocol.connection.asyncio.get_running_loop", side_effect=RuntimeError),
        patch(
            "custom_components.vidaa.protocol.connection.asyncio.run_coroutine_threadsafe",
            side_effect=lambda coro, _loop: (coro.close(), MagicMock(result=MagicMock(return_value=True)))[1],
        ) as mock_rcts,
    ):
        assert client.ensure_connected() is True
    mock_rcts.assert_called_once()

    # ensure_connected: no loop -> asyncio.run
    client._loop = None
    with patch(
        "custom_components.vidaa.protocol.connection.asyncio.run",
        side_effect=lambda coro: coro.close() or False,
    ) as mock_run:
        assert client.ensure_connected() is False
    mock_run.assert_called_once()

    # connect_and_run: creates mocked loop/thread when none exists
    created_loop = MagicMock()
    created_loop.is_running.return_value = False
    created_loop.is_closed.return_value = False
    with (
        patch("custom_components.vidaa.protocol.connection.asyncio.get_running_loop", side_effect=RuntimeError),
        patch("custom_components.vidaa.protocol.connection.asyncio.new_event_loop", return_value=created_loop),
        patch("threading.Thread") as mock_thread,
        patch.object(client, "async_connect_and_run", MagicMock(return_value="CORO")),
    ):
        client.connect_and_run()
    mock_thread.return_value.start.assert_called_once()
    created_loop.run_until_complete.assert_called_once_with("CORO")

    # disconnect: no loop
    client._loop = None
    client.disconnect()
    assert client.connected is False

    # disconnect: same running loop
    same_loop = MagicMock()
    same_loop.is_closed.return_value = False
    same_loop.is_running.return_value = True
    client._loop = same_loop
    with (
        patch("custom_components.vidaa.protocol.connection.asyncio.get_running_loop", return_value=same_loop),
        patch.object(client, "async_disconnect", MagicMock(return_value="D_CORO")),
    ):
        client.disconnect()
    same_loop.create_task.assert_called_once_with("D_CORO")

    # disconnect: different running loop and non-running loop
    with (
        patch("custom_components.vidaa.protocol.connection.asyncio.get_running_loop", side_effect=RuntimeError),
        patch(
            "custom_components.vidaa.protocol.connection.asyncio.run_coroutine_threadsafe",
            return_value=MagicMock(result=MagicMock(return_value=None)),
        ) as mock_disc_rcts,
        patch.object(client, "async_disconnect", MagicMock(return_value="D_CORO")),
    ):
        client.disconnect()
    mock_disc_rcts.assert_called_once()

    same_loop.is_running.return_value = False
    with patch.object(client, "async_disconnect", MagicMock(return_value="D_CORO")):
        client.disconnect()
    same_loop.run_until_complete.assert_called_once_with("D_CORO")


@pytest.mark.anyio
async def test_mqtt_session_adapter_and_decode_branches() -> None:
    """Cover MqttSessionAdapter error paths, sync publish/subscribe, cross-thread enqueue, and decode."""
    assert decode_mqtt_payload(b"hello") == "hello"
    assert decode_mqtt_payload(None) == ""
    assert decode_mqtt_payload(123) == "123"

    session = MagicMock()
    session.publish = AsyncMock(side_effect=MqttError("pub fail"))
    session.subscribe = AsyncMock(return_value=None)
    loop = asyncio.get_running_loop()
    adapter = MqttSessionAdapter(session, loop)

    adapter.publish("t/p", "1")
    adapter.subscribe("t/s")
    await asyncio.sleep(0)

    with pytest.raises(MqttError, match="pub fail"):
        await adapter.async_publish("t/p", "2")

    # Cross-thread enqueue path and RuntimeError path
    with (
        patch("custom_components.vidaa.protocol.mqtt_session.asyncio.get_running_loop", side_effect=RuntimeError),
        patch.object(loop, "call_soon_threadsafe", side_effect=RuntimeError("loop closed")),
    ):
        fut = loop.create_future()
        adapter._enqueue(("pub", "t/x", "p", fut))
        assert isinstance(fut.exception(), RuntimeError)

    # _drain_queue when QueueEmpty occurs mid-drain
    adapter._queue.put_nowait(("pub", "t/q", "1", None))
    adapter.close()
