"""UPnP, DLNA, mDNS, and ARP device fingerprinting for VIDAA Smart TVs."""

from __future__ import annotations

import contextlib
import email.utils
import logging
import os
import socket
import time
import urllib.request
from typing import TYPE_CHECKING, Any

from .fingerprint_upnp import UPNP_PORTS, probe_upnp_services
from .upnp_desc import (
    parse_soap_mute_response,
    parse_soap_transport_info_response,
    parse_soap_volume_response,
    parse_upnp_description_properties,
    parse_upnp_friendly_name,
    parse_upnp_renderer_descriptor,
)

if TYPE_CHECKING:
    from zeroconf import Zeroconf

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "UPNP_PORTS",
    "format_drift_human",
    "get_arp_mac",
    "get_device_fingerprint",
    "get_tv_timestamp",
    "parse_soap_mute_response",
    "parse_soap_transport_info_response",
    "parse_soap_volume_response",
    "parse_upnp_description_properties",
    "parse_upnp_friendly_name",
    "parse_upnp_renderer_descriptor",
    "probe_upnp_services",
    "query_mdns_fingerprint",
    "query_upnp_descriptor",
]


def format_drift_human(offset: int) -> str:
    """Formats a clock drift offset in seconds into a human-readable duration."""
    if offset == 0:
        return "0s"
    abs_off = abs(offset)
    days, rem = divmod(abs_off, 86400)
    hours, rem = divmod(rem, 3600)
    mins, secs = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days}d")
    if hours:
        parts.append(f"{hours}h")
    if mins:
        parts.append(f"{mins}m")
    if secs or not parts:
        parts.append(f"{secs}s")
    return ("-" if offset < 0 else "+") + " ".join(parts)


def get_tv_timestamp(ip: str, timeout: float = 2.0) -> int | None:
    """Fetches the live timestamp from the TV's UPnP HTTP Date header."""
    for port in UPNP_PORTS:
        try:
            url = f"http://{ip}:{port}/MediaServer/rendererdevicedesc.xml"
            req = urllib.request.Request(url, headers={"User-Agent": "HisenseVIDAAClient"})
            with urllib.request.urlopen(req, timeout=timeout) as response:
                date_str = response.headers.get("Date")
                if date_str:
                    dt = email.utils.parsedate_to_datetime(date_str)
                    return int(dt.timestamp())
        except Exception as e:
            _LOGGER.debug("Could not fetch TV clock from HTTP Date header on port %s: %s", port, e)
    return None


def get_arp_mac(ip: str) -> str | None:
    """Discovers hardware MAC address via getmac or Linux ARP table."""
    with contextlib.suppress(Exception):
        from getmac import get_mac_address

        mac = get_mac_address(ip=ip)
        if isinstance(mac, str) and mac:
            return mac.lower()

    with contextlib.suppress(Exception):
        if os.path.exists("/proc/net/arp"):
            with open("/proc/net/arp") as f:
                for line in f:
                    parts = line.split()
                    if len(parts) >= 4 and parts[0] == ip:
                        mac = parts[3]
                        if mac != "00:00:00:00:00:00":
                            return mac.lower()

    return None


def query_upnp_descriptor(ip: str, timeout: float = 2.0) -> dict[str, Any]:
    """Queries UPnP/DLNA XML descriptors across candidate ports (38400, 18400)."""
    info: dict[str, Any] = {
        "friendly_name": None,
        "model_name": None,
        "model_number": None,
        "manufacturer": None,
        "brand": None,
        "platform": None,
        "vidaa_support": None,
        "voice": None,
        "transport_protocol": None,
        "mac_wifi": None,
        "mac_ethernet": None,
        "upnp_raw": None,
        "tv_timestamp": None,
    }

    for port in UPNP_PORTS:
        try:
            url = f"http://{ip}:{port}/MediaServer/rendererdevicedesc.xml"
            req = urllib.request.Request(url, headers={"User-Agent": "HisenseVIDAATestClient"})
            with urllib.request.urlopen(req, timeout=timeout) as response:
                if not info["tv_timestamp"]:
                    date_str = response.headers.get("Date") if hasattr(response, "headers") else None
                    if date_str:
                        with contextlib.suppress(Exception):
                            dt = email.utils.parsedate_to_datetime(date_str)
                            info["tv_timestamp"] = int(dt.timestamp())
                content = response.read().decode("utf-8", errors="ignore")
                parsed_desc = parse_upnp_renderer_descriptor(content)
                info.update({key: val for key, val in parsed_desc.items() if val is not None})
            if info["model_name"] or info["friendly_name"]:
                break
        except Exception as e:
            _LOGGER.debug("UPnP device description query failed on port %s: %s", port, e)

    return info


