"""Unit tests for VidaaClient reconnection, rate limiting, and rejection handling."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient


@pytest.mark.anyio
async def test_ensure_connected_rate_limiting_and_cleanup():
    """Test async_ensure_connected rate limits reconnection attempts."""
    client = VidaaClient(ip="192.168.1.100", client_id="test_client", username="u", access_token="t")
    client.connected = False

    with (
        patch.object(client, "async_connect_and_run") as mock_connect,
        patch.object(client, "async_check_and_refresh_token"),
    ):
        res1 = await client.async_ensure_connected(min_interval=5.0)
        assert res1 is True
        mock_connect.assert_awaited_once()

        # Immediate second call is rate-limited
        res2 = await client.async_ensure_connected(min_interval=5.0)
        assert res2 is False
        assert mock_connect.await_count == 1


def test_on_connect_rc5_no_refresh_token():
    """Test rc=5 connection rejection without refresh token stops loop and dispatches auth_failed without spawning thread."""
    client = VidaaClient(ip="192.168.1.100")
    mock_mqtt = MagicMock()
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)

    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=None)),
        patch.object(client._token_manager, "async_refresh_token_and_update_creds") as mock_refresh,
    ):
        client._on_connect(mock_mqtt, None, None, rc=5)
        mock_mqtt.loop_stop.assert_called_once()
        mock_refresh.assert_not_called()
        mock_auth_failed.assert_called_once()


def test_on_connect_rc5_pairing_future():
    """Test rc=5 connection rejection during active pairing sets exception on auth_future and stops loop."""
    client = VidaaClient(ip="192.168.1.100")
    mock_mqtt = MagicMock()

    loop = asyncio.new_event_loop()
    client._loop = loop
    client._auth_future = loop.create_future()

    client._on_connect(mock_mqtt, None, None, rc=5)
    mock_mqtt.loop_stop.assert_called_once()
    assert client._auth_future.done()
    assert "rejected with code 5" in str(client._auth_future.exception())
    loop.close()


@pytest.mark.anyio
async def test_rejected_connection_schedules_delayed_reconnect():
    """On rc 5 inside the backoff window a reconnect is scheduled instead of stranding the client."""
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="his$1",
        access_token="expired",
        refresh_token="valid_refresh",
        refresh_token_time=int(time.time()),
        refresh_token_duration=30,
    )
    client._last_refresh_attempt = time.time()  # a refresh was attempted seconds ago
    client._rejected_refresh_failures = 1

    with patch.object(client, "_schedule_rejected_retry") as mock_schedule, patch.object(client, "async_sync_clock"):
        await client._token_manager.async_handle_auth_rejection(5)
        mock_schedule.assert_called_once()
        assert mock_schedule.call_args[0][0] >= 5.0

    # After the backoff has passed a refresh task is started instead
    client._last_refresh_attempt = time.time() - 10_000
    with (
        patch.object(client._token_manager, "async_refresh_token_and_update_creds") as mock_refresh_task,
        patch.object(client, "_schedule_rejected_retry") as mock_schedule,
        patch.object(client, "async_sync_clock"),
    ):
        await client._token_manager.async_handle_auth_rejection(5)
        mock_refresh_task.assert_called_once()
        mock_schedule.assert_not_called()
    client._refreshing_token = False
    await client.async_disconnect()


def test_broker_rejection_threshold_triggers_auth_failed():
    """Consecutive broker rejections (rc: 4/5) beyond threshold trigger auth_failed callback."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._last_refresh_connect_rc = 4
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)

    for _ in range(client.MAX_BROKER_REJECTION_ATTEMPTS - 1):
        client._refreshing_token = False
        with patch.object(client, "check_and_refresh_token", return_value=False):
            client._refresh_token_and_update_creds()
        mock_auth_failed.assert_not_called()

    # The next rejection hits the limit and must fire auth_failed
    client._refreshing_token = False
    with patch.object(client, "check_and_refresh_token", return_value=False):
        client._refresh_token_and_update_creds()
    mock_auth_failed.assert_called_once()


