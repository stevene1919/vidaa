"""Tests for VIDAA Smart TV sensor platform."""

import pytest

from custom_components.vidaa.sensor import (
    VidaaActiveAppSensor,
    VidaaActiveSourceSensor,
    VidaaClockDriftSensor,
    VidaaReportedNameSensor,
    VidaaSessionStatusSensor,
)


def test_active_app_and_source_remote_launcher_transition(mock_client, mock_entry):
    """Test Active App and Source sensors correctly handle remote_launcher broadcast (Issue #58)."""
    mock_client.connected = True
    mock_client.is_on = True
    app_sensor = VidaaActiveAppSensor(mock_client, mock_entry)
    source_sensor = VidaaActiveSourceSensor(mock_client, mock_entry)

    app_sensor._handle_applist_update(
        [
            {"appId": "1", "appName": "netflix"},
            {"appId": "3", "appName": "youtube"},
        ]
    )
    # Enter Netflix
    app_sensor._handle_state_update({"statetype": "app", "name": "netflix", "url": "netflix", "appId": "1"})
    assert app_sensor.native_value == "netflix"

    # Return to Home Screen via remote_launcher
    app_sensor._handle_state_update({"statetype": "remote_launcher"})
    assert app_sensor.native_value == "Home Launcher"
    assert app_sensor.extra_state_attributes["last_known_app"] == "Home Launcher"

    # Active source sensor on remote_launcher and app transitions
    source_sensor._handle_state_update({"statetype": "remote_launcher"})
    assert source_sensor.native_value == "Home Launcher"
    assert source_sensor.icon == "mdi:view-dashboard"

    source_sensor._handle_state_update({"statetype": "app", "name": "youtube", "appId": "3"})
    assert source_sensor.native_value == "App"
    assert source_sensor.icon == "mdi:application"

    # Enter YouTube
    app_sensor._handle_state_update({"statetype": "app", "name": "youtube", "url": "youtube", "appId": "3"})
    assert app_sensor.native_value == "youtube"


def test_sensor_disabled_by_default(mock_client, mock_entry):
    """Verify specialized diagnostic sensors are disabled by default."""
    s_drift = VidaaClockDriftSensor(mock_client, mock_entry)
    assert s_drift.entity_registry_enabled_default is False

    s_name = VidaaReportedNameSensor(mock_client, mock_entry)
    assert s_name.entity_registry_enabled_default is False


@pytest.mark.anyio
async def test_sensors_hydrate_from_cached_client_state_on_startup(mock_entry):
    """Active App, Active Source, and Session Status hydrate from telemetry received before platform setup."""
    from custom_components.vidaa.client import VidaaClient

    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", client_id="cid")
    client.connected = True
    client.is_on = True
    client._dispatch_applist_update(
        [
            {"appId": "1", "name": "Netflix", "isFav": True, "httpIcon": "iconDownloadhttps://example.com/nf.png"},
            {"appId": "3", "name": "YouTube", "isFav": False},
        ]
    )
    client._dispatch_sourcelist_update(
        [
            {"sourceid": "TV", "sourcename": "TV", "is_signal": "0", "has_signal": "0"},
            {
                "sourceid": "HDMI1",
                "sourcename": "HDMI1",
                "displayname2": "Chromecast",
                "is_signal": "0",
                "has_signal": "1",
            },
            {"sourceid": "HDMI2", "sourcename": "HDMI2", "is_signal": "1", "has_signal": "1"},
        ]
    )

    # Sensors instantiated AFTER MQTT telemetry already arrived
    app_sensor = VidaaActiveAppSensor(client, mock_entry)
    source_sensor = VidaaActiveSourceSensor(client, mock_entry)

    assert app_sensor.native_value == "HDMI Input"
    assert app_sensor.icon == "mdi:video-input-hdmi"
    assert app_sensor.extra_state_attributes["total_installed_apps"] == 2

    assert source_sensor.native_value == "HDMI2"
    assert source_sensor.extra_state_attributes["available_sources"] == ["TV", "HDMI1", "HDMI2"]
    assert source_sensor.extra_state_attributes["connected_inputs"] == ["HDMI1", "HDMI2"]
    assert source_sensor.extra_state_attributes["last_known_source"] == "HDMI2"

    # Also verify app-state with lowercase TV broadcast ("netflix", no appId) resolves to canonical "Netflix" + artwork
    client._dispatch_state_update({"statetype": "app", "name": "netflix", "url": "netflix"})
    await app_sensor.async_added_to_hass()
    await source_sensor.async_added_to_hass()
    assert client.current_app == "Netflix"
    assert client.current_app_id == "1"
    assert app_sensor.native_value == "Netflix"
    assert app_sensor.entity_picture == "https://example.com/nf.png"
    assert source_sensor.native_value == "App"

    # Verify sourceswitch with sourceid-only payload resolves friendly name and input label
    client._dispatch_state_update({"statetype": "sourceswitch", "sourceid": "HDMI1"})
    assert source_sensor.native_value == "HDMI1"
    assert source_sensor.extra_state_attributes["connected_device"] == "Chromecast"
    assert app_sensor.native_value == "HDMI Input"

    # Verify AV physical input reports AV Input with component icon
    client._dispatch_state_update({"statetype": "sourceswitch", "sourceid": "AVS", "sourcename": "AV"})
    assert app_sensor.native_value == "AV Input"
    assert app_sensor.icon == "mdi:video-input-component"

    # Verify SessionStatusSensor hydrates pre-existing auth_failed=True on init
    client.connected = False
    client.auth_failed = True
    status_sensor = VidaaSessionStatusSensor(client, mock_entry)
    assert status_sensor.native_value == "reauth_required"
