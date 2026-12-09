"""Unit tests for VidaaClient state processing and callbacks."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.vidaa.client import VidaaClient


def test_apply_state_update_fake_sleep_vocabulary():
    """F2-leg3/F3-leg4: fake_sleep_1 means waking (ON); fake_sleep_0 and "off"-ish mean off.

    item 10 acceptance: (a) fake_sleep_1 => ON, (b) fake_sleep_0 => off, and (c) a
    statetype containing "off" is off (the agreed behaviour across state + entities).
    """
    from custom_components.vidaa.tv.state import apply_state_update

    client = VidaaClient(ip="192.168.1.100", client_id="cid")

    # (b) fake_sleep_0 => off
    apply_state_update(client, {"statetype": "fake_sleep_0"})
    assert client.state == "off"
    assert client.is_on is False

    # (a) fake_sleep_1 => ON (TV waking up; not a "sleep depth")
    apply_state_update(client, {"statetype": "fake_sleep_1"})
    assert client.state == "on"
    assert client.is_on is True

    # (c) a statetype containing "off" is off
    apply_state_update(client, {"statetype": "poweroff"})
    assert client.state == "off"
    assert client.is_on is False

    # An ordinary active statetype still reports on
    apply_state_update(client, {"statetype": "livetv"})
    assert client.state == "on"

    # (d) remote_launcher and launcher update current_app (Issue #58)
    apply_state_update(client, {"statetype": "app", "appname": "Netflix", "appid": "1"})
    assert client.current_app == "Netflix"
    assert client.current_app_id == "1"

    apply_state_update(client, {"statetype": "remote_launcher"})
    assert client.state == "on"
    assert client.current_app == "Home Launcher"
    assert client.current_app_id is None

    # (e) switching to HDMI source clears current_app so remote activity does not stick
    apply_state_update(
        client,
        {"statetype": "sourceswitch", "sourcename": "HDMI2", "displayname2": "Chromecast"},
    )
    assert client.state == "on"
    assert client.current_source == "HDMI2"
    assert client.current_app is None
    assert client.current_app_id is None
    assert client.connected_device == "Chromecast"

    # (f) switching to app with standard VIDAA payload names (name, appId)
    apply_state_update(client, {"statetype": "app", "name": "YouTube", "appId": "3"})
    assert client.state == "on"
    assert client.current_app == "YouTube"
    assert client.current_app_id == "3"
    assert client.connected_device is None


def test_device_info_telemetry_and_entity_binding():
    """Test getdeviceinfo and gettvinfo telemetry update client state and VidaaEntity device_info."""
    from custom_components.vidaa.entity import VidaaEntity

    client = VidaaClient(ip="192.168.1.100", client_id="test_client")
    client.update_topic_paths()

    # Dispatch getdeviceinfo telemetry
    mock_msg = MagicMock()
    mock_msg.topic = f"{client.topics.mobile}platform_service/data/getdeviceinfo"
    mock_msg.payload = b'{"model_name": "58A53FXVT", "tv_version": "V0000.06.30T.N0921"}'
    client._on_message(None, None, mock_msg)

    assert client.model_name == "58A53FXVT"
    assert client.firmware_version == "V0000.06.30T.N0921"

    # Dispatch gettvinfo telemetry
    mock_msg = MagicMock()
    mock_msg.topic = f"{client.topics.mobile}platform_service/data/gettvinfo"
    mock_msg.payload = b'{"brand": "his", "uVersion": "U6.1.0"}'
    client._on_message(None, None, mock_msg)

    assert client.manufacturer == "Hisense"
    assert client.firmware_version == "U6.1.0"

    # Test entity device_info property uses live telemetry over static entry fallback
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry_id"
    mock_entry.title = "Living Room TV"
    mock_entry.data = {
        "mac_address": "e8:51:77:aa:bb:cc",
        "model": "VIDAA TV",
        "manufacturer": "SmartTV",
        "sw_version": "1.0",
    }
    mock_entry.options = {}

    entity = VidaaEntity(client, mock_entry)
    dev_info = entity.device_info

    assert dev_info["manufacturer"] == "Hisense"
    assert dev_info["model"] == "58A53FXVT"
    assert dev_info["sw_version"] == "U6.1.0"


def test_entity_device_info_brand_fallback():
    """Test VidaaEntity falls back to BRAND_MAP based on brand code when manufacturer is unset."""
    from custom_components.vidaa.entity import VidaaEntity

    client = VidaaClient(ip="192.168.1.125", brand="loe")
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry_loe"
    mock_entry.title = "Loewe bild i"
    mock_entry.data = {
        "mac_address": "00:11:22:33:44:55",
        "brand": "loe",
    }
    mock_entry.options = {}

    entity = VidaaEntity(client, mock_entry)
    dev_info = entity.device_info
    assert dev_info["manufacturer"] == "Loewe"


def test_generic_manufacturer_filtered_in_device_info_update():
    """Generic manufacturer names are not applied to client.manufacturer."""
    from custom_components.vidaa.tv.state import apply_device_info_update

    client = MagicMock()
    client.manufacturer = "Hisense"
    client.model_name = "OriginalModel"

    # Broadcast with generic manufacturer "SmartTV"
    apply_device_info_update(client, {"manufacturer": "SmartTV", "model": "65U7G"})

    assert client.manufacturer == "Hisense"  # Unchanged!
    assert client.model_name == "65U7G"


def test_device_info_update_extracts_dual_mac():
    """Test apply_device_info_update extracts eth0 and wlan0 MAC addresses."""
    from custom_components.vidaa.tv.state import apply_device_info_update

    client = MagicMock()
    client.mac_ethernet = None
    client.mac_wifi = None

    apply_device_info_update(
        client,
        {
            "eth0": "e43bc9aabbcc",
            "wlan0": "e85177aabbcc",
            "model_name": "58A53FXVT",
        },
    )

    assert client.mac_ethernet == "e4:3b:c9:aa:bb:cc"
    assert client.mac_wifi == "e8:51:77:aa:bb:cc"


@pytest.mark.anyio
async def test_async_send_command_text_prefixes():
    """Test async_send_command parses and dispatches text and clear commands."""
    from custom_components.vidaa.tv.actions_input import async_send_command

    client = VidaaClient(ip="192.168.1.100", client_id="test_client")
    client.async_send_text_input = AsyncMock()

    assert await async_send_command(client, "text:Inception") is True
    client.async_send_text_input.assert_called_with("Inception", action="insert")

    assert await async_send_command(client, "type:Interstellar") is True
    client.async_send_text_input.assert_called_with("Interstellar", action="insert")

    assert await async_send_command(client, "text:replace:Dune") is True
    client.async_send_text_input.assert_called_with("Dune", action="replace")

    assert await async_send_command(client, "text:clear") is True
    client.async_send_text_input.assert_called_with("", action="clear")

    assert await async_send_command(client, "clear_text") is True
    client.async_send_text_input.assert_called_with("", action="clear")


def test_sourcelist_with_active_signal_does_not_wake_standby_tv():
    """Test sourcelist broadcast with active HDMI signal (is_signal=1) does not wake client in standby (Issue #61)."""
    client = VidaaClient(ip="192.168.1.100", client_id="test_client")
    client.update_topic_paths()

    # 1. TV reports standby via fake_sleep_0
    mock_msg = MagicMock()
    mock_msg.topic = f"{client.topics.broadcast}ui_service/state"
    mock_msg.payload = b'{"statetype": "fake_sleep_0"}'
    client._on_message(None, None, mock_msg)

    assert client.state == "off"
    assert client.is_on is False

    # 2. TV broadcasts sourcelist where an external device (e.g. Apple TV on HDMI1) has active signal
    mock_msg.topic = f"{client.topics.mobile}ui_service/data/sourcelist"
    mock_msg.payload = (
        b'[{"sourceid": "284", "sourcename": "VIDAA tv", "is_signal": "0", "has_signal": "1"}, '
        b'{"sourceid": "HDMI1", "sourcename": "HDMI1", "is_signal": "1", "has_signal": "0"}]'
    )
    client._on_message(None, None, mock_msg)

    # Client must remain in standby/off!
    assert client.state == "off"
    assert client.is_on is False
    assert client.current_source == "HDMI1"

    # 3. gettvinfo confirms fake_sleep_state == 0 (standby)
    mock_msg.topic = f"{client.topics.mobile}platform_service/data/gettvinfo"
    mock_msg.payload = b'{"fake_sleep": 1, "fake_sleep_state": 0, "uVersion": "V0000.09.50P"}'
    client._on_message(None, None, mock_msg)
    assert client.state == "off"
    assert client.is_on is False

    # 4. When TV is actually awake (fake_sleep_state == 1 in gettvinfo), even if ui_service/state was missed/stale (#53)
    state_events = []
    client.register_state_callback(lambda d: state_events.append(d))
    mock_msg.topic = f"{client.topics.mobile}platform_service/data/gettvinfo"
    mock_msg.payload = b'{"fake_sleep": 1, "fake_sleep_state": 1, "uVersion": "V0000.09.50P"}'
    client._on_message(None, None, mock_msg)

    assert client.state == "on"
    assert client.is_on is True
    assert len(state_events) == 1
    assert state_events[0]["statetype"] == "fake_sleep_1"
    assert state_events[0]["sourcename"] == "HDMI1"


def test_gettvinfo_fake_sleep_disabled_reports_on_and_wakes_entity():
    """Test gettvinfo with fake_sleep=0 (Fast Power On disabled in TV menu) transitions client to ON (Issue #76)."""
    client = VidaaClient(ip="192.168.1.100", client_id="test_client")
    client.update_topic_paths()
    client.state = "off"
    assert client.is_on is False

    state_events = []
    client.register_state_callback(lambda d: state_events.append(d))

    mock_msg = MagicMock()
    mock_msg.topic = f"{client.topics.mobile}platform_service/data/gettvinfo"
    # When Fast Power On is turned off in TV settings, the TV completely cuts power in standby.
    # Reaching MQTT with fake_sleep=0 confirms the TV is awake.
    mock_msg.payload = b'{"fake_sleep": 0, "uVersion": "V0000.09.60C.Q0516"}'
    client._on_message(None, None, mock_msg)

    assert client.state == "on"
    assert client.is_on is True
    assert len(state_events) == 1
    assert state_events[0]["statetype"] == "fake_sleep_1"
