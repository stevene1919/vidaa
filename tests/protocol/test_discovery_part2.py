"""Unit tests for discovery and timestamp sync functions."""

from unittest.mock import MagicMock, patch


def test_parse_ssdp_discovery_dual_mac():
    """Test parse_ssdp_discovery extracts both WiFi and Ethernet MACs and assigns primary/secondary."""
    from custom_components.vidaa.protocol.discovery import parse_ssdp_discovery

    ssdp_info = MagicMock()
    ssdp_info.ssdp_headers = {"_host": "192.168.1.100"}
    ssdp_info.ssdp_udn = "uuid:hisense-tv-12345"
    ssdp_info.upnp = {
        "friendlyName": "Hisense 58A53FXVT",
        "manufacturer": "Hisense",
        "modelName": "58A53FXVT",
        "modelDescription": (
            "vidaa_support=1\n"
            "transport_protocol=3160\n"
            "brand=his\n"
            "macWifi=e85177aabbcc\n"
            "macEthernet=e43bc9aabbcc\n"
            "model=58A53FXVT\n"
        ),
    }

    # Case 1: ARP matches ethernet
    with patch("custom_components.vidaa.protocol.discovery.get_arp_mac", return_value="e4:3b:c9:aa:bb:cc"):
        info = parse_ssdp_discovery(ssdp_info)
        assert info is not None
        assert info.mac_address == "e4:3b:c9:aa:bb:cc"
        assert info.secondary_mac_address == "e8:51:77:aa:bb:cc"

    # Case 2: ARP matches wifi
    with patch("custom_components.vidaa.protocol.discovery.get_arp_mac", return_value="e8:51:77:aa:bb:cc"):
        info = parse_ssdp_discovery(ssdp_info)
        assert info is not None
        assert info.mac_address == "e8:51:77:aa:bb:cc"
        assert info.secondary_mac_address == "e4:3b:c9:aa:bb:cc"


def test_probe_udp_port_success():
    """Test UDP port 36671 probe receiving and parsing discovery payload."""
    from custom_components.vidaa.protocol.discovery import probe_udp_port

    mock_sock = MagicMock()
    mock_payload = b'{"devicename": "Living Room TV", "model": "58A53FXVT", "mac": "e8:51:77:aa:bb:cc"}'
    mock_sock.recvfrom.return_value = (mock_payload, ("192.168.1.100", 36671))

    with patch("socket.socket", return_value=mock_sock):
        res = probe_udp_port("192.168.1.100", timeout=0.5)

    assert res is not None
    assert res["ip"] == "192.168.1.100"
    assert res["name"] == "Living Room TV"
    assert res["model"] == "58A53FXVT"
    assert res["mac"] == "e8:51:77:aa:bb:cc"


def test_probe_udp_port_timeout():
    """Test UDP port 36671 probe timing out gracefully returns None."""
    from custom_components.vidaa.protocol.discovery import probe_udp_port

    mock_sock = MagicMock()
    mock_sock.recvfrom.side_effect = TimeoutError()

    with patch("socket.socket", return_value=mock_sock):
        res = probe_udp_port("192.168.1.100", timeout=0.1)

    assert res is None
