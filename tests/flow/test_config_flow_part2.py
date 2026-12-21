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
)


@pytest.mark.anyio
async def test_zeroconf_discovery(monkeypatch):
    """Test mDNS / Zeroconf discovery handling."""
    from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    monkeypatch.setattr(
        "custom_components.vidaa.flow.helpers.get_arp_mac",
        lambda host: "e8:51:77:aa:bb:cc",
    )
    monkeypatch.setattr(
        "custom_components.vidaa.protocol.discovery.get_arp_mac",
        lambda host: "e8:51:77:aa:bb:cc",
    )
    monkeypatch.setattr(
        "custom_components.vidaa.protocol.network_utils.get_arp_mac",
        lambda host: "e8:51:77:aa:bb:cc",
    )

    discovery_info = ZeroconfServiceInfo(
        ip_address="192.168.1.100",
        ip_addresses=["192.168.1.100"],
        port=36669,
        hostname="hisensetv.local.",
        type="_vidaa._tcp.local.",
        name="Living Room TV._vidaa._tcp.local.",
        properties={},
    )

    result = await flow.async_step_zeroconf(discovery_info)
    assert result["type"] == "form"
    assert result["step_id"] == "discovery_confirm"
    assert flow.ip_address == "192.168.1.100"
    assert flow.mac_address == "e8:51:77:aa:bb:cc"


@pytest.mark.anyio
async def test_config_flow_async_remove_cleans_up_client():
    """Test async_remove disconnects running flow client."""
    hass = MagicMock(spec=HomeAssistant)
    import asyncio

    hass.async_create_background_task = MagicMock(
        side_effect=lambda coro, *a, **kw: asyncio.get_running_loop().create_task(coro)
    )

    flow = VidaaConfigFlow()
    flow.hass = hass
    mock_client = MagicMock()
    mock_client.async_disconnect = AsyncMock()
    flow.client = mock_client

    flow.async_remove()
    assert hass.async_create_background_task.called
    assert flow.client is None


@pytest.mark.anyio
async def test_config_flow_async_remove_noop_without_client():
    """Test async_remove executes cleanly when client is None."""
    flow = VidaaConfigFlow()
    flow.client = None
    flow.async_remove()
    assert flow.client is None


@pytest.mark.anyio
async def test_config_flow_async_remove_without_hass():
    """Test async_remove calls disconnect synchronously if hass is not set."""
    flow = VidaaConfigFlow()
    flow.hass = None
    mock_client = MagicMock()
    mock_client.disconnect = MagicMock()
    mock_client.async_disconnect = AsyncMock()
    flow.client = mock_client

    flow.async_remove()
    assert mock_client.async_disconnect.called or mock_client.disconnect.called
    assert flow.client is None


@pytest.mark.anyio
async def test_certs_step_submission_invalid_pem(monkeypatch):
    """Submitting corrupted or invalid cert paths displays invalid_ssl_cert error."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"
    flow.auth_profile = "modern"

    monkeypatch.setattr(
        "custom_components.vidaa.flow.certs.check_certs_exist",
        lambda c, k: True,
    )
    monkeypatch.setattr(
        "custom_components.vidaa.flow.certs.validate_ssl_certs",
        lambda c, k: (False, "invalid_ssl_cert: PEM lib error"),
    )

    result = await flow.async_step_certs(
        user_input={
            "use_ssl": True,
            "certfile": "/config/certs/corrupted.pem",
            "keyfile": "/config/certs/corrupted.key",
        }
    )
    assert result["type"] == "form"
    assert result["step_id"] == "certs"
    assert result["errors"]["base"] == "invalid_ssl_cert"


@pytest.mark.anyio
async def test_ssdp_discovery_toshiba_tv(monkeypatch):
    """Test SSDP discovery and entry creation for OEM Toshiba TV preserves brand code."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    discovery_info = SsdpServiceInfo(
        ssdp_usn="uuid:toshiba-1234::urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_st="urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_location="http://192.168.1.125:38400/MediaServer/rendererdevicedesc.xml",
        ssdp_headers={"_host": "192.168.1.125"},
        upnp={
            "friendlyName": "Toshiba 55C350",
            "manufacturer": "Toshiba",
            "modelName": "55C350",
            "modelDescription": "transport_protocol=3290\nbrand=tos\nmacWifi=00:11:22:33:44:55\n",
        },
    )

    result = await flow.async_step_ssdp(discovery_info)
    assert result["type"] == "form"
    assert result["step_id"] == "discovery_confirm"
    assert flow.ip_address == "192.168.1.125"
    assert flow.brand == "tos"
    assert flow.manufacturer == "Toshiba"

    mock_client = MagicMock()
    mock_client.brand = "tos"
    mock_client.client_id = "test_tos_client"
    mock_client.username = "tos123"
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

    result_options = await flow._async_finish_setup()
    assert result_options["type"] == "create_entry"
    assert result_options["data"][CONF_BRAND] == "tos"
    assert result_options["data"][CONF_MANUFACTURER] == "Toshiba"


