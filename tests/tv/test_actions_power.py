"""Tests for TV power actions and query initial state in tv/actions_power.py."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.tv.actions_power import (
    TvPowerActionsMixin,
    async_query_initial_state,
    async_turn_off_tv,
    async_turn_on_tv,
)


class DummyPowerClient(TvPowerActionsMixin):
    def __init__(self):
        self.connected = True
        self.is_on = False
        self.ip = "192.168.1.100"
        self.mac = "e8:51:77:aa:bb:cc"
        self.secondary_mac = "e8:51:77:aa:bb:cd"
        self.mqtt_client = MagicMock()
        self.async_publish = AsyncMock(return_value=True)
        self.async_send_key = AsyncMock(return_value=True)
        self.send_key = MagicMock()
        self.send_wake_on_lan = MagicMock()
        self.topics = MagicMock()
        self.topics.ui = "/remoteapp/tv/ui_service/test/"
        self.topics.platform = "/remoteapp/tv/platform_service/test/"
        self._last_initial_query_time = 0.0
        self._last_wake_time = 0.0
        self._last_power_toggle_time = 0.0
        self._connected_time = 0.0
        self._last_standby_time = 0.0


@pytest.mark.anyio
async def test_async_query_initial_state():
    client = DummyPowerClient()

    # Disconnected -> early return
    client.connected = False
    await async_query_initial_state(client)
    assert client.async_publish.await_count == 0

    # Connected -> publishes 6 topics
    client.connected = True
    await async_query_initial_state(client)
    assert client.async_publish.await_count == 6

    # Duplicate suppressed
    client.async_publish.reset_mock()
    await async_query_initial_state(client, min_interval=10.0)
    assert client.async_publish.await_count == 0


@pytest.mark.anyio
@pytest.mark.parametrize("profile", ["legacy", "static", "LEGACY"])
async def test_async_query_initial_state_queries_gettvstate_for_static_profiles(profile: str) -> None:
    """Legacy/static auth profiles must query actions/gettvstate to start ui_service/state pushes (#87)."""
    client = DummyPowerClient()
    client.auth_profile = profile

    await async_query_initial_state(client)

    published = [call.args for call in client.async_publish.await_args_list]
    assert len(published) == 7
    assert (f"{client.topics.ui}actions/gettvstate", "") in published


@pytest.mark.anyio
@pytest.mark.parametrize("profile", ["auto", "modern", "middle", "remotenow", None])
async def test_async_query_initial_state_skips_gettvstate_for_non_static_profiles(profile: str | None) -> None:
    """Non-static auth profiles must NOT query actions/gettvstate to avoid triggering PIN dialogs."""
    client = DummyPowerClient()
    client.auth_profile = profile

    await async_query_initial_state(client)

    published_topics = [call.args[0] for call in client.async_publish.await_args_list]
    assert len(published_topics) == 6
    assert f"{client.topics.ui}actions/gettvstate" not in published_topics


@pytest.mark.anyio
async def test_async_turn_on_tv():
    client = DummyPowerClient()

    # 1. Connected and on -> skips
    client.connected = True
    client.is_on = True
    assert await async_turn_on_tv(client, settle_delay=0) is True
    client.async_send_key.assert_not_awaited()

    # 2. Connected, standby, recent wake (< 3s)
    client.is_on = False
    client._last_wake_time = time.time()
    assert await async_turn_on_tv(client, settle_delay=0) is True
    client.async_send_key.assert_not_awaited()
    assert client.is_on is True

    # 3. Connected, standby, recent toggle cooldown
    client.is_on = False
    client._last_wake_time = 0.0
    client._last_power_toggle_time = time.time()
    assert await async_turn_on_tv(client, settle_delay=0) is True
    client.async_send_key.assert_not_awaited()

    # 4. Connected, standby, waking during settle window
    client.is_on = False
    client._last_power_toggle_time = 0.0

    async def _mock_sleep(delay):
        client._last_wake_time = time.time()

    with patch("asyncio.sleep", side_effect=_mock_sleep):
        assert await async_turn_on_tv(client, settle_delay=0.1) is True
    client.async_send_key.assert_not_awaited()

    # 5. Connected in standby -> sends KEY_POWER
    client.is_on = False
    client._last_wake_time = 0.0
    assert await async_turn_on_tv(client, settle_delay=0) is True
    client.async_send_key.assert_awaited_with("KEY_POWER")
    assert client.is_on is True

    # 6. Disconnected reconnect with confirmed standby
    client.connected = False
    client.is_on = False
    client._last_wake_time = 0.0
    client._last_power_toggle_time = 0.0
    client.async_send_key.reset_mock()
    client.nudge_reconnect = MagicMock()
    client.async_ensure_connected = AsyncMock()

    now = time.time()
    client._connected_time = now
    client._last_standby_time = now + 10

    async def _make_connected(*args, **kwargs):
        client.connected = True

    with patch("asyncio.sleep", side_effect=_make_connected):
        assert await async_turn_on_tv(client, timeout=0.5, settle_delay=0) is True
    client.async_send_key.assert_awaited_with("KEY_POWER")


@pytest.mark.anyio
async def test_async_turn_off_tv():
    client = DummyPowerClient()

    # Connected and on
    client.connected = True
    client.is_on = True
    assert await async_turn_off_tv(client) is True
    client.async_send_key.assert_awaited_once_with("KEY_POWER")
    assert client.is_on is False

    # Delivery failure
    client.is_on = True
    client.async_send_key = AsyncMock(return_value=False)
    assert await async_turn_off_tv(client) is False

    # Already off
    client.is_on = False
    assert await async_turn_off_tv(client) is True


@pytest.mark.anyio
async def test_tv_power_actions_mixin():
    client = DummyPowerClient()
    await client.async_query_initial_state()
    assert await client.async_turn_on(settle_delay=0) is True
    assert await client.async_turn_off() is True


@pytest.mark.anyio
async def test_async_turn_on_tv_skips_wol_when_empty_targets_or_already_on():
    """Async turn_on skips Wake-on-LAN when mac_targets=[] or TV is already awake."""
    client = DummyPowerClient()

    # 1. Standby with explicit empty mac_targets=[] -> sends KEY_POWER without WoL
    client.connected = True
    client.is_on = False
    assert await async_turn_on_tv(client, mac_targets=[], settle_delay=0) is True
    client.send_wake_on_lan.assert_not_called()
    client.async_send_key.assert_awaited_once_with("KEY_POWER")

    # 2. Already connected and awake with mac_targets=None -> skips both WoL and KEY_POWER
    client.send_wake_on_lan.reset_mock()
    client.async_send_key.reset_mock()
    client.connected = True
    client.is_on = True
    assert await async_turn_on_tv(client, mac_targets=None, settle_delay=0) is True
    client.send_wake_on_lan.assert_not_called()
    client.async_send_key.assert_not_awaited()


@pytest.mark.anyio
async def test_async_turn_off_tv_sets_standby_guard_timestamp() -> None:
    """async_turn_off_tv stamps _last_standby_time and resets _last_power_toggle_time."""
    from custom_components.vidaa.tv.actions_power import async_turn_off_tv

    client = DummyPowerClient()
    client.connected = True
    client.is_on = True
    client._last_standby_time = 0.0
    client._last_power_toggle_time = 123.0

    assert await async_turn_off_tv(client) is True
    assert client.is_on is False
    assert client._last_standby_time > 0.0
    assert client._last_power_toggle_time == 0.0


@pytest.mark.anyio
async def test_async_turn_on_tv_skips_wol_when_connected_in_standby() -> None:
    """Connected standby/fake_sleep sends KEY_POWER without WoL to prevent double-toggle (#89)."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = False

    assert await async_turn_on_tv(client, mac_targets=["aa:bb:cc:dd:ee:ff"], settle_delay=0) is True
    client.async_send_key.assert_awaited_once_with("KEY_POWER")
    client.send_wake_on_lan.assert_not_called()
    assert client.is_on is True


@pytest.mark.anyio
async def test_async_turn_on_tv_falls_back_to_wol_when_standby_key_drops_connection() -> None:
    """If KEY_POWER fails because the MQTT socket dropped, fall back to WoL + reconnect."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = False
    client.nudge_reconnect = MagicMock()
    client.async_ensure_connected = AsyncMock()

    async def _fail_and_disconnect(_key: str) -> bool:
        client.connected = False
        return False

    client.async_send_key = AsyncMock(side_effect=_fail_and_disconnect)

    async def _reconnect_awake(_delay: float) -> None:
        client.connected = True
        client.is_on = True

    with patch("asyncio.sleep", side_effect=_reconnect_awake):
        assert await async_turn_on_tv(client, mac_targets=["aa:bb:cc:dd:ee:ff"], timeout=0.5, settle_delay=0) is True

    client.send_wake_on_lan.assert_called_once_with(["aa:bb:cc:dd:ee:ff"], ip="192.168.1.100")
    assert client.is_on is True


@pytest.mark.anyio
async def test_async_turn_on_tv_connected_key_failure_without_disconnect_returns_false() -> None:
    """When KEY_POWER fails while MQTT stays connected, return False without sending WoL."""
    client = DummyPowerClient()
    client.connected = True
    client.is_on = False
    client.async_send_key = AsyncMock(return_value=False)

    assert await async_turn_on_tv(client, mac_targets=["aa:bb:cc:dd:ee:ff"], settle_delay=0) is False
    client.send_wake_on_lan.assert_not_called()
    assert client._last_power_toggle_time == 0.0
    assert client.is_on is False


@pytest.mark.anyio
async def test_async_turn_on_tv_reconnect_suppresses_key_power_within_cooldown() -> None:
    """Reconnect loop skips KEY_POWER when within POWER_TOGGLE_COOLDOWN even if standby confirmed."""
    client = DummyPowerClient()
    client.connected = False
    client.is_on = False
    client.nudge_reconnect = MagicMock()
    client.async_ensure_connected = AsyncMock()
    client._last_power_toggle_time = time.time()

    async def _reconnect_standby(_delay: float) -> None:
        client.connected = True
        now = time.time()
        client._connected_time = now
        client._last_standby_time = now + 1

    with patch("asyncio.sleep", side_effect=_reconnect_standby):
        assert await async_turn_on_tv(client, mac_targets=["aa:bb:cc:dd:ee:ff"], timeout=0.5, settle_delay=0) is True

    client.send_wake_on_lan.assert_called_once()
    client.async_send_key.assert_not_awaited()
    assert client.is_on is True
