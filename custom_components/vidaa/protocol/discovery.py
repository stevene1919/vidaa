"""Auto-discovery handlers and network utilities for VIDAA Smart TVs."""

from __future__ import annotations

import asyncio
import json
import logging
import socket
import time
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.helpers.service_info.zeroconf import ZeroconfServiceInfo

from ..const import BRAND_CODE_MAP, BRAND_MAP, GENERIC_MANUFACTURERS
from ..tv.fingerprint import (
    UPNP_PORTS,
    format_drift_human,
    get_arp_mac,
    get_device_fingerprint,
    get_tv_timestamp,
    probe_upnp_services,
    query_mdns_fingerprint,
    query_upnp_descriptor,
)
from .discovery_ssdp import DiscoveredTvInfo, parse_ssdp_discovery
from .ping import ping_tv

_LOGGER = logging.getLogger(__name__)


def normalize_brand_code(brand_or_mfg: str | None) -> str:
    """Normalize any brand string or manufacturer name to its canonical 3-letter VIDAA cryptographic prefix."""
    if not brand_or_mfg:
        return "his"
    cleaned = brand_or_mfg.strip().lower()
    if cleaned in BRAND_CODE_MAP:
        return BRAND_CODE_MAP[cleaned]
    # Check word tokens first to avoid substring false positives (e.g. 'bra' matching 'unrecognized_brand')
    for token in cleaned.replace("-", " ").replace("_", " ").split():
        if token in BRAND_CODE_MAP:
            return BRAND_CODE_MAP[token]
    # Longer brand names (>= 4 chars) can match as substrings (e.g. 'hisense', 'toshiba', 'schneider')
    for key, code in BRAND_CODE_MAP.items():
        if len(key) >= 4 and key in cleaned:
            return code
    # Preserve explicit 3-letter alphanumeric brand code from UPnP (e.g. brand=xyz)
    if len(cleaned) == 3 and cleaned.isalnum():
        return cleaned
    return "his"


__all__ = [
    "BRAND_CODE_MAP",
    "BRAND_MAP",
    "GENERIC_MANUFACTURERS",
    "UDP_DISCOVERY_PORT",
    "UPNP_PORTS",
    "DiscoveredTvInfo",
    "async_probe_udp_port",
    "format_drift_human",
    "get_arp_mac",
    "get_device_fingerprint",
    "get_tv_timestamp",
    "normalize_brand_code",
    "parse_ssdp_discovery",
    "parse_zeroconf_discovery",
    "ping_tv",
    "probe_udp_port",
    "probe_upnp_services",
    "query_mdns_fingerprint",
    "query_upnp_descriptor",
]

UDP_DISCOVERY_PORT: int = 36671
UDP_DISCOVERY_PAYLOADS: list[bytes] = [
    b'{"request": "discover", "device": "phone", "version": "1.0"}',
    b"HiSmart:discover",
    b'{"request": "discover"}',
]


def parse_zeroconf_discovery(
    discovery_info: ZeroconfServiceInfo | Mapping[str, Any] | Any,
) -> DiscoveredTvInfo | None:
    """Parses Zeroconf / mDNS discovery info."""
    host = getattr(discovery_info, "host", None)
    if not host:
        return None

    properties = getattr(discovery_info, "properties", {}) or {}

    def _get_prop(*keys: str) -> str | None:
        if not isinstance(properties, Mapping):
            return None
        for key in keys:
            for k, v in properties.items():
                k_str = k.decode("utf-8", errors="ignore") if isinstance(k, bytes) else str(k)
                if k_str.lower() == key.lower():
                    if isinstance(v, bytes):
                        return v.decode("utf-8", errors="ignore").strip()
                    return str(v).strip()
        return None

    raw_model = _get_prop("md", "model")
    raw_mfg = _get_prop("manufacturer", "company", "brand")

    brand_code = normalize_brand_code(raw_mfg)
    mfg_clean = (raw_mfg or "").strip()
    if mfg_clean.lower() in GENERIC_MANUFACTURERS or not mfg_clean:
        manufacturer = BRAND_MAP.get(brand_code, "Hisense")
    else:
        manufacturer = BRAND_MAP.get(mfg_clean.lower(), mfg_clean)

    svc_name = getattr(discovery_info, "name", None) or ""
    clean_name = svc_name.split("._")[0].strip() if "._" in svc_name else svc_name.strip()
    if clean_name and clean_name.lower() not in GENERIC_MANUFACTURERS and clean_name.lower() != "smart tv":
        title = clean_name
    else:
        title = f"{manufacturer} TV ({host})"

    model = raw_model or "VIDAA TV"
    mac_address = get_arp_mac(host)

    return DiscoveredTvInfo(
        host=host,
        title=title,
        model=model,
        manufacturer=manufacturer,
        mac_address=mac_address,
        unique_id=mac_address,
        is_vidaa=True,
        brand=brand_code,
    )


def probe_udp_port(ip: str, timeout: float = 1.5, port: int = UDP_DISCOVERY_PORT) -> dict[str, Any] | None:
    """Send UDP discovery probes to a target IP on port 36671.

    Returns device metadata dictionary if the TV responds, or None.
    """
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        for payload in UDP_DISCOVERY_PAYLOADS:
            try:
                sock.sendto(payload, (ip, port))
            except OSError as err:
                _LOGGER.debug("Failed sending UDP probe to %s:%s: %s", ip, port, err)

        start_time = time.time()
        while time.time() - start_time < timeout:
            try:
                data, addr = sock.recvfrom(4096)
                if addr[0] != ip or not data:
                    continue
                try:
                    resp = json.loads(data.decode("utf-8", errors="ignore"))
                except Exception:
                    resp = {"raw": data.decode("utf-8", errors="ignore")}

                name = (
                    resp.get("devicename") or resp.get("name") or resp.get("device_name") or resp.get("friendly_name")
                )
                model = resp.get("model") or resp.get("model_name")
                raw_mac = resp.get("mac") or resp.get("macaddress")
                clean_mac = None
                if raw_mac:
                    mac_strip = str(raw_mac).replace(":", "").replace("-", "").replace(".", "").strip()
                    if len(mac_strip) == 12:
                        clean_mac = ":".join(mac_strip[i : i + 2] for i in range(0, 12, 2)).lower()
                    else:
                        clean_mac = str(raw_mac).lower()

                return {
                    "ip": ip,
                    "port": port,
                    "name": name,
                    "model": model,
                    "mac": clean_mac,
                    "raw": resp,
                }
            except TimeoutError:
                break
            except Exception as err:
                _LOGGER.debug("Error receiving UDP probe response from %s:%s: %s", ip, port, err)
                break
    finally:
        sock.close()
    return None


async def async_probe_udp_port(
    ip: str,
    timeout: float = 1.5,
    port: int = UDP_DISCOVERY_PORT,
    loop: asyncio.AbstractEventLoop | None = None,
) -> dict[str, Any] | None:
    """Non-blocking async wrapper around probe_udp_port."""
    active_loop = loop or asyncio.get_running_loop()
    return await active_loop.run_in_executor(None, probe_udp_port, ip, timeout, port)
