"""Unit tests for VidaaUpnpClient and UPnP LAN Control services."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.protocol.upnp import (
    HisenseUpnpClient,
    VidaaUpnpClient,
)
from tests.protocol.test_upnp import (
    SAMPLE_DEVICE_DESC,  # noqa: F401
    SAMPLE_GET_MUTE_RESP,  # noqa: F401
    SAMPLE_GET_TRANSPORT_RESP,  # noqa: F401
    SAMPLE_GET_VOLUME_RESP,  # noqa: F401
)


@pytest.fixture
def mock_session():
    """Returns an aiohttp-compatible mock session."""
    session = MagicMock()
    session.closed = False
    return session


def test_upnp_desc_parsers() -> None:
    """Test dedicated UPnP descriptor parsing utilities."""
    from custom_components.vidaa.tv.upnp_desc import (
        parse_upnp_description_properties,
        parse_upnp_friendly_name,
        parse_upnp_renderer_descriptor,
    )

    xml_sample = """<?xml version="1.0"?>
    <root xmlns="urn:schemas-upnp-org:device-1-0">
        <device>
            <friendlyName>Lounge Hisense TV</friendlyName>
            <modelName>VIDAA UHD</modelName>
            <modelNumber>65U7H</modelNumber>
            <manufacturer>Hisense</manufacturer>
            <modelDescription>
                macWifi=aa:bb:cc:dd:ee:01
                macEthernet=aa:bb:cc:dd:ee:02
                brand=Hisense
                platform=MTK9602
                vidaa_support=1
                voice=remote
                transport_protocol=mqtt
            </modelDescription>
        </device>
    </root>
    """

    assert parse_upnp_friendly_name(xml_sample) == "Lounge Hisense TV"
    assert parse_upnp_friendly_name("<invalid>xml") is None

    props = parse_upnp_description_properties("brand=Hisense\nplatform=MTK9602\nkey_without_val")
    assert props == {"brand": "Hisense", "platform": "MTK9602"}

    desc = parse_upnp_renderer_descriptor(xml_sample)
    assert desc["friendly_name"] == "Lounge Hisense TV"
    assert desc["model_name"] == "VIDAA UHD"
    assert desc["model_number"] == "65U7H"
    assert desc["manufacturer"] == "Hisense"
    assert desc["mac_wifi"] == "aa:bb:cc:dd:ee:01"
    assert desc["mac_ethernet"] == "aa:bb:cc:dd:ee:02"
    assert desc["brand"] == "Hisense"
    assert desc["platform"] == "MTK9602"
    assert desc["vidaa_support"] == "1"
    assert desc["voice"] == "remote"
    assert desc["transport_protocol"] == "mqtt"

    empty_desc = parse_upnp_renderer_descriptor("not valid xml")
    assert empty_desc["friendly_name"] is None


@pytest.mark.anyio
async def test_upnp_injected_session_retention():
    """Verify that injecting an external aiohttp.ClientSession does not close it on client close."""
    external_session = MagicMock()
    external_session.closed = False
    external_session.close = AsyncMock()

    client = VidaaUpnpClient("192.168.1.100", session=external_session)
    assert client._session is external_session
    assert client._owns_session is False

    await client.close()
    external_session.close.assert_not_called()


@pytest.mark.anyio
async def test_upnp_owned_session_closed():
    """Verify that when no session is injected, the internally created session is closed."""
    client = VidaaUpnpClient("192.168.1.100", session=None)
    mock_internal_session = MagicMock()
    mock_internal_session.closed = False
    mock_internal_session.close = AsyncMock()
    client._session = mock_internal_session
    client._owns_session = True

    await client.close()
    mock_internal_session.close.assert_called_once()


@pytest.mark.anyio
async def test_upnp_get_device_fingerprint_with_model_description(mock_session):
    """Verify that async_get_device_fingerprint parses key=value pairs from modelDescription."""
    desc_xml = """<?xml version="1.0"?>
<root xmlns="urn:schemas-upnp-org:device-1-0">
    <device>
        <friendlyName>Toshiba TV</friendlyName>
        <modelName>Renderer</modelName>
        <modelNumber>55C350</modelNumber>
        <manufacturer>SmartTV</manufacturer>
        <modelDescription>vidaa_support=1
brand=tos
platform=MTK9602
transport_protocol=3290
macWifi=e85177aabbcc
macEthernet=001122334455</modelDescription>
    </device>
</root>
"""
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.read = AsyncMock(return_value=desc_xml.encode("utf-8"))

    cm = AsyncMock()
    cm.__aenter__.return_value = mock_resp
    mock_session.get.return_value = cm

    client = VidaaUpnpClient("192.168.1.100", session=mock_session)
    info = await client.async_get_device_fingerprint()

    assert info["friendly_name"] == "Toshiba TV"
    assert info["model_name"] == "Renderer"
    assert info["model_number"] == "55C350"
    assert info["manufacturer"] == "SmartTV"
    assert info["brand"] == "tos"
    assert info["vidaa_support"] == "1"
    assert info["platform"] == "MTK9602"
    assert info["transport_protocol"] == "3290"
    assert info["mac_wifi"] == "e85177aabbcc"
    assert info["mac_ethernet"] == "001122334455"


def test_upnp_client_alias() -> None:
    """Verify VidaaUpnpClient and HisenseUpnpClient aliases match."""
    assert HisenseUpnpClient is VidaaUpnpClient
    assert VidaaClient is VidaaClient
