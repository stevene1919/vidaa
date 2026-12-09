"""Tests for protocol and tv subpackages."""

from __future__ import annotations

import asyncio
import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.protocol.auth import (
    apply_mqtt_tls,
    is_token_expired,
    perform_token_refresh,
)
from custom_components.vidaa.protocol.topics import (
    TOPIC_BROADCAST_BASEPATH,
    TopicPaths,
    build_topic_paths,
)
from custom_components.vidaa.protocol.wol import send_wake_on_lan
from custom_components.vidaa.tv.actions_input import (
    async_change_source_by_name_or_id,
    async_cycle_source,
    async_launch_app_by_name,
)
from custom_components.vidaa.tv.probe import (
    probe_tv_features_and_report,
)
from custom_components.vidaa.tv.settings import (
    SettingMenuItem,
    find_menu_item_by_name,
    parse_settings_payload,
)


def test_topic_paths() -> None:
    paths = build_topic_paths("test_client_123")
    assert isinstance(paths, TopicPaths)
    assert paths.ui == "/remoteapp/tv/ui_service/test_client_123/"
    assert paths.platform == "/remoteapp/tv/platform_service/test_client_123/"
    assert paths.mobile == "/remoteapp/mobile/test_client_123/"
    assert paths.remote == "/remoteapp/tv/remote_service/test_client_123/"
    assert paths.broadcast == TOPIC_BROADCAST_BASEPATH


def test_wake_on_lan_utilities() -> None:
    # Invalid or empty MAC
    assert send_wake_on_lan("") is False
    assert send_wake_on_lan("invalid-mac") is False

    with patch("socket.socket") as mock_socket:
        mock_sock_instance = MagicMock()
        mock_socket.return_value.__enter__.return_value = mock_sock_instance

        # Single valid MAC
        res = send_wake_on_lan("E8:51:77:AA:BB:CC", ip="192.168.1.100")
        assert res is True
        assert mock_sock_instance.sendto.called

        # Multiple MACs
        res_multi = send_wake_on_lan(["E8:51:77:AA:BB:CC", "E8:51:77:AA:BB:DD"])
        assert res_multi is True


def test_wake_on_lan_isolates_per_target_errors() -> None:
    """Failure on 255.255.255.255 does not prevent subnet broadcast and unicast WoL sends."""
    attempted_targets: list[str] = []

    class _FakeSock:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

        def setsockopt(self, *_args):
            pass

        def sendto(self, _data, addr):
            target, _port = addr
            attempted_targets.append(target)
            if target == "255.255.255.255":
                raise OSError("Network unreachable")

    with patch("socket.socket", return_value=_FakeSock()):
        assert send_wake_on_lan("E8:51:77:AA:BB:CC", ip="192.168.1.100", num_packets=1) is True

    assert "255.255.255.255" in attempted_targets
    assert "192.168.1.255" in attempted_targets
    assert "192.168.1.100" in attempted_targets


def test_token_expiration_logic() -> None:
    # 0 or None duration/time
    assert is_token_expired(None, None) is False
    assert is_token_expired(1000, 0) is False

    # Valid unexpired token (valid for 30 days, created just now)
    now = int(time.time())
    assert is_token_expired(now, 30) is False

    # Expired token (created 100 days ago)
    old_time = now - (100 * 86400)
    assert is_token_expired(old_time, 30) is True


def test_apply_mqtt_tls() -> None:
    mock_client = MagicMock()
    # SSL disabled
    apply_mqtt_tls(mock_client, certfile=None, keyfile=None, use_ssl=False)
    assert not mock_client.tls_set.called

    # SSL enabled without CA cert
    apply_mqtt_tls(mock_client, certfile="/fake/cert.pem", keyfile="/fake/key.pem", use_ssl=True)
    assert mock_client.tls_set.called
    assert mock_client.tls_insecure_set.called


def test_perform_token_refresh_validation() -> None:
    # Missing parameters returns None immediately
    assert perform_token_refresh(ip="192.168.1.100", client_id="", username="", refresh_token="") is None


@pytest.mark.anyio
async def test_perform_token_refresh_subscriptions() -> None:
    """Test that async_perform_token_refresh subscribes to exact topics rather than wildcard."""
    from unittest.mock import AsyncMock, patch

    from custom_components.vidaa.protocol.auth import async_perform_token_refresh

    subscribed_topics: list[tuple[str, int]] = []
    published_topics: list[tuple[str, str]] = []

    mock_client_instance = AsyncMock()

    # Async iterator for messages that terminates after yielding nothing
    async def empty_messages():
        if False:
            yield None

    mock_client_instance.messages = empty_messages()

    async def fake_subscribe(topic, qos=0):
        subscribed_topics.append((topic, qos))

    async def fake_publish(topic, payload=None, qos=0):
        published_topics.append((topic, str(payload)))

    mock_client_instance.subscribe = fake_subscribe
    mock_client_instance.publish = fake_publish

    # Make Client context manager return mock_client_instance
    class MockClientContext:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return mock_client_instance

        async def __aexit__(self, exc_type, exc_val, exc_tb):
            pass

    with (
        patch("aiomqtt.Client", MockClientContext),
        patch("custom_components.vidaa.protocol.auth.build_mqtt_ssl_context"),
    ):
        await async_perform_token_refresh(
            ip="192.168.1.100",
            client_id="test_client_id",
            username="his$123",
            refresh_token="test_refresh_token",
            timeout=0.1,
        )

    assert len(subscribed_topics) == 2
    topics = [t[0] for t in subscribed_topics]
    # Verify exact topics were subscribed (avoiding wildcard # which modern TVs reject with SUBACK 128)
    assert "/remoteapp/mobile/test_client_id/platform_service/data/tokenissuance" in topics
    assert "/remoteapp/mobile/test_client_id/platform_service/data/gettoken" in topics


