"""Unit tests for VidaaClient reconnection, rate limiting, and rejection handling."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient


@pytest.mark.anyio
async def test_token_watch_restarts_after_stop():
    """stop_token_watch's one-way latch must be cleared on restart."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="his$1", access_token="tok")
    client._start_token_watch()
    assert client._token_watch is not None
    try:
        client._stop_token_watch()
        assert client._token_watch is None
        assert client._token_watch_closed is True

        client._start_token_watch()
        assert client._token_watch is not None
        assert client._token_watch_closed is False
    finally:
        client._stop_token_watch()


def test_proactive_refresh_noop_does_not_clear_inflight_flag():
    """A no-op proactive refresh must not clobber another task's refreshing_token."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="his$1",
        access_token="fresh_token",
        access_token_time=now,
        access_token_duration=2,
    )
    client._token_manager.PROACTIVE_REFRESH_SETTLE_SECONDS = 0
    client.state = "on"
    client._refreshing_token = True
    client._proactive_token_refresh()
    assert client._refreshing_token is True


@pytest.mark.anyio
async def test_on_connect_tracks_query_timer_and_disconnect_cancels_it():
    """The query_initial_state task must be stored and cancelled by async_disconnect()."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="his$1", access_token="tok")
    client.mqtt_client = MagicMock()
    with patch.object(client, "async_query_initial_state"):
        client._on_connect(client.mqtt_client, None, None, 0)

    task = client._query_timer
    assert task is not None

    with patch.object(task, "cancel", wraps=task.cancel) as mock_cancel:
        await client.async_disconnect()
        assert mock_cancel.called
    assert client._query_timer is None


@pytest.mark.anyio
async def test_connect_and_run_is_serialized_by_reconnect_lock():
    """async_connect_and_run must hold _reconnect_lock so concurrent callers cannot race."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="his$1", access_token="tok")
    done = asyncio.Event()

    with (
        patch.object(client, "_async_build_ssl_context", return_value=None),
        patch.object(client, "_mqtt_session_loop", return_value=None),
    ):
        await client._reconnect_lock.acquire()
        try:

            async def worker():
                await client.async_connect_and_run()
                done.set()

            task = asyncio.create_task(worker())
            await asyncio.sleep(0.05)
            assert not done.is_set()
        finally:
            client._reconnect_lock.release()

        await asyncio.wait_for(done.wait(), timeout=1.0)
        await task
    await client.async_disconnect()


@pytest.mark.anyio
async def test_refresh_tokens_unbinds_callbacks_before_teardown():
    """async_refresh_tokens must tear down previous session before refreshing."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="his$1",
        access_token="at",
        access_token_time=now,
        access_token_duration=2,
        refresh_token="rt",
        refresh_token_time=now,
        refresh_token_duration=30,
    )
    old_session = MagicMock()
    client.mqtt_client = old_session
    client.connected = True

    with (
        patch(
            "custom_components.vidaa.client.async_perform_token_refresh",
            return_value={
                "accesstoken": "new_at",
                "accesstoken_time": now,
                "accesstoken_duration_day": 2,
            },
        ),
        patch.object(client, "async_sync_clock"),
        patch.object(client, "async_connect_and_run"),
    ):
        await client.async_refresh_tokens()

    old_session.close.assert_called_once()
    await client.async_disconnect()