def test_broker_rejection_mqtt5_reason_code_134_triggers_auth_failed():
    """MQTT v5 reason code 134 (Bad authentication data) is treated identically to rc: 4."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._last_refresh_connect_rc = 134
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)

    for _ in range(client.MAX_BROKER_REJECTION_ATTEMPTS):
        client._refreshing_token = False
        with patch.object(client, "check_and_refresh_token", return_value=False):
            client._refresh_token_and_update_creds()

    mock_auth_failed.assert_called_once()


def test_broker_rejection_uses_fast_cadence():
    """Broker rejections (rc: 4, 5, 134, 135) use fast retry cadence (15s, 30s, 60s) before auth_failed."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._last_refresh_connect_rc = 134
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)

    scheduled_delays: list[float] = []

    def fake_schedule(delay: float) -> None:
        scheduled_delays.append(delay)

    # Attempt 1: broker rejection -> delay is 15.0s
    client._refreshing_token = False
    with (
        patch.object(client, "check_and_refresh_token", return_value=False),
        patch.object(client, "_schedule_rejected_retry", side_effect=fake_schedule),
    ):
        client._refresh_token_and_update_creds()
    assert client._broker_rejection_failures == 1
    assert scheduled_delays == [15.0]
    mock_auth_failed.assert_not_called()

    # Attempt 2: broker rejection -> delay is 30.0s
    client._refreshing_token = False
    with (
        patch.object(client, "check_and_refresh_token", return_value=False),
        patch.object(client, "_schedule_rejected_retry", side_effect=fake_schedule),
    ):
        client._refresh_token_and_update_creds()
    assert client._broker_rejection_failures == 2
    assert scheduled_delays == [15.0, 30.0]
    mock_auth_failed.assert_not_called()

    # Attempt 3: broker rejection -> delay is 60.0s
    client._refreshing_token = False
    with (
        patch.object(client, "check_and_refresh_token", return_value=False),
        patch.object(client, "_schedule_rejected_retry", side_effect=fake_schedule),
    ):
        client._refresh_token_and_update_creds()
    assert client._broker_rejection_failures == 3
    assert scheduled_delays == [15.0, 30.0, 60.0]
    mock_auth_failed.assert_not_called()

    # Attempt 4: broker rejection -> triggers auth_failed immediately without scheduling further retry
    client._refreshing_token = False
    with (
        patch.object(client, "check_and_refresh_token", return_value=False),
        patch.object(client, "_schedule_rejected_retry", side_effect=fake_schedule),
    ):
        client._refresh_token_and_update_creds()
    assert client._broker_rejection_failures == 4
    assert scheduled_delays == [15.0, 30.0, 60.0]  # No fourth schedule
    mock_auth_failed.assert_called_once()


def test_generic_failure_uses_exponential_backoff():
    """Non-broker connection failures (e.g. timeout rc: 0) use exponential backoff."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._last_refresh_connect_rc = 0
    scheduled_delays: list[float] = []

    def fake_schedule(delay: float) -> None:
        scheduled_delays.append(delay)

    client._refreshing_token = False
    with (
        patch.object(client, "check_and_refresh_token", return_value=False),
        patch.object(client, "_schedule_rejected_retry", side_effect=fake_schedule),
    ):
        client._refresh_token_and_update_creds()
    assert client._broker_rejection_failures == 0
    assert client._rejected_refresh_failures == 1
    assert scheduled_delays == [120.0]


def test_broker_rejection_threshold_not_reached_suppresses_auth_failed():
    """Transient rejections below the threshold do not fire auth_failed."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._last_refresh_connect_rc = 4
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)

    for _ in range(client.MAX_BROKER_REJECTION_ATTEMPTS - 1):
        client._refreshing_token = False
        with patch.object(client, "check_and_refresh_token", return_value=False):
            client._refresh_token_and_update_creds()

    mock_auth_failed.assert_not_called()


def test_standby_refresh_timeout_preserves_backoff_without_auth_failed():
    """Standby gettoken timeout (connect rc: 0) must NOT increment broker rejection count."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._last_refresh_connect_rc = 0
    mock_auth_failed = MagicMock()
    client.register_auth_failed_callback(mock_auth_failed)

    for _ in range(5):
        client._refreshing_token = False
        with patch.object(client, "check_and_refresh_token", return_value=False):
            client._refresh_token_and_update_creds()
        mock_auth_failed.assert_not_called()
        assert client._broker_rejection_failures == 0
        assert client._rejected_refresh_failures > 0


def test_broker_rejection_counter_resets_on_successful_refresh():
    """A successful token refresh must reset _rejected_refresh_failures back to 0."""
    now = int(time.time())
    client = VidaaClient(
        ip="192.168.1.100",
        refresh_token="valid_refresh",
        refresh_token_time=now - 3600,
        refresh_token_duration=30,
    )
    client._rejected_refresh_failures = client.MAX_BROKER_REJECTION_ATTEMPTS - 1
    client._broker_rejection_failures = client.MAX_BROKER_REJECTION_ATTEMPTS - 1

    with patch.object(client, "check_and_refresh_token", return_value=True):
        client._refresh_token_and_update_creds()

    assert client._rejected_refresh_failures == 0
    assert client._broker_rejection_failures == 0