@pytest.mark.anyio
async def test_navigation_feature_helpers() -> None:
    mock_client = MagicMock()
    mock_client.apps = [{"appId": "netflix", "name": "Netflix", "url": "https://netflix.com"}]
    mock_client.sources = [{"sourceid": "1", "sourcename": "HDMI 1"}, {"sourceid": "2", "sourcename": "HDMI 2"}]
    mock_client.current_source = "HDMI 1"
    mock_client.async_launch_app = AsyncMock(return_value=True)
    mock_client.async_change_source = AsyncMock(return_value=True)

    # Match and launch app
    assert await async_launch_app_by_name(mock_client, "Netflix") is True
    mock_client.async_launch_app.assert_awaited_with("netflix", "Netflix", "https://netflix.com")

    # Match and change source
    assert await async_change_source_by_name_or_id(mock_client, "HDMI 2") is True
    mock_client.async_change_source.assert_awaited_with("2", "HDMI 2")

    # Cycle source
    assert await async_cycle_source(mock_client) is True
    mock_client.async_change_source.assert_awaited_with("2", "HDMI 2")


def test_settings_item_and_probe_report() -> None:
    item = SettingMenuItem(menu_id=91, name="Picture Mode", value="Standard", options=["Standard", "Cinema"])
    assert item.menu_id == 91
    assert item.name == "Picture Mode"

    parsed = parse_settings_payload(
        {"menu_info": [{"menu_id": 91, "menu_name": "Picture Mode", "menu_value": "Cinema"}]}
    )
    found = find_menu_item_by_name(parsed, "Picture Mode", 91)
    assert found is not None
    assert found.value == "Cinema"

    mock_client = MagicMock()
    mock_client.connected = True
    mock_client.picture_settings = [item]
    mock_client.sound_settings = []
    mock_client.apps = []
    mock_client.sources = []

    with (
        patch("custom_components.vidaa.tv.probe.time.sleep"),
        patch("custom_components.vidaa.protocol.discovery.probe_udp_port", return_value=None),
        patch("custom_components.vidaa.tv.probe.get_tv_timestamp", return_value=None),
    ):
        report = probe_tv_features_and_report(
            client=mock_client,
            ping_result={"device_info": {"model_name": "TestTV"}, "tcp_port_open": True, "tls_handshake": True},
            ip="192.168.1.100",
            wait_time=0.01,
        )
    assert "TestTV" in report
    assert "Picture Mode" in report


def test_dispatch_incoming_mqtt_message() -> None:
    from custom_components.vidaa.protocol.dispatcher import dispatch_incoming_mqtt_message
    from custom_components.vidaa.protocol.topics import TopicPaths

    mock_client = MagicMock()
    mock_client.ip = "192.168.1.100"
    mock_client.topics = TopicPaths(
        ui="hisense_ui/",
        platform="hisense_platform/",
        mobile="hisense_sub_test/",
        broadcast="hisense_broadcast/",
        remote="hisense_remote/",
    )
    mock_client._auth_future = None
    mock_client._auth_code_future = None
    mock_client._token_future = None

    # Test state update dispatch
    dispatch_incoming_mqtt_message(
        mock_client, "hisense_broadcast/ui_service/state", '{"statetype": "app", "name": "Netflix"}'
    )
    mock_client._dispatch_state_update.assert_called_with({"statetype": "app", "name": "Netflix"})

    # Test volume update dispatch
    dispatch_incoming_mqtt_message(mock_client, "hisense_broadcast/ui_service/volume", '{"volume_value": 25}')
    mock_client._dispatch_volume_update.assert_called_with({"volume_value": 25})

    # Test device info dispatch
    dispatch_incoming_mqtt_message(
        mock_client, "hisense_sub_test/platform_service/data/getdeviceinfo", '{"devicename": "Living Room TV"}'
    )
    mock_client._dispatch_device_info_update.assert_called_with({"devicename": "Living Room TV"})


@pytest.mark.anyio
async def test_test_tv_ssl_connection_unauthenticated():
    """Verify async_test_tv_ssl_connection allows testing TLS handshake without presenting client certificates."""
    from unittest.mock import AsyncMock

    from custom_components.vidaa.protocol.auth import async_test_tv_ssl_connection

    mock_reader = AsyncMock()
    mock_writer = MagicMock()
    mock_writer.wait_closed = AsyncMock()
    mock_ssock = MagicMock()
    mock_ssock.cipher.return_value = ("TLS_AES_256_GCM_SHA384", "TLSv1.3", 256)
    mock_ssock.version.return_value = "TLSv1.3"
    mock_writer.get_extra_info.return_value = mock_ssock

    with (
        patch("asyncio.open_connection", return_value=(mock_reader, mock_writer)),
        patch("custom_components.vidaa.protocol.auth.build_mqtt_ssl_context"),
    ):
        res = await async_test_tv_ssl_connection("192.168.1.100")
        assert res["connected"] is True
        assert res["tls_version"] == "TLSv1.3"
        assert res["cipher"] == "TLS_AES_256_GCM_SHA384"
        assert res["client_cert_presented"] is False
        assert res["certfile"] is None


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
    client.connected = True
    client.is_on = False
    client.send_wake_on_lan = MagicMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)

    await async_turn_on_tv(client, mac_targets=None, settle_delay=0)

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
    client.send_wake_on_lan.assert_called_once()
    client.async_send_key.assert_not_called()


@pytest.mark.anyio
async def test_async_turn_on_tv_cooldown_prevents_duplicate_key_power_toggle() -> None:
    """Rapid turn_on calls suppress duplicate KEY_POWER toggle within cooldown window (Issue #76)."""
    import time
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
