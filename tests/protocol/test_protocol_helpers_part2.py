"""Tests for protocol and tv subpackages."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient


@pytest.mark.anyio
async def test_ping_tv_client_cert_tracking():
    """Verify async_ping_tv accurately tracks whether client certificates were presented."""
    from unittest.mock import AsyncMock, MagicMock

    from custom_components.vidaa.protocol.ping import async_ping_tv

    mock_reader = AsyncMock()
    mock_writer = AsyncMock()
    mock_writer.close = MagicMock()
    with (
        patch("asyncio.open_connection", return_value=(mock_reader, mock_writer)),
        patch(
            "custom_components.vidaa.protocol.ping.async_test_tv_ssl_connection",
            return_value={
                "connected": True,
                "tls_version": "TLSv1.3",
                "cipher": "TLS_AES_256_GCM_SHA384",
                "client_cert_presented": False,
                "certfile": None,
                "keyfile": None,
            },
        ),
        patch(
            "custom_components.vidaa.protocol.ping.async_probe_tv_auth_methods",
            return_value={
                "legacy_static": {"rc": None, "supported": False},
                "standard_dynamic": {"rc": None, "supported": False},
                "middle_dynamic": {"rc": None, "supported": False},
                "modern_dynamic": {"rc": None, "supported": False},
                "client_cert_presented": False,
            },
        ),
        patch("custom_components.vidaa.tv.fingerprint.get_device_fingerprint", return_value={}),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
            AsyncMock(return_value={}),
        ),
        patch("custom_components.vidaa.protocol.upnp.VidaaUpnpClient.close", AsyncMock()),
    ):
        res = await async_ping_tv("192.168.1.100")
        assert res["tcp_port_open"] is True
        assert res["tls_handshake"] is True
        assert res["client_cert_presented"] is False


def test_on_connect_subscribes_client_own_mobile_push_tree() -> None:
    """F8-leg3: the live session must subscribe the client's own mobile/<cid>/# tree."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid", username="his$1", access_token="tok")
    mqtt_mock = MagicMock()
    client.mqtt_client = mqtt_mock
    with patch.object(client, "async_query_initial_state", AsyncMock()):
        client._on_connect(mqtt_mock, None, None, 0)

    subscribed: list[str] = []
    for call in mqtt_mock.subscribe.call_args_list:
        for topic, _qos in call.args[0]:
            subscribed.append(topic)

    assert f"{client.topics.mobile}#" in subscribed
    client.disconnect()


@pytest.mark.anyio
async def test_query_initial_state_requests_capability() -> None:
    """F7-leg3: async_query_initial_state must publish ui_service/actions/capability (empty payload)."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.mqtt_client = MagicMock()
    client.connected = True
    client.async_publish = AsyncMock(return_value=True)

    await client.async_query_initial_state()

    capability_topic = f"{client.topics.ui}actions/capability"
    published = {c.args[0]: c.args[1] for c in client.async_publish.await_args_list}
    assert capability_topic in published
    assert published[capability_topic] == ""


@pytest.mark.anyio
async def test_set_volume_and_async_set_volume() -> None:
    """Test async_set_volume publishes changevolume action."""
    from custom_components.vidaa.tv.actions_media import async_set_volume

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.mqtt_client = MagicMock()
    client.async_publish = AsyncMock(return_value=True)

    await async_set_volume(client, 30)
    client.async_publish.assert_awaited_once_with(f"{client.topics.platform}actions/changevolume", "30")

    await client.async_set_volume(40)
    assert client.async_publish.await_count == 2


@pytest.mark.anyio
async def test_async_turn_on_tv_reconnect_race_skips_key_power_when_already_awake() -> None:
    """When TV wakes via WoL and reconnects MQTT, do not send KEY_POWER if initial state reports awake."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = False
    client.is_on = False
    client.has_active_signal = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)

    async def fake_ensure_connected() -> bool:
        client.connected = True
        return True

    async def fake_sleep(delay: float) -> None:
        if delay >= 1.0:
            # Simulate TV broadcasting sourceswitch/gettvinfo within the 1.0s settle window
            client.is_on = True
            client.has_active_signal = True

    client.async_ensure_connected = AsyncMock(side_effect=fake_ensure_connected)

    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", side_effect=fake_sleep):
        res = await async_turn_on_tv(client, mac_targets=["e8:51:77:aa:bb:cc"])

    assert res is True
    assert client.is_on is True
    client.send_wake_on_lan.assert_called_once()
    client.async_send_key.assert_not_called()


