"""Tests for Hisense VIDAA config flow and auto-discovery."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import (
    CONF_BRAND,
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    CONF_MANUFACTURER,
    CONF_MODEL,
    CONF_SW_VERSION,
)


@pytest.mark.anyio
async def test_ssdp_discovery_vidaa_tv(monkeypatch):
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    # Mock set_unique_id and abort checks
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    discovery_info = SsdpServiceInfo(
        ssdp_usn="uuid:12345678-1234-5678-1234-567812345678::urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_st="urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_location="http://192.168.1.100:38400/MediaServer/rendererdevicedesc.xml",
        ssdp_headers={"_host": "192.168.1.100"},
        upnp={
            "friendlyName": "Living Room TV",
            "manufacturer": "Hisense",
            "modelName": "65U7G",
            "modelDescription": "vidaa_support=1\nbrand=his\nmacWifi=e8:51:77:aa:bb:cc\n",
        },
    )

    result = await flow.async_step_ssdp(discovery_info)
    assert result["type"] == "form"
    assert result["step_id"] == "discovery_confirm"
    assert flow.ip_address == "192.168.1.100"
    assert flow.mac_address == "e8:51:77:aa:bb:cc"
    assert flow.model == "65U7G"
    assert flow.manufacturer == "Hisense"
    assert flow.brand == "his"


@pytest.mark.anyio
async def test_ssdp_discovery_non_vidaa_ignored():
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    discovery_info = SsdpServiceInfo(
        ssdp_usn="uuid:sonos-1234::urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_st="urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_location="http://192.168.1.199:1400/xml/device_description.xml",
        ssdp_headers={"_host": "192.168.1.199"},
        upnp={
            "friendlyName": "Sonos Speaker",
            "manufacturer": "Sonos",
            "modelName": "Play:1",
            "modelDescription": "Sonos Smart Speaker",
        },
    )

    result = await flow.async_step_ssdp(discovery_info)
    assert result["type"] == "abort"
    assert result["reason"] == "not_vidaa_tv"


@pytest.mark.anyio
async def test_options_step_creates_entry():
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    flow.ip_address = "192.168.1.100"
    flow.mac_address = "e8:51:77:aa:bb:cc"
    flow.discovered_title = "Hisense TV"
    flow.model = "65U7G"
    flow.manufacturer = "Hisense"
    flow.sw_version = "V1.0"

    mock_client = MagicMock()
    mock_client.client_id = "test_client_id"
    mock_client.username = "hisense"
    mock_client.password = "pass"
    mock_client.access_token = "token123"
    mock_client.access_token_time = 1700000000
    mock_client.access_token_duration = 3600
    mock_client.refresh_token = "reftoken123"
    mock_client.refresh_token_time = 1700000000
    mock_client.refresh_token_duration = 86400
    mock_client.async_disconnect = AsyncMock()
    mock_client.disconnect = MagicMock()
    flow.client = mock_client

    result = await flow._async_finish_setup()

    assert result["type"] == "create_entry"
    assert result["title"] == "Hisense TV"
    assert result["data"][CONF_IP_ADDRESS] == "192.168.1.100"
    assert result["data"][CONF_MAC_ADDRESS] == "e8:51:77:aa:bb:cc"
    assert result["data"][CONF_MODEL] == "65U7G"
    assert result["data"][CONF_MANUFACTURER] == "Hisense"
    assert result["data"][CONF_BRAND] == "his"
    assert result["data"][CONF_SW_VERSION] == "V1.0"
    assert result["options"]["enable_wol"] is True
    assert result["options"]["include_apps_in_sources"] is True
    assert result["options"]["enable_media_controls"] is False
    assert result["options"]["enable_picture_controls"] is False
    assert result["options"]["enable_sound_controls"] is False
    assert result["options"]["enable_audio_only"] is False
    assert mock_client.async_disconnect.called or mock_client.disconnect.called
    assert flow.client is None


@pytest.mark.anyio
async def test_pin_submit_finishes_with_safe_defaults_without_capability_probe(monkeypatch):
    """Submitting PIN finishes setup directly with safe defaults and skips capability probing."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    flow.ip_address = "192.168.1.100"
    flow.mac_address = "e8:51:77:aa:bb:cc"
    flow.discovered_title = "Hisense TV"

    mock_client = MagicMock()
    mock_client.connected = True
    mock_client.brand = "his"
    mock_client.client_id = "test_client_id"
    mock_client.username = "hisense"
    mock_client.password = "pass"
    mock_client.access_token = "token123"
    mock_client.access_token_time = 1700000000
    mock_client.access_token_duration = 3600
    mock_client.refresh_token = "reftoken123"
    mock_client.refresh_token_time = 1700000000
    mock_client.refresh_token_duration = 86400
    mock_client.async_submit_pin = AsyncMock(return_value={"accesstoken": "token123"})
    mock_client.async_get_device_fingerprint = AsyncMock(return_value={})
    mock_client.async_get_picture_settings = AsyncMock()
    mock_client.async_get_sound_settings = AsyncMock()
    mock_client.async_disconnect = AsyncMock()
    flow.client = mock_client

    result = await flow.async_step_auth(user_input={"pin_code": "1234"})
    assert result["type"] == "create_entry"
    assert result["options"]["enable_wol"] is True
    assert result["options"]["include_apps_in_sources"] is True
    assert result["options"]["enable_media_controls"] is False
    assert result["options"]["enable_picture_controls"] is False
    assert result["options"]["enable_sound_controls"] is False
    assert result["options"]["enable_audio_only"] is False
    assert not mock_client.async_get_picture_settings.called
    assert not mock_client.async_get_sound_settings.called