@pytest.mark.anyio
async def test_manual_ip_upnp_brand_autodetect(monkeypatch):
    """Test manual IP entry auto-detects brand from UPnP descriptor before pairing."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    flow.ip_address = "192.168.1.150"
    flow.auth_profile = "auto"
    flow.use_ssl = True

    # Mock VidaaUpnpClient.async_get_device_fingerprint returning Loewe TV descriptor
    mock_upnp = {
        "brand": "loe",
        "manufacturer": "Loewe",
        "model_name": "bild v.65",
        "friendly_name": "Loewe TV",
    }
    monkeypatch.setattr(
        "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
        AsyncMock(return_value=mock_upnp),
    )

    created_clients = []

    def mock_client_factory(*args, **kwargs):
        client = MagicMock()
        client.brand = kwargs.get("brand", "his")
        client.auth_profile = kwargs.get("auth_profile", "auto")
        client.async_probe_auth_methods = AsyncMock(return_value={})
        client.async_start_auth = AsyncMock()
        created_clients.append(client)
        return client

    monkeypatch.setattr("custom_components.vidaa.config_flow.VidaaClient", mock_client_factory)
    monkeypatch.setattr(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=True))
    monkeypatch.setattr(flow, "async_step_auth", AsyncMock(return_value={"type": "form", "step_id": "auth"}))

    await flow._async_init_client_and_auth()

    assert flow.brand == "loe"
    assert flow.manufacturer == "Loewe"
    assert len(created_clients) == 1
    assert created_clients[0].brand == "loe"


@pytest.mark.anyio
async def test_ssdp_discovery_multi_tv_offers_new_tv():
    """Verify SSDP discovery offers a second TV when a different TV is already configured."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    # Simulate existing TV 1 in config entries
    existing_entry = MagicMock()
    existing_entry.unique_id = "e8:51:77:aa:bb:cc"
    existing_entry.data = {CONF_IP_ADDRESS: "192.168.1.100", CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc"}
    flow._async_current_entries = MagicMock(return_value=[existing_entry])

    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    # Discovery arrives for TV 2 (different MAC & IP)
    discovery_info = SsdpServiceInfo(
        ssdp_usn="uuid:87654321-4321-8765-4321-876543210000::urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_st="urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_location="http://192.168.1.105:38400/MediaServer/rendererdevicedesc.xml",
        ssdp_headers={"_host": "192.168.1.105"},
        upnp={
            "friendlyName": "Bedroom TV",
            "manufacturer": "Hisense",
            "modelName": "58A53FXVT",
            "modelDescription": "vidaa_support=1\nbrand=his\nmacWifi=aa:bb:cc:dd:ee:02\n",
        },
    )

    result = await flow.async_step_ssdp(discovery_info)
    assert result["type"] == "form"
    assert result["step_id"] == "discovery_confirm"
    assert flow.ip_address == "192.168.1.105"
    assert flow.mac_address == "aa:bb:cc:dd:ee:02"
    flow.async_set_unique_id.assert_awaited_once_with("aa:bb:cc:dd:ee:02")
    flow._abort_if_unique_id_configured.assert_called_once_with(updates={CONF_IP_ADDRESS: "192.168.1.105"})