@pytest.mark.anyio
async def test_async_turn_on_tv_reconnect_sends_key_power_when_still_in_standby() -> None:
    """When TV reconnects MQTT and remains in fake_sleep_0 standby, send KEY_POWER to wake screen."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = False
    client.is_on = False
    client.has_active_signal = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)

    async def fake_ensure_connected() -> bool:
        client.connected = True
        client._connected_time = 100.0
        client._last_standby_time = 101.0
        return True

    client.async_ensure_connected = AsyncMock(side_effect=fake_ensure_connected)

    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", new_callable=AsyncMock):
        res = await async_turn_on_tv(client, mac_targets=["e8:51:77:aa:bb:cc"])

    assert res is True
    assert client.is_on is True
    client.send_wake_on_lan.assert_called_once()
    client.async_send_key.assert_awaited_once_with("KEY_POWER")


@pytest.mark.anyio
async def test_async_turn_on_tv_reconnect_cold_boot_skips_key_power() -> None:
    """When TV reconnects MQTT after WoL during cold-boot without standby telemetry, do not send KEY_POWER."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.tv.actions_power import async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = False
    client.is_on = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)

    async def fake_ensure_connected() -> bool:
        client.connected = True
        client._connected_time = 100.0
        client._last_standby_time = 0.0
        return True

    client.async_ensure_connected = AsyncMock(side_effect=fake_ensure_connected)

    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", new_callable=AsyncMock):
        res = await async_turn_on_tv(client, mac_targets=["e8:51:77:aa:bb:cc"])

    assert res is True
    assert client.is_on is True
    client.send_wake_on_lan.assert_called_once()
    client.async_send_key.assert_not_called()


@pytest.mark.anyio
async def test_async_delayed_initial_query_retries_on_cold_boot() -> None:
    """_async_delayed_initial_query retries initial queries during cold-boot until state is resolved."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.is_on = False
    client._connected_time = 100.0
    client._last_standby_time = 0.0
    client.async_query_initial_state = AsyncMock()

    calls = 0

    async def fake_sleep(delay: float) -> None:
        nonlocal calls
        calls += 1
        if calls == 3:
            # Simulate platform_service waking up on second retry
            client.is_on = True

    with patch("custom_components.vidaa.protocol.connection.asyncio.sleep", side_effect=fake_sleep):
        await client._async_delayed_initial_query()

    # Initial call at 0.5s + 1 retry at 2.0s = 2 calls
    assert client.async_query_initial_state.call_count == 2


@pytest.mark.anyio
async def test_async_delayed_initial_query_stops_when_standby_confirmed() -> None:
    """_async_delayed_initial_query does not retry if explicit standby telemetry was received."""
    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.is_on = False
    client._connected_time = 100.0
    client._last_standby_time = 101.0  # Confirmed standby telemetry arrived
    client.async_query_initial_state = AsyncMock()

    with patch("custom_components.vidaa.protocol.connection.asyncio.sleep", new_callable=AsyncMock):
        await client._async_delayed_initial_query()

    # Only the initial query at 0.5s was dispatched; retries stopped because standby is confirmed
    assert client.async_query_initial_state.call_count == 1


@pytest.mark.anyio
async def test_turn_off_does_not_impose_power_toggle_cooldown() -> None:
    """Turning off the TV must not set _last_power_toggle_time or block subsequent turn-on commands."""
    from custom_components.vidaa.tv.actions_power import async_turn_off_tv, async_turn_on_tv

    client = VidaaClient(ip="192.168.1.100", client_id="cid")
    client.connected = True
    client.is_on = True
    client.async_send_key = AsyncMock(return_value=True)

    # Turn off TV
    res_off = await async_turn_off_tv(client)
    assert res_off is True
    assert client.is_on is False
    assert getattr(client, "_last_power_toggle_time", 0.0) == 0.0

    # Turn on TV immediately afterwards without waiting for cooldown
    with patch("custom_components.vidaa.tv.actions_power.asyncio.sleep", new_callable=AsyncMock):
        res_on = await async_turn_on_tv(client)

    assert res_on is True
    assert client.is_on is True
    # Sent KEY_POWER for turn-off and KEY_POWER for turn-on
    assert client.async_send_key.call_count == 2