def query_mdns_fingerprint(ip: str, timeout: float = 2.0, zc: Zeroconf | None = None) -> dict[str, Any]:
    """Queries mDNS/Zeroconf records for AirPlay/HomeKit device models."""
    info: dict[str, Any] = {
        "model_code": None,
        "firmware_version": None,
        "serial_number": None,
        "manufacturer": None,
    }

    try:
        from zeroconf import ServiceBrowser, ServiceListener

        discovered: dict[str, Any] = {}
        target_ip = ip

        class MDNSListener(ServiceListener):
            def add_service(self, zc_inst: Zeroconf, type_: str, name: str) -> None:
                with contextlib.suppress(Exception):
                    s_info = zc_inst.get_service_info(type_, name)
                    if s_info:
                        addrs: list[str] = []
                        for a in getattr(s_info, "addresses", ()) or ():
                            with contextlib.suppress(OSError, TypeError):
                                addrs.append(socket.inet_ntoa(a))
                        if target_ip in addrs:
                            discovered[type_] = s_info.properties

            def update_service(self, zc_inst: Zeroconf, type_: str, name: str) -> None:
                pass

            def remove_service(self, zc_inst: Zeroconf, type_: str, name: str) -> None:
                pass

        # Never create a Zeroconf instance here.  Home Assistant 2024.1+ logs a
        # deprecation warning for integrations that instantiate their own Zeroconf
        # instead of using the shared instance provided by
        # ``await homeassistant.components.zeroconf.async_get_instance(hass)``.
        # Callers running inside HA must pass that shared instance via the ``zc``
        # parameter.  When ``zc`` is None (standalone use or unit tests), mDNS
        # discovery is skipped gracefully — UPnP already captures model / firmware.

        if zc is not None:
            browser = ServiceBrowser(zc, ["_airplay._tcp.local.", "_hap._tcp.local."], MDNSListener())
            time.sleep(1.0)
            browser.cancel()

        airplay = discovered.get("_airplay._tcp.local.", {})
        hap = discovered.get("_hap._tcp.local.", {})

        model_bytes = airplay.get(b"model") or hap.get(b"md")
        fv_bytes = airplay.get(b"fv")
        serial_bytes = airplay.get(b"serialNumber")
        company_bytes = airplay.get(b"company") or airplay.get(b"manufacturer")

        if model_bytes:
            info["model_code"] = model_bytes.decode("utf-8", errors="ignore")
        if fv_bytes:
            info["firmware_version"] = fv_bytes.decode("utf-8", errors="ignore")
        if serial_bytes:
            info["serial_number"] = serial_bytes.decode("utf-8", errors="ignore")
        if company_bytes:
            info["manufacturer"] = company_bytes.decode("utf-8", errors="ignore")
    except Exception as e:
        _LOGGER.debug("mDNS device discovery skipped: %s", e)

    return info


def get_device_fingerprint(ip: str, timeout: float = 2.0, zc: Zeroconf | None = None) -> dict[str, Any]:
    """Fetches UPnP, DLNA, and mDNS device metadata for model and capability identification."""
    info = {
        "friendly_name": None,
        "model_name": None,
        "model_number": None,
        "model_code": None,
        "manufacturer": None,
        "brand": None,
        "platform": None,
        "vidaa_support": None,
        "voice": None,
        "transport_protocol": None,
        "mac_wifi": None,
        "mac_ethernet": None,
        "firmware_version": None,
        "serial_number": None,
        "upnp_raw": None,
        "tv_timestamp": None,
    }

    upnp_info = query_upnp_descriptor(ip=ip, timeout=timeout)
    info.update({k: v for k, v in upnp_info.items() if v is not None})

    mdns_info = query_mdns_fingerprint(ip=ip, timeout=timeout, zc=zc)
    if mdns_info.get("model_code"):
        info["model_code"] = mdns_info["model_code"]
    if mdns_info.get("firmware_version"):
        info["firmware_version"] = mdns_info["firmware_version"]
    if mdns_info.get("serial_number"):
        info["serial_number"] = mdns_info["serial_number"]
    if mdns_info.get("manufacturer") and not info.get("manufacturer"):
        info["manufacturer"] = mdns_info["manufacturer"]

    return info