@pytest.mark.anyio
async def test_disconnect_debounce_cancels_on_quick_reconnect():
    """Verify disconnect debounce delays dispatch and cancels if reconnected within window."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="u", access_token="at")
    client.connected = True
    loop = asyncio.get_running_loop()
    client._loop = loop

    disconnected_events = []
    client.register_disconnected_callback(lambda: disconnected_events.append(True))

    # Trigger disconnect with debounce
    client._handle_disconnected(debounce=True)
    assert client.connected is False
    assert client._disconnect_debounce_handle is not None
    # Callback has NOT fired yet
    assert len(disconnected_events) == 0

    # Quick reconnect before timer fires
    mock_adapter = MagicMock()
    client._handle_connected(mock_adapter, standard=False)
    assert client.connected is True
    assert client._disconnect_debounce_handle is None

    # Wait a bit past what would have been debounce
    await asyncio.sleep(0.05)
    # Callback was cancelled, so never fired
    assert len(disconnected_events) == 0

    await client.async_disconnect()


@pytest.mark.anyio
async def test_mqtt_session_adapter_publish_and_subscribe_success():
    """Verify MqttSessionAdapter publishes and subscribes through underlying aiomqtt session."""
    from custom_components.vidaa.protocol.mqtt_session import MqttSessionAdapter

    mock_session = AsyncMock()
    loop = asyncio.get_running_loop()
    adapter = MqttSessionAdapter(mock_session, loop)

    await adapter.async_publish("test/topic", "payload")
    mock_session.publish.assert_awaited_once_with("test/topic", "payload")

    await adapter.async_subscribe("test/topic")
    mock_session.subscribe.assert_awaited_once_with("test/topic")

    adapter.close()


@pytest.mark.anyio
async def test_mqtt_session_adapter_closed_rejects_immediately():
    """Verify calling async_publish or async_subscribe on closed adapter raises ConnectionError without hanging."""
    from custom_components.vidaa.protocol.mqtt_session import MqttSessionAdapter

    mock_session = AsyncMock()
    loop = asyncio.get_running_loop()
    adapter = MqttSessionAdapter(mock_session, loop)
    adapter.close()
    assert adapter.closed is True

    with pytest.raises(ConnectionError, match="MQTT session is closed"):
        await adapter.async_publish("test/topic", "payload")

    with pytest.raises(ConnectionError, match="MQTT session is closed"):
        await adapter.async_subscribe("test/topic")


@pytest.mark.anyio
async def test_mqtt_session_adapter_close_drains_queued_futures():
    """Verify closing an adapter drains all pending queued futures and raises ConnectionError."""
    from custom_components.vidaa.protocol.mqtt_session import MqttSessionAdapter

    hang_event = asyncio.Event()

    async def slow_publish(topic, payload):
        await hang_event.wait()

    mock_session = MagicMock()
    mock_session.publish = AsyncMock(side_effect=slow_publish)

    loop = asyncio.get_running_loop()
    adapter = MqttSessionAdapter(mock_session, loop)

    task1 = asyncio.create_task(adapter.async_publish("topic1", "1"))
    await asyncio.sleep(0.01)

    task2 = asyncio.create_task(adapter.async_publish("topic2", "2"))
    await asyncio.sleep(0.01)

    adapter.close()

    with pytest.raises(ConnectionError):
        await task1

    with pytest.raises(ConnectionError):
        await task2


@pytest.mark.anyio
async def test_async_publish_and_subscribe_resilience_on_disconnect():
    """Verify ConnectionManagerMixin.async_publish and async_subscribe return False on closed or timed-out session."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="u", access_token="at")
    client.connected = True
    loop = asyncio.get_running_loop()
    client._loop = loop

    # 1. No adapter
    client.mqtt_client = None
    assert await client.async_publish("topic", "p") is False
    assert await client.async_subscribe("topic") is False

    # 2. Closed adapter
    mock_adapter = MagicMock()
    mock_adapter.closed = True
    client.mqtt_client = mock_adapter
    assert await client.async_publish("topic", "p") is False
    assert await client.async_subscribe("topic") is False

    # 3. Adapter that raises ConnectionError or times out
    mock_adapter.closed = False
    mock_adapter.async_publish = AsyncMock(side_effect=ConnectionError("MQTT session is closed"))
    mock_adapter.async_subscribe = AsyncMock(side_effect=TimeoutError())
    assert await client.async_publish("topic", "p") is False
    assert await client.async_subscribe("topic", timeout=0.05) is False

    await client.async_disconnect()


@pytest.mark.anyio
async def test_handle_disconnected_fails_pending_queries():
    """Verify _handle_disconnected immediately fails any pending async_query futures with ConnectionError."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="u", access_token="at")
    client.connected = True
    loop = asyncio.get_running_loop()
    client._loop = loop

    fut = loop.create_future()
    client._pending_queries["test/resp"] = [fut]

    client._handle_disconnected(debounce=False)
    assert fut.done()
    with pytest.raises(ConnectionError, match="Disconnected from TV MQTT broker"):
        fut.result()
    assert "test/resp" not in client._pending_queries

    await client.async_disconnect()
