"""Focused unit and journey tests for token expiry, backoff, and clock-offset math."""

from __future__ import annotations

import time
from datetime import UTC, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.diagnostics import async_get_config_entry_diagnostics
from custom_components.vidaa.protocol.auth_lifecycle import TokenLifecycleManager
from custom_components.vidaa.protocol.tls import is_token_expired
from custom_components.vidaa.sensor.diagnostic import VidaaSessionStatusSensor


def test_is_token_expired_exact_boundary_and_margin_with_clock_offset() -> None:
    """Verify <= boundary semantics and 12h margin combined with positive/negative clock_offset."""
    fixed_now = 1_700_000_000
    duration_days = 2  # 172_800s
    margin_12h = 43_200

    with patch("custom_components.vidaa.protocol.tls.time.time", return_value=fixed_now):
        # Exact expiry (0s left, margin=0) -> True (<=)
        issued_exact = fixed_now - (duration_days * 86_400)
        assert is_token_expired(issued_exact, duration_days, margin_seconds=0) is True
        # 1s left (margin=0) -> False
        assert is_token_expired(issued_exact + 1, duration_days, margin_seconds=0) is False

        # Exact 12h margin boundary -> True; 1s outside 12h margin -> False
        issued_margin = fixed_now + margin_12h - (duration_days * 86_400)
        assert is_token_expired(issued_margin, duration_days, margin_seconds=margin_12h) is True
        assert is_token_expired(issued_margin + 1, duration_days, margin_seconds=margin_12h) is False

        # Positive clock_offset shifts TV 'now' forward -> triggers 12h margin earlier
        assert is_token_expired(issued_margin + 60, duration_days, margin_seconds=margin_12h, clock_offset=60) is True
        assert is_token_expired(issued_margin + 60, duration_days, margin_seconds=margin_12h, clock_offset=59) is False

        # Negative clock_offset shifts TV 'now' backward -> token still valid
        assert is_token_expired(issued_margin - 60, duration_days, margin_seconds=margin_12h, clock_offset=-61) is False


@pytest.mark.anyio
async def test_awake_refresh_guards_and_exponential_backoff() -> None:
    """Verify awake refresh guards, exponential backoff (capped at 6h), and reset on success."""
    fixed_now = float(int(time.time()))
    client = VidaaClient(
        ip="192.168.1.100",
        access_token="tok",
        access_token_time=int(fixed_now - 40 * 3600),  # 8h left (<12h margin)
        access_token_duration=2,
        refresh_token="ref",
        refresh_token_time=int(fixed_now - 40 * 3600),
        refresh_token_duration=30,
    )
    client.is_on = True
    mgr = client._token_manager

    # Disconnected -> skipped
    client.connected = False
    with patch.object(client, "async_refresh_tokens", AsyncMock()) as mock_refresh:
        await mgr.async_maybe_refresh_while_awake()
        mock_refresh.assert_not_awaited()

    # Outside 12h margin -> skipped
    client.connected = True
    client.access_token_time = int(fixed_now - 10 * 3600)
    with patch.object(client, "async_refresh_tokens", AsyncMock()) as mock_refresh:
        await mgr.async_maybe_refresh_while_awake()
        mock_refresh.assert_not_awaited()

    # Near expiry: failure 1 (False) and failure 2 (exception) increment backoff; suppressed inside window
    client.access_token_time = int(fixed_now - 40 * 3600)
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now),
        patch.object(client, "async_refresh_tokens", AsyncMock(return_value=False)) as mock_refresh,
    ):
        await mgr.async_maybe_refresh_while_awake()
        assert mock_refresh.await_count == 1
        assert mgr.awake_refresh_failures == 1

        # Within 1200s backoff (600 * 2**1) -> suppressed
        with patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now + 1199):
            await mgr.async_maybe_refresh_while_awake()
            assert mock_refresh.await_count == 1

    # Exception after backoff elapses -> failures == 2
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now + 1200),
        patch.object(client, "async_refresh_tokens", AsyncMock(side_effect=RuntimeError("boom"))),
    ):
        await mgr.async_maybe_refresh_while_awake()
        assert mgr.awake_refresh_failures == 2
        assert mgr.refreshing_token is False

    # Backoff caps at 6h (21600s) even at high failure count, and success resets to 0
    mgr.awake_refresh_failures = 10
    mgr.last_awake_refresh_attempt = fixed_now
    mgr.last_refresh_attempt = fixed_now
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now + 21_600),
        patch.object(client, "async_refresh_tokens", AsyncMock(return_value=True)) as mock_refresh,
    ):
        await mgr.async_maybe_refresh_while_awake()
        mock_refresh.assert_awaited_once()
        assert mgr.awake_refresh_failures == 0


@pytest.mark.anyio
async def test_proactive_refresh_defers_when_tv_enters_standby_during_settle_and_resets_flag() -> None:
    """If TV enters standby during settle sleep (refresh_in_standby=False), proactive refresh defers."""
    fixed_now = float(int(time.time()))
    client = VidaaClient(
        ip="192.168.1.100",
        access_token="tok",
        access_token_time=int(fixed_now - 40 * 3600),
        access_token_duration=2,
        refresh_token="ref",
        refresh_token_time=int(fixed_now - 40 * 3600),
        refresh_token_duration=30,
        refresh_in_standby=False,
    )
    client.state = "on"
    mgr = client._token_manager
    mgr.PROACTIVE_REFRESH_SETTLE_SECONDS = 0.01

    async def _sleep_and_standby(_delay: float) -> None:
        client.state = "off"

    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now),
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.sleep", side_effect=_sleep_and_standby),
        patch.object(client, "async_refresh_tokens", AsyncMock()) as mock_refresh,
    ):
        await mgr.async_proactive_token_refresh()
        mock_refresh.assert_not_awaited()
        assert mgr.refreshing_token is False

    # When awake and async_refresh_tokens raises, refreshing_token is still cleared in finally
    client.state = "on"
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now + 120),
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.sleep", AsyncMock()),
        patch.object(client, "async_refresh_tokens", AsyncMock(side_effect=RuntimeError("net"))),
    ):
        await mgr.async_proactive_token_refresh()
        assert mgr.refreshing_token is False


