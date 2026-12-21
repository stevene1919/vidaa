"""Tests for Force Reconnect auth recovery and passive SSDP/Zeroconf recovery."""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.button import VidaaForceReconnectButton
from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import CONF_IP_ADDRESS, DOMAIN
from custom_components.vidaa.protocol import DiscoveredTvInfo


@pytest.mark.anyio
async def test_force_reconnect_recovers_from_auth_failed(mock_client, mock_entry) -> None:
    """Force Reconnect clears auth_failed and dismisses reauth notices when TV connects."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.config_entries.flow = MagicMock()
    hass.config_entries.flow.async_progress_by_handler = MagicMock(
        return_value=[
            {
                "flow_id": "reauth_flow_1",
                "context": {"entry_id": mock_entry.entry_id, "source": "reauth"},
            },
            {"flow_id": "other_flow", "context": {"entry_id": "other_entry", "source": "reauth"}},
        ]
    )
    hass.config_entries.flow.async_abort = MagicMock()

    btn = VidaaForceReconnectButton(mock_client, mock_entry)
    btn.hass = hass
    mock_client.auth_failed = True
    mock_client.connected = False
    mock_client.async_disconnect = AsyncMock()

    async def _connect_ok() -> None:
        mock_client.connected = True

    mock_client.async_connect_and_run = AsyncMock(side_effect=_connect_ok)

    with (
        patch("custom_components.vidaa.auth_recovery.ir.async_delete_issue") as mock_del_issue,
        patch("custom_components.vidaa.auth_recovery.persistent_notification.async_dismiss") as mock_dismiss,
    ):
        await btn.async_press()

    assert mock_client.auth_failed is False
    mock_client.async_disconnect.assert_awaited_once()
    mock_client.async_connect_and_run.assert_awaited_once()
    mock_del_issue.assert_called_once_with(hass, DOMAIN, f"auth_token_invalidated_{mock_entry.entry_id}")
    mock_dismiss.assert_called_once_with(hass, f"vidaa_reauth_{mock_entry.entry_id}")
    hass.config_entries.flow.async_abort.assert_called_once_with("reauth_flow_1")


@pytest.mark.anyio
async def test_force_reconnect_restores_auth_failed_on_unreachable_or_rejection(mock_client, mock_entry) -> None:
    """Force Reconnect restores auth_failed=True when TV is unreachable or rejects again."""
    btn = VidaaForceReconnectButton(mock_client, mock_entry)

    # 1. TV unreachable -> restores auth_failed=True, stops background loop, and raises not_connected
    mock_client.auth_failed = True
    mock_client.connected = False
    mock_client.async_disconnect = AsyncMock()
    mock_client.async_connect_and_run = AsyncMock()
    mock_client._token_manager.cancel_rejected_retry = MagicMock()
    with patch("asyncio.sleep", AsyncMock()), pytest.raises(HomeAssistantError) as exc_info:
        await btn.async_press()
    assert exc_info.value.translation_key == "not_connected"
    assert mock_client.auth_failed is True
    assert mock_client.async_disconnect.await_count == 2
    mock_client._token_manager.cancel_rejected_retry.assert_called_once()

    # 2. Broker rejects again during handshake -> cancels retry, restores auth_failed=True, and raises auth_required
    mock_client.async_disconnect.reset_mock()
    mock_client._token_manager.cancel_rejected_retry.reset_mock()

    async def _reject_again() -> None:
        mock_client._token_manager.handling_auth_rejection = False
        mock_client._token_manager.refreshing_token = False
        mock_client._token_manager.broker_rejection_failures = 1

    mock_client.async_connect_and_run = AsyncMock(side_effect=_reject_again)
    with patch("asyncio.sleep", AsyncMock()), pytest.raises(HomeAssistantError) as exc_info:
        await btn.async_press()
    assert exc_info.value.translation_key == "auth_required"
    assert mock_client.auth_failed is True
    assert mock_client.async_disconnect.await_count == 2
    mock_client._token_manager.cancel_rejected_retry.assert_called_once()


@pytest.mark.anyio
async def test_passive_discovery_nudges_reconnect_when_disconnected() -> None:
    """SSDP/Zeroconf already_configured discovery nudges reconnect when client is disconnected."""
    client = MagicMock()
    client.connected = False
    client.auth_failed = False
    client.nudge_reconnect = MagicMock()

    entry = SimpleNamespace(
        entry_id="entry_1",
        unique_id="e8:51:77:aa:bb:cc",
        data={CONF_IP_ADDRESS: "192.168.1.100"},
        runtime_data=SimpleNamespace(client=client),
    )

    flow = VidaaConfigFlow()
    flow.hass = MagicMock()
    flow._async_current_entries = MagicMock(return_value=[entry])
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock(side_effect=AbortFlow("already_configured"))

    parsed = DiscoveredTvInfo(
        host="192.168.1.100",
        title="TV",
        model="58A53FXVT",
        manufacturer="Hisense",
        mac_address="e8:51:77:aa:bb:cc",
    )
    with pytest.raises(AbortFlow, match="already_configured"):
        await flow._async_handle_discovery(parsed)

    client.nudge_reconnect.assert_called_once()


@pytest.mark.anyio
async def test_passive_discovery_probes_auth_recovery_and_respects_cooldown() -> None:
    """SSDP already_configured discovery runs silent refresh on auth_failed=True with 300s cooldown."""
    client = MagicMock()
    client.connected = False
    client.auth_failed = True
    client.refresh_token = "valid_refresh"
    client.refresh_token_time = int(time.time())
    client.refresh_token_duration = 30
    client.clock_offset = 0
    client._token_manager = SimpleNamespace(
        refresh_lock=asyncio.Lock(),
        refreshing_token=False,
        handling_auth_rejection=False,
        broker_rejection_failures=4,
        rejected_refresh_failures=4,
        last_refresh_connect_rc=134,
        _refresh_generation=0,
    )
    refreshing_during_call = False

    async def _check_refresh(*, force: bool = False) -> bool:
        nonlocal refreshing_during_call
        refreshing_during_call = client._token_manager.refreshing_token
        return True

    client.async_check_and_refresh_token = AsyncMock(side_effect=_check_refresh)
    client.async_connect_and_run = AsyncMock()

    entry = SimpleNamespace(
        entry_id="entry_1",
        unique_id="e8:51:77:aa:bb:cc",
        data={CONF_IP_ADDRESS: "192.168.1.100"},
        runtime_data=SimpleNamespace(client=client),
    )

    tasks: list[asyncio.Task[None]] = []
    flow = VidaaConfigFlow()
    flow.hass = MagicMock()
    flow.hass.config_entries = MagicMock()
    flow.hass.config_entries.flow = MagicMock()
    flow.hass.config_entries.flow.async_progress_by_handler = MagicMock(
        return_value=[{"flow_id": "reauth_1", "context": {"entry_id": "entry_1", "source": "reauth"}}]
    )
    flow.hass.config_entries.flow.async_abort = MagicMock()
    flow.hass.async_create_background_task = MagicMock(
        side_effect=lambda coro, _name: tasks.append(asyncio.create_task(coro)) or tasks[-1]
    )
    flow._async_current_entries = MagicMock(return_value=[entry])
    flow.async_set_unique_id = AsyncMock()
    flow._abort_if_unique_id_configured = MagicMock(side_effect=AbortFlow("already_configured"))

    parsed = DiscoveredTvInfo(
        host="192.168.1.100",
        title="TV",
        model="58A53FXVT",
        manufacturer="Hisense",
        mac_address="e8:51:77:aa:bb:cc",
    )
    with (
        patch("custom_components.vidaa.auth_recovery.ir.async_delete_issue") as mock_del_issue,
        patch("custom_components.vidaa.auth_recovery.persistent_notification.async_dismiss") as mock_dismiss,
        patch("custom_components.vidaa.flow.discovery.time.monotonic", return_value=1000.0),
    ):
        with pytest.raises(AbortFlow, match="already_configured"):
            await flow._async_handle_discovery(parsed)
        await asyncio.gather(*tasks)

    assert len(tasks) == 1
    assert refreshing_during_call is True
    assert client._token_manager.refreshing_token is False
    client.async_check_and_refresh_token.assert_awaited_once_with(force=True)
    assert client.auth_failed is False
    assert client._token_manager.broker_rejection_failures == 0
    assert client._token_manager.rejected_refresh_failures == 0
    assert client._token_manager.last_refresh_connect_rc is None
    mock_del_issue.assert_called_once_with(flow.hass, DOMAIN, "auth_token_invalidated_entry_1")
    mock_dismiss.assert_called_once_with(flow.hass, "vidaa_reauth_entry_1")
    flow.hass.config_entries.flow.async_abort.assert_called_once_with("reauth_1")
    client.async_connect_and_run.assert_awaited_once()

    # Subsequent discovery within 300s cooldown is suppressed even if auth_failed becomes True again
    client.auth_failed = True
    client.async_check_and_refresh_token.reset_mock()
    with (
        patch("custom_components.vidaa.flow.discovery.time.monotonic", return_value=1100.0),
        pytest.raises(AbortFlow, match="already_configured"),
    ):
        await flow._async_handle_discovery(parsed)
    assert len(tasks) == 1
    client.async_check_and_refresh_token.assert_not_awaited()

    # Expired refresh token is skipped even after cooldown
    client.refresh_token_time = 1
    client.refresh_token_duration = 1
    with (
        patch("custom_components.vidaa.flow.discovery.time.monotonic", return_value=2000.0),
        pytest.raises(AbortFlow, match="already_configured"),
    ):
        await flow._async_handle_discovery(parsed)
    assert len(tasks) == 1
    client.async_check_and_refresh_token.assert_not_awaited()
