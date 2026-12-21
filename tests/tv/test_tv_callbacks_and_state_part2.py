"""Coverage tests for tv/navigation.py, tv/state.py, tv/callbacks.py, tv/probe.py, and sensor/__init__.py."""

from __future__ import annotations

from types import SimpleNamespace

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.sensor import (
    VidaaActiveAppSensor,
    VidaaActiveSourceSensor,
    VidaaMqttTrackingSensor,
    _format_input_app_label,
)


def test_sensor_init_coverage() -> None:
    """Cover sensor/__init__.py remaining branches."""
    assert _format_input_app_label("TV") == "Live TV"
    assert _format_input_app_label("Custom") == "TV Input"

    client = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    entry = SimpleNamespace(
        entry_id="s1",
        title="VIDAA TV",
        data={"mac_address": "e8:51:77:aa:bb:cc"},
        options={},
        runtime_data=SimpleNamespace(client=client, artwork_tracker=None),
    )

    client.connected = False
    client.state = "off"
    base_off = VidaaMqttTrackingSensor(client, entry, default_on="On", default_off="Off")
    assert base_off.native_value == "Off"
    base_off._register_custom_callbacks()
    base_off._unregister_custom_callbacks()
    base_off.hass = None
    base_off._handle_connected()
    assert base_off.native_value == "Standby"

    client.connected = True
    client.state = "off"
    base_stby = VidaaMqttTrackingSensor(client, entry, default_on="On", default_off="Off")
    assert base_stby.native_value == "Standby"

    app_sensor = VidaaActiveAppSensor(client, entry)
    app_sensor.hass = None
    client.connected = False
    app_sensor._sync_from_client()
    assert app_sensor.native_value == "Off"

    client.connected = True
    client.state = "on"
    client.current_app = None
    client.current_source = "TV"
    app_sensor._sync_from_client()
    assert app_sensor.native_value == "Live TV"

    app_sensor._attr_native_value = "Standby"
    app_sensor._handle_sourcelist_update([{"sourcename": "TV", "is_signal": "1"}])
    assert app_sensor.native_value == "Live TV"

    app_sensor._handle_state_update("not-a-dict")  # type: ignore[arg-type]
    client.connected = False
    app_sensor._handle_state_update({"statetype": "playing"})
    assert app_sensor.native_value == "Off"

    client.connected = True
    client.state = "on"
    app_sensor._handle_state_update({"statetype": "sourceswitch", "sourcename": "TV"})
    assert app_sensor.native_value == "Live TV"

    src_sensor = VidaaActiveSourceSensor(client, entry)
    src_sensor.hass = None
    client.connected = False
    src_sensor._sync_from_client()
    assert src_sensor.native_value == "Off"
    client.connected = True
    client.state = "off"
    src_sensor._sync_from_client()
    assert src_sensor.native_value == "Standby"
    client.connected = False
    src_sensor._handle_state_update({"statetype": "sourceswitch"})
    assert src_sensor.native_value == "Off"
