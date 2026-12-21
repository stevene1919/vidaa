"""Unit tests for VidaaClient reconnection, rate limiting, and rejection handling."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient


@pytest.mark.anyio
async def test_auth_rejection_clears_mqtt_task_and_prevents_stale_reconnect():
    """Verify auth rejection clears _mqtt_task and failed refresh does not attempt stale reconnect."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="u",
        access_token="expired_tok",
        refresh_token="valid_ref",
        refresh_token_time=now,
        refresh_token_duration=30,
    )
    loop = asyncio.get_running_loop()
    client._loop = loop

    from aiomqtt.exceptions import MqttConnectError

    mock_connect_err = MqttConnectError(5)

    with (
        patch("custom_components.vidaa.protocol.connection.Client") as mock_client_cls,
        patch.object(client, "async_sync_clock"),
    ):
        mock_client_cls.side_effect = mock_connect_err

        ready = loop.create_future()
        client._mqtt_task = loop.create_task(
            client._mqtt_session_loop(
                client.client_id,
                client.username,
                client.access_token,
                None,
                reconnect=True,
                standard=True,
                ready=ready,
            )
        )
        await client._mqtt_task

        assert client._mqtt_task is None
        assert client.mqtt_client is None
        assert client.connected is False

    with (
        patch(
            "custom_components.vidaa.client.async_perform_token_refresh",
            return_value=None,
        ),
        patch.object(client, "async_sync_clock"),
        patch.object(client, "async_connect_and_run") as mock_connect,
    ):
        refreshed = await client.async_refresh_tokens()
        assert refreshed is False
        mock_connect.assert_not_called()

    await client.async_disconnect()


@pytest.mark.anyio
async def test_auth_rejection_recovery_triggers_connect_on_success():
    """Verify that when token refresh succeeds following auth rejection, connection is established with new credentials."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="u",
        access_token="old_tok",
        refresh_token="valid_ref",
        refresh_token_time=now,
        refresh_token_duration=30,
    )
    client.connected = False
    loop = asyncio.get_running_loop()
    client._loop = loop

    with (
        patch(
            "custom_components.vidaa.client.async_perform_token_refresh",
            return_value={
                "accesstoken": "new_shiny_token",
                "accesstoken_time": now,
                "accesstoken_duration_day": 2,
                "refreshtoken": "new_refresh_token",
            },
        ),
        patch.object(client, "async_sync_clock"),
        patch.object(client, "async_connect_and_run") as mock_connect,
    ):
        await client._token_manager.async_refresh_token_and_update_creds()

        assert client.access_token == "new_shiny_token"
        assert client.refresh_token == "new_refresh_token"
        assert client._token_manager.rejected_refresh_failures == 0
        assert client._token_manager.broker_rejection_failures == 0
        mock_connect.assert_awaited_once()

    await client.async_disconnect()


@pytest.mark.anyio
async def test_auth_rejection_max_attempts_cancels_retry_and_dispatches_auth_failed():
    """Verify repeated broker rejections cancel any scheduled retry tasks and fire auth_failed callback."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="u",
        access_token="old_tok",
        refresh_token="valid_ref",
        refresh_token_time=now,
        refresh_token_duration=30,
    )
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)
    client._token_manager.broker_rejection_failures = client.MAX_BROKER_REJECTION_ATTEMPTS - 1
    client._token_manager.last_refresh_connect_rc = 5

    loop = asyncio.get_running_loop()
    dummy_task = loop.create_task(asyncio.sleep(100))
    client._token_manager.rejected_retry_task = dummy_task

    with patch.object(client, "async_check_and_refresh_token", return_value=False):
        await client._token_manager.async_refresh_token_and_update_creds()

    mock_auth_failed.assert_called_once()
    await asyncio.sleep(0)
    assert dummy_task.cancelled()
    assert client._token_manager.rejected_retry_task is None

    await client.async_disconnect()


@pytest.mark.anyio
async def test_auth_rejection_refresh_reconnects_without_self_cancelling():
    """Token refresh spawned by async_handle_auth_rejection must not cancel itself before reconnecting."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="u",
        access_token="old_tok",
        refresh_token="valid_ref",
        refresh_token_time=now,
        refresh_token_duration=30,
    )
    reconnected = False

    async def _yielding_connect():
        nonlocal reconnected
        await asyncio.sleep(0)
        reconnected = True

    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch.object(client, "async_check_and_refresh_token", AsyncMock(return_value=True)),
        patch.object(client, "async_connect_and_run", side_effect=_yielding_connect),
    ):
        await client._token_manager.async_handle_auth_rejection(5)
        task = client._token_manager.auth_refresh_task
        assert task is not None
        await task

    assert reconnected is True
    assert client._token_manager.refreshing_token is False
    assert client._token_manager.auth_refresh_task is None
    await client.async_disconnect()


@pytest.mark.anyio
async def test_auth_rejection_refresh_failure_schedules_retry_without_self_cancelling():
    """Failed token refresh spawned by async_handle_auth_rejection schedules retry without self-cancelling."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="u",
        access_token="old_tok",
        refresh_token="valid_ref",
        refresh_token_time=now,
        refresh_token_duration=30,
    )

    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch.object(client, "async_check_and_refresh_token", AsyncMock(return_value=False)),
    ):
        await client._token_manager.async_handle_auth_rejection(5)
        task = client._token_manager.auth_refresh_task
        assert task is not None
        await task

    assert client._token_manager.rejected_retry_task is not None
    assert not client._token_manager.rejected_retry_task.done()
    assert client._token_manager.refreshing_token is False
    assert client._token_manager.auth_refresh_task is None

    # Concurrent rejection while already refreshing must not cancel active auth_refresh_task or schedule retry
    active_refresh = asyncio.create_task(asyncio.sleep(10))
    client._token_manager.auth_refresh_task = active_refresh
    client._token_manager.refreshing_token = True
    client._token_manager.cancel_rejected_retry(include_auth_task=False)
    assert not active_refresh.cancelled()
    client._token_manager.schedule_rejected_retry(5.0)
    assert not active_refresh.cancelled()
    with patch.object(client, "async_sync_clock", AsyncMock(return_value=0)):
        await client._token_manager.async_handle_auth_rejection(5)
    assert not active_refresh.cancelled()
    active_refresh.cancel()
    with pytest.raises(asyncio.CancelledError):
        await active_refresh
    client._token_manager.refreshing_token = False
    client._token_manager.auth_refresh_task = None
    await client.async_disconnect()


@pytest.mark.anyio
async def test_concurrent_turn_on_in_connected_standby_sends_single_key_power():
    """Overlapping async_turn_on calls in connected standby only send KEY_POWER once."""
    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc")
    client.connected = True
    client.is_on = False
    client.send_wake_on_lan = MagicMock(return_value=True)

    send_started = asyncio.Event()
    release_send = asyncio.Event()
    calls: list[str] = []

    async def _slow_send_key(key: str) -> bool:
        calls.append(key)
        send_started.set()
        await release_send.wait()
        return True

    client.async_send_key = AsyncMock(side_effect=_slow_send_key)
    t1 = asyncio.create_task(client.async_turn_on(settle_delay=0.05))
    await send_started.wait()
    # Second call overlaps while first async_send_key is in-flight and client.is_on is still False
    t2 = asyncio.create_task(client.async_turn_on(settle_delay=0.05))
    await asyncio.sleep(0.02)
    release_send.set()
    r1, r2 = await asyncio.gather(t1, t2)
    assert r1 is True and r2 is True
    assert calls == ["KEY_POWER"]