@pytest.mark.anyio
async def test_user_step_auto_certs_missing_routes_to_certs(monkeypatch):
    """When certificates are not present on disk, auto profile routes to certs step."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    monkeypatch.setattr(
        "custom_components.vidaa.protocol.check_certs_exist",
        lambda c, k: False,
    )

    result = await flow.async_step_user(user_input={"ip_address": "192.168.1.100", "auth_profile": "auto"})
    assert result["type"] == "form"
    assert result["step_id"] == "upload"

    # From upload, choosing manual paths routes to certs step
    manual_res = await flow.async_step_upload(user_input={"manual_paths": True})
    assert manual_res["type"] == "form"
    assert manual_res["step_id"] == "certs"


@pytest.mark.anyio
async def test_user_step_explicit_model_routes_to_certs(monkeypatch):
    """When an explicit model profile is selected, it routes to upload step if certs missing."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    monkeypatch.setattr(
        "custom_components.vidaa.protocol.check_certs_exist",
        lambda c, k: False,
    )

    result = await flow.async_step_user(user_input={"ip_address": "192.168.1.100", "auth_profile": "modern"})
    assert result["type"] == "form"
    assert result["step_id"] == "upload"


@pytest.mark.anyio
async def test_certs_step_submission_valid(monkeypatch):
    """Submitting valid cert paths connects and transitions to auth step."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"
    flow.auth_profile = "modern"
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    monkeypatch.setattr(
        "custom_components.vidaa.protocol.check_certs_exist",
        lambda c, k: True,
    )
    monkeypatch.setattr(
        "custom_components.vidaa.flow.certs.check_certs_exist",
        lambda c, k: True,
    )
    monkeypatch.setattr(
        "custom_components.vidaa.flow.certs.validate_ssl_certs",
        lambda c, k: (True, None),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_start_auth",
        AsyncMock(return_value=None),
    )

    result = await flow.async_step_certs(
        user_input={
            "use_ssl": True,
            "certfile": "/config/certs/vidaa_2024_cert.pem",
            "keyfile": "/config/certs/vidaa_2024_key.pem",
        }
    )
    assert result["type"] == "form"
    assert result["step_id"] == "auth"
