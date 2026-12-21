"""Silver coverage tests for tv/fingerprint.py, protocol/pairing.py, protocol/upnp.py, and protocol/discovery.py."""

from __future__ import annotations

import email.utils
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest

from custom_components.vidaa.protocol.discovery import (
    async_probe_udp_port,
    normalize_brand_code,
    parse_ssdp_discovery,
    parse_zeroconf_discovery,
    probe_udp_port,
)
from custom_components.vidaa.protocol.upnp import VidaaUpnpClient


@pytest.mark.anyio
async def test_upnp_and_discovery_coverage() -> None:
    """Cover protocol/upnp.py and protocol/discovery.py remaining branches."""
    # UPnP
    xml_desc = (
        '<?xml version="1.0"?>'
        '<root xmlns="urn:schemas-upnp-org:device-1-0"><device>'
        "<friendlyName>TV</friendlyName>"
        "<modelDescription>model=55U7\nvoice=1</modelDescription>"
        "</device></root>"
    )
    get_resp = MagicMock()
    get_resp.status = 200
    get_resp.headers = {"Date": email.utils.formatdate(1700000000, usegmt=True)}
    get_resp.read = AsyncMock(return_value=xml_desc.encode("utf-8"))
    get_cm = MagicMock()
    get_cm.__aenter__ = AsyncMock(return_value=get_resp)
    get_cm.__exit__ = AsyncMock(return_value=False)

    bad_xml_post = MagicMock()
    bad_xml_post.status = 200
    bad_xml_post.text = AsyncMock(return_value="<not-closed")
    post_cm = MagicMock()
    post_cm.__aenter__ = AsyncMock(return_value=bad_xml_post)
    post_cm.__exit__ = AsyncMock(return_value=False)

    session = MagicMock(closed=False)
    session.get.return_value = get_cm
    session.post.return_value = post_cm
    upnp = VidaaUpnpClient("192.168.1.100", session=session)

    ts = await upnp.async_get_tv_timestamp()
    assert ts == 1700000000
    fp = await upnp.async_get_device_fingerprint()
    assert fp["model"] == "55U7" and fp["voice"] == "1"

    assert await upnp.async_get_volume() is None
    assert await upnp.async_get_mute() is None
    assert await upnp.async_get_transport_info() is None

    session.post.side_effect = aiohttp.ClientError("conn err")
    st, msg = await upnp.async_send_soap("/p", "s", "a")
    assert st == 0 and "conn err" in msg

    session.post.side_effect = RuntimeError("unexpected")
    st2, msg2 = await upnp.async_send_soap("/p", "s", "a")
    assert st2 == 0 and "unexpected" in msg2

    # SOAP fallback from 38400 to 18400 caches _active_port
    ok_resp = MagicMock(status=200)
    ok_resp.text = AsyncMock(return_value="<ok/>")
    ok_cm = MagicMock()
    ok_cm.__aenter__ = AsyncMock(return_value=ok_resp)
    ok_cm.__aexit__ = AsyncMock(return_value=False)
    session.post.side_effect = [aiohttp.ClientError("38400 closed"), ok_cm]
    st3, msg3 = await upnp.async_send_soap("/p", "s", "a")
    assert st3 == 200 and msg3 == "<ok/>"
    assert upnp._active_port == 18400

    # Discovery
    assert normalize_brand_code("my-toshiba-tv") == "tos"
    assert normalize_brand_code("superhisensetv") == "his"

    assert (
        parse_ssdp_discovery(SimpleNamespace(upnp={"manufacturer": "Hisense"}, ssdp_headers={}, ssdp_location=None))
        is None
    )

    ssdp_info = SimpleNamespace(
        upnp={
            "manufacturer": "Hisense",
            "modelDescription": "macWifi=\nmacWifi=e8:51:77:aa:bb:cc\nmacEthernet=e8:51:77:aa:bb:cc\nnetwork_device=e8:51:77:aa:bb:cc",
        },
        ssdp_headers={},
        ssdp_location="http://192.168.1.100:38400/desc.xml",
    )
    with patch("custom_components.vidaa.protocol.discovery.get_arp_mac", return_value=None):
        parsed = parse_ssdp_discovery(ssdp_info)
    assert parsed is not None
    assert parsed.host == "192.168.1.100"
    assert parsed.secondary_mac_address is None

    assert parse_zeroconf_discovery(SimpleNamespace(host=None)) is None
    zc_non_map = parse_zeroconf_discovery(
        SimpleNamespace(host="192.168.1.100", properties=["invalid"], name="TV._airplay._tcp.local.")
    )
    assert zc_non_map is not None
    zc_str_prop = parse_zeroconf_discovery(
        SimpleNamespace(host="192.168.1.100", properties={"md": "U7H"}, name="Bedroom TV._airplay._tcp.local.")
    )
    assert zc_str_prop is not None and zc_str_prop.model == "U7H"

    # probe_udp_port + async_probe_udp_port
    fake_sock = MagicMock()
    fake_sock.sendto.side_effect = [OSError("send fail"), None, None]
    fake_sock.recvfrom.side_effect = [
        (b"{}", ("192.168.1.101", 36671)),
        (b"HI_RAW", ("192.168.1.100", 36671)),
    ]
    with patch("socket.socket", return_value=fake_sock):
        udp = probe_udp_port("192.168.1.100", timeout=1.0)
    assert udp is not None and udp["raw"] == {"raw": "HI_RAW"}

    fake_sock2 = MagicMock()
    fake_sock2.recvfrom.side_effect = RuntimeError("recv fail")
    with patch("socket.socket", return_value=fake_sock2):
        assert probe_udp_port("192.168.1.100", timeout=1.0) is None

    with patch("custom_components.vidaa.protocol.discovery.probe_udp_port", return_value={"ip": "192.168.1.100"}):
        assert await async_probe_udp_port("192.168.1.100") == {"ip": "192.168.1.100"}