@pytest.mark.anyio
async def test_broker_rejection_escalation_backoff_and_cooldown_scheduling() -> None:
    """Verify 3x broker rejection triggers auth_failed, non-auth rc resets counter, and cooldown schedules retry."""
    fixed_now = float(int(time.time()))
    client = VidaaClient(
        ip="192.168.1.100",
        access_token="tok",
        refresh_token="ref",
        refresh_token_time=int(fixed_now - 86_400),
        refresh_token_duration=30,
    )
    client._schedule_rejected_retry = MagicMock()
    client._dispatch_auth_failed = MagicMock()
    client.async_check_and_refresh_token = AsyncMock(return_value=False)

    mgr = TokenLifecycleManager(client)

    # Attempt 1, 2 & 3 with rc=5 -> uses BROKER_REJECTION_DELAYS (15s, 30s, 60s)
    mgr.last_refresh_connect_rc = 5
    await mgr.async_refresh_token_and_update_creds()
    assert mgr.broker_rejection_failures == 1
    client._schedule_rejected_retry.assert_called_with(15.0)

    await mgr.async_refresh_token_and_update_creds()
    assert mgr.broker_rejection_failures == 2
    client._schedule_rejected_retry.assert_called_with(30.0)

    await mgr.async_refresh_token_and_update_creds()
    assert mgr.broker_rejection_failures == 3
    client._schedule_rejected_retry.assert_called_with(60.0)
    client._dispatch_auth_failed.assert_not_called()

    # Non-auth failure (e.g. network rc=None) resets broker_rejection_failures and uses exponential backoff
    mgr.last_refresh_connect_rc = None
    await mgr.async_refresh_token_and_update_creds()
    assert mgr.broker_rejection_failures == 0
    assert mgr.rejected_refresh_failures == 4
    client._schedule_rejected_retry.assert_called_with(960.0)  # 60 * 2**4

    # 4 consecutive broker rejections -> dispatches auth_failed
    mgr.last_refresh_connect_rc = 135
    for _ in range(4):
        await mgr.async_refresh_token_and_update_creds()
    assert mgr.broker_rejection_failures == 4
    client._dispatch_auth_failed.assert_called_once()

    # Calling async_handle_auth_rejection within retry_after schedules retry instead of spawning refresh
    client._schedule_rejected_retry.reset_mock()
    mgr.broker_rejection_failures = 1
    mgr.last_refresh_attempt = fixed_now
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.time.time", return_value=fixed_now + 5.0),
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch.object(mgr, "async_refresh_token_and_update_creds") as mock_bg,
    ):
        await mgr.async_handle_auth_rejection(5)
        mock_bg.assert_not_called()
        client._schedule_rejected_retry.assert_called_once_with(10.0)


@pytest.mark.anyio
async def test_sensor_and_diagnostics_token_expiry_math_with_clock_offset() -> None:
    """Verify diagnostic sensor and diagnostics payload compute token expiry accurately with clock_offset."""
    fixed_now = 1_700_000_000
    offset = -3_600  # TV clock is 1h behind host
    access_time_tv = fixed_now + offset - 7_200  # 2h old in TV epoch
    refresh_time_tv = fixed_now + offset - 86_400  # 1d old in TV epoch

    client = VidaaClient(
        ip="192.168.1.100",
        client_id="E85177AA1234_001",
        access_token="tok",
        access_token_time=access_time_tv,
        access_token_duration=2,
        refresh_token="ref",
        refresh_token_time=refresh_time_tv,
        refresh_token_duration=30,
    )
    client.clock_offset = offset

    entry = SimpleNamespace(
        entry_id="entry_1",
        title="Living Room TV",
        data={},
        options={},
        runtime_data=SimpleNamespace(client=client, mqtt_bridge=None),
    )

    sensor = VidaaSessionStatusSensor(client, entry)  # type: ignore[arg-type]
    attrs = sensor.extra_state_attributes
    assert attrs["paired_at"] == datetime.fromtimestamp(access_time_tv - offset, tz=UTC).isoformat()
    assert (
        attrs["access_token_expires_at"]
        == datetime.fromtimestamp(access_time_tv + 2 * 86_400 - offset, tz=UTC).isoformat()
    )
    assert (
        attrs["refresh_token_expires_at"]
        == datetime.fromtimestamp(refresh_time_tv + 30 * 86_400 - offset, tz=UTC).isoformat()
    )

    hass = SimpleNamespace(config_entries=SimpleNamespace(async_entries=lambda _domain: []))
    with patch("custom_components.vidaa.diagnostics.time.time", return_value=fixed_now):
        diag = await async_get_config_entry_diagnostics(hass, entry)  # type: ignore[arg-type]
    assert diag["client"]["access_token_expires_in_seconds"] == (2 * 86_400) - 7_200
