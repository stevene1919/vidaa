"""Tests for protocol and tv subpackages."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient


@pytest.mark.anyio
async def test_has_active_signal_does_not_prevent_turn_on_in_standby() -> None:
    """Having active HDMI signal must not prevent waking a TV in standby (fake_sleep_0)."""
    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.is_on = False
    client.has_active_signal = True  # External HDMI device active while TV screen is off
    client.async_send_key = AsyncMock(return_value=True)

    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", new_callable=AsyncMock):
        res = await async_turn_on_tv(client)

    assert res is True
    assert client.is_on is True
    client.async_send_key.assert_awaited_once_with("KEY_POWER")


@pytest.mark.anyio
async def test_async_turn_on_tv_defaults_to_client_mac_and_secondary_mac_when_targets_omitted() -> None:
    """Verify async_turn_on_tv broadcasts to client.mac and client.secondary_mac when mac_targets is None."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(
        ip="192.168.1.100",
        mac="e8:51:77:aa:bb:cc",
        secondary_mac="e4:3b:c9:aa:bb:cc",
        client_id="cid",
    )
    client.connected = False
    client.is_on = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_ensure_connected = AsyncMock(return_value=False)

    await async_turn_on_tv(client, mac_targets=None, timeout=0.05, settle_delay=0)

    client.send_wake_on_lan.assert_called_once_with(
        ["e8:51:77:aa:bb:cc", "e4:3b:c9:aa:bb:cc"],
        ip="192.168.1.100",
    )


@pytest.mark.anyio
async def test_async_turn_on_tv_returns_false_and_preserves_off_state_on_timeout() -> None:
    """When TV does not connect after Wake-on-LAN within timeout, return False and keep is_on=False."""
    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(
        ip="192.168.1.100",
        mac="e8:51:77:aa:bb:cc",
        client_id="cid",
    )
    client.connected = False
    client.is_on = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_ensure_connected = AsyncMock(return_value=False)

    res = await async_turn_on_tv(client, mac_targets=["e8:51:77:aa:bb:cc"], timeout=0.1)

    assert res is False
    assert client.is_on is False
    assert client.connected is False
    client.send_wake_on_lan.assert_called_once()


@pytest.mark.anyio
async def test_async_turn_on_tv_settle_window_skips_key_power_when_waking_broadcast_arrives() -> None:
    """When TV is connected in standby, a broadcast arriving during settle window skips KEY_POWER (Issue #76)."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.is_on = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)

    async def fake_settle_sleep(delay: float) -> None:
        # Simulate incoming livetv broadcast arriving during the 0.3s settle delay
        client.is_on = True

    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", side_effect=fake_settle_sleep):
        res = await async_turn_on_tv(client, mac_targets=["e8:51:77:aa:bb:cc"])

    assert res is True
    assert client.is_on is True
    client.send_wake_on_lan.assert_not_called()
    client.async_send_key.assert_not_called()


@pytest.mark.anyio
async def test_async_turn_on_tv_cooldown_prevents_duplicate_key_power_toggle() -> None:
    """Rapid turn_on calls suppress duplicate KEY_POWER toggle within cooldown window (Issue #76)."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.is_on = False
    client._last_power_toggle_time = time.time()  # Sent 0 seconds ago
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)

    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", new_callable=AsyncMock):
        res = await async_turn_on_tv(client, mac_targets=["e8:51:77:aa:bb:cc"])

    assert res is True
    assert client.is_on is True
    client.async_send_key.assert_not_called()


@pytest.mark.anyio
async def test_client_async_wait_until_awake_resolves_and_times_out() -> None:
    """Verify async_wait_until_awake reacts to wake event and handles timeouts cleanly."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = False
    client.is_on = False

    # 1. Times out when disconnected
    res = await client.async_wait_until_awake(timeout=0.05)
    assert res is False

    # 2. Resolves immediately when already awake
    client.connected = True
    client.is_on = True
    assert await client.async_wait_until_awake(timeout=0.1) is True

    # 3. Resolves when transitioned to awake via wake event
    client.is_on = False
    client.connected = True
    assert client._wake_event.is_set() is False

    async def _wake_later() -> None:
        await asyncio.sleep(0.02)
        client.is_on = True

    _task = asyncio.create_task(_wake_later())
    assert await client.async_wait_until_awake(timeout=0.5) is True
    await _task


@pytest.mark.anyio
async def test_client_nudge_reconnect_signals_event() -> None:
    """Verify nudge_reconnect signals the reconnect event to wake the supervisor loop."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    assert client._reconnect_event.is_set() is False
    client.nudge_reconnect()
    assert client._reconnect_event.is_set() is True


def test_upnp_client_caches_port_18400_first() -> None:
    """VidaaUpnpClient tries cached _active_port=18400 first with 38400 fallback."""
    from custom_components.vidaa.protocol.upnp import VidaaUpnpClient

    upnp = VidaaUpnpClient("192.168.1.100")
    assert upnp._candidate_ports() == [38400, 18400]

    upnp._active_port = 18400
    assert upnp._candidate_ports() == [18400, 38400]
