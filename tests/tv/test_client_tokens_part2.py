"""Unit tests for VidaaClient token lifecycle, proactive refresh, and clock drift."""

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.protocol.auth import is_token_expired
from custom_components.vidaa.protocol.auth_lifecycle import TokenLifecycleManager
from tests.tv.test_client_tokens import (
    _standby_client,  # noqa: F401
)


@pytest.mark.anyio
async def test_refresh_tokens_restores_connection_on_failure():
    """A failed refresh (TV in standby) must reconnect with the current access token."""
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="his$1",
        access_token="still_valid",
        refresh_token="valid_refresh",
    )
    client.mqtt_client = MagicMock()
    client.connected = True

    with (
        patch("custom_components.vidaa.client.async_perform_token_refresh", return_value=None),
        patch.object(client, "async_sync_clock"),
        patch.object(client, "async_connect_and_run") as mock_connect,
    ):
        assert await client.async_refresh_tokens() is False
        mock_connect.assert_awaited_once()


def test_is_token_expired_with_clock_offset():
    """Test is_token_expired correctly respects positive and negative clock offsets."""
    host_now = int(time.time())
    tv_offset = -518400
    tv_now = host_now + tv_offset
    token_time = tv_now - 3600  # 1 hour old in TV epoch

    # Without offset: host is 6 days ahead, so 2-day token appears expired
    assert is_token_expired(token_time, 2, clock_offset=0) is True

    # With TV clock offset: token is only 1 hour old in TV epoch
    assert is_token_expired(token_time, 2, clock_offset=tv_offset) is False


def test_sync_clock_and_clock_drift_callback():
    """Test VidaaClient.sync_clock updates offset and dispatches callback."""
    client = VidaaClient(ip="192.168.1.100")
    host_now = int(time.time())
    mock_tv_ts = host_now - 500000

    drift_records = []
    client.register_clock_drift_callback(lambda offset: drift_records.append(offset))

    with patch.object(client.upnp, "async_get_tv_timestamp", AsyncMock(return_value=mock_tv_ts)):
        offset = client.sync_clock()

    assert offset == mock_tv_ts - host_now
    assert client.clock_offset == offset
    assert client.tv_timestamp == mock_tv_ts
    assert len(drift_records) == 1
    assert drift_records[0] == offset


def test_check_and_refresh_token_respects_clock_offset():
    """Test check_and_refresh_token does not falsely refresh when clock offset is applied."""
    host_now = int(time.time())
    tv_offset = -500000
    tv_now = host_now + tv_offset
    token_time = tv_now - 3600

    client = VidaaClient(
        ip="192.168.1.100",
        client_id="test_client",
        access_token="valid_token",
        access_token_time=token_time,
        access_token_duration=2,
        refresh_token="valid_refresh",
        refresh_token_time=token_time,
        refresh_token_duration=30,
    )
    client.clock_offset = tv_offset

    with patch.object(client, "refresh_tokens") as mock_refresh:
        res = client.check_and_refresh_token(force=False)
        assert res is False
        mock_refresh.assert_not_called()


@pytest.mark.anyio
async def test_token_refresh_failure_honors_clock_offset():
    """Verify background token refresh failure evaluates refresh token expiry with clock_offset."""
    client = MagicMock()
    client.ip = "192.168.1.100"
    client.refresh_token = "valid_refresh_token"
    # Hardware clock is 100 days in the past (clock_offset = -8,640,000)
    client.clock_offset = -8640000
    tv_now = int(time.time()) + client.clock_offset
    client.refresh_token_time = tv_now - (5 * 86400)
    client.refresh_token_duration = 60
    client.async_check_and_refresh_token = AsyncMock(return_value=False)
    client._dispatch_auth_failed = MagicMock()

    mgr = TokenLifecycleManager(client)
    mgr.last_refresh_connect_rc = 5
    mgr.broker_rejection_failures = 1  # Less than max 3

    await mgr.async_refresh_token_and_update_creds()

    # Even though refresh failed once, the refresh token has 55 days left in TV epoch,
    # so auth_failed MUST NOT be dispatched if clock_offset is applied properly!
    client._dispatch_auth_failed.assert_not_called()


@pytest.mark.anyio
async def test_async_sync_clock_fallback_uses_thread():
    """Test async_sync_clock falls back to synchronous fn in a thread without blocking (Issue #59)."""
    client = VidaaClient(ip="192.168.1.100")
    host_now = int(time.time())
    mock_tv_ts = host_now - 100

    def mock_sync_get_tv_timestamp(ip, timeout=2.0):
        import threading

        assert threading.current_thread() is not threading.main_thread()
        return mock_tv_ts

    with (
        patch.object(client.upnp, "async_get_tv_timestamp", AsyncMock(return_value=None)),
        patch("custom_components.vidaa.tv.tokens._get_tv_timestamp_fn", return_value=mock_sync_get_tv_timestamp),
    ):
        offset = await client.async_sync_clock()

    assert offset == mock_tv_ts - host_now
    assert client.tv_timestamp == mock_tv_ts


