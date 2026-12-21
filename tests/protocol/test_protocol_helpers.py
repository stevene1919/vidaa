"""Tests for protocol and tv subpackages."""

from __future__ import annotations

import time
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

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