@pytest.mark.anyio
async def test_async_sync_clock_cooldown_and_dedup():
    """Back-to-back async_sync_clock calls are throttled unless force=True, and concurrent calls coalesce."""
    client = VidaaClient(ip="192.168.1.100")
    mock_tv_ts = int(time.time()) - 42
    upnp_mock = AsyncMock(return_value=mock_tv_ts)

    with patch.object(client.upnp, "async_get_tv_timestamp", upnp_mock):
        # Concurrent calls coalesce into a single UPnP probe
        r1, r2 = await asyncio.gather(client.async_sync_clock(), client.async_sync_clock())
        assert r1 == r2 == client.clock_offset
        assert upnp_mock.call_count == 1

        # Subsequent call within cooldown returns cached offset without re-probing
        r3 = await client.async_sync_clock()
        assert r3 == client.clock_offset
        assert upnp_mock.call_count == 1

        # force=True bypasses cooldown
        r4 = await client.async_sync_clock(force=True)
        assert r4 == client.clock_offset
        assert upnp_mock.call_count == 2


@pytest.mark.anyio
async def test_async_sync_clock_skips_redundant_sync_urllib_fallback():
    """When UPnP fails in normal runtime, async_sync_clock does not spawn redundant sync get_tv_timestamp."""
    client = VidaaClient(ip="192.168.1.100")

    with (
        patch.object(client.upnp, "async_get_tv_timestamp", AsyncMock(return_value=None)),
        patch("custom_components.vidaa.tv.fingerprint.get_tv_timestamp") as mock_urllib_fn,
    ):
        offset = await client.async_sync_clock()

    assert offset is None
    mock_urllib_fn.assert_not_called()
    # Second immediate call within cooldown also returns None without probing UPnP again
    with patch.object(client.upnp, "async_get_tv_timestamp", AsyncMock(return_value=1700000000)) as upnp_mock:
        assert await client.async_sync_clock() is None
        upnp_mock.assert_not_called()


@pytest.mark.anyio
async def test_refresh_tokens_restores_session_blocks_ensure_connected_and_validates_payload():
    """async_refresh_tokens restores session on error, ignores empty tokens, and blocks concurrent reconnect."""
    client = VidaaClient(
        ip="192.168.1.100",
        client_id="cid",
        username="u",
        access_token="orig_access",
        refresh_token="orig_refresh",
        use_ssl=False,
    )
    client.mqtt_client = MagicMock()
    client._async_stop_session = AsyncMock()
    client.async_connect_and_run = AsyncMock()

    # 1. If perform_fn raises, session is still restored in finally and _refresh_session_paused resets
    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch(
            "custom_components.vidaa.client.async_perform_token_refresh",
            AsyncMock(side_effect=RuntimeError("boom")),
        ),
        pytest.raises(RuntimeError, match="boom"),
    ):
        await client.async_refresh_tokens()
    assert client._refresh_session_paused is False
    client.async_connect_and_run.assert_awaited_once()

    # 2. Empty accesstoken or None numeric fields do not overwrite valid credentials or crash
    client.async_connect_and_run.reset_mock()
    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch(
            "custom_components.vidaa.client.async_perform_token_refresh",
            AsyncMock(return_value={"accesstoken": ""}),
        ),
    ):
        assert await client.async_refresh_tokens() is False
    assert client.access_token == "orig_access"
    assert client.refresh_token == "orig_refresh"
    client.async_connect_and_run.assert_awaited_once()

    # 3. None numeric/refresh fields fall back cleanly via `or`
    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch(
            "custom_components.vidaa.client.async_perform_token_refresh",
            AsyncMock(
                return_value={
                    "accesstoken": "new_access",
                    "accesstoken_time": None,
                    "accesstoken_duration_day": None,
                    "refreshtoken": None,
                    "refreshtoken_time": None,
                    "refreshtoken_duration_day": None,
                }
            ),
        ),
    ):
        assert await client.async_refresh_tokens() is True
    assert client.access_token == "new_access"
    assert client.refresh_token == "orig_refresh"
    assert client.access_token_duration == 2
    assert client.refresh_token_duration == 30

    # 4. async_ensure_connected skips while refresh is in progress
    client.connected = False
    client.mqtt_client = None
    client._mqtt_task = None
    client._refresh_session_paused = True
    assert await client.async_ensure_connected(min_interval=0.0) is False
    client._refresh_session_paused = False
    client._token_manager.refreshing_token = True
    assert await client.async_ensure_connected(min_interval=0.0) is False
    client._token_manager.refreshing_token = False
