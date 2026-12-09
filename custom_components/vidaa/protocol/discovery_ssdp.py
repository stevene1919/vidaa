"""SSDP discovery parser for VIDAA Smart TVs."""

from __future__ import annotations

import sys
from collections.abc import Mapping
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any
from urllib.parse import urlparse

from ..const import BRAND_MAP, GENERIC_MANUFACTURERS
from ..tv.fingerprint import get_arp_mac

if TYPE_CHECKING:
    from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo


@dataclass
class DiscoveredTvInfo:
    """Discovered TV metadata from UPnP / SSDP or Zeroconf."""

    host: str
    title: str
    model: str
    manufacturer: str
    mac_address: str | None = None
    secondary_mac_address: str | None = None
    unique_id: str | None = None
    is_vidaa: bool = True
    brand: str = "his"


def parse_ssdp_discovery(
    discovery_info: SsdpServiceInfo | Mapping[str, Any] | Any,
) -> DiscoveredTvInfo | None:
    """Parses SSDP discovery info, validating VIDAA compatibility and extracting host, model, MAC, and friendly name."""
    from .discovery import normalize_brand_code

    upnp = getattr(discovery_info, "upnp", None) or {}
    model_desc = upnp.get("modelDescription") or ""
    friendly_name = upnp.get("friendlyName", "")
    manufacturer = upnp.get("manufacturer", "")

    mfg_lower = manufacturer.lower()
    fname_lower = friendly_name.lower()
    is_vidaa = (
        "vidaa_support" in model_desc
        or "transport_protocol" in model_desc
        or "brand=" in model_desc
        or "hisense" in mfg_lower
        or "vidaa" in fname_lower
        or "hisense" in fname_lower
        or (
            any(
                k in mfg_lower
                for k in (
                    "toshiba",
                    "loewe",
                    "tpv",
                    "sharp",
                    "philco",
                    "noblex",
                    "vestel",
                    "schneider",
                    "sansei",
                    "sinotec",
                    "brandt",
                    "metz",
                    "leica",
                )
            )
            and any(t in fname_lower for t in ("tv", "renderer", "media", "vidaa"))
        )
    )
    if not is_vidaa:
        return None

    ssdp_headers = getattr(discovery_info, "ssdp_headers", None) or {}
    host = ssdp_headers.get("_host") or getattr(discovery_info, "ssdp_location", None)
    if host and "://" in host:
        host = urlparse(host).hostname

    if not host:
        return None

    mac_wifi = None
    mac_ethernet = None
    mac_generic = None
    for line in model_desc.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            k, v = k.strip().lower(), v.strip()
            if not v:
                continue
            mac_clean = v.replace(":", "").replace("-", "").replace(".", "").strip()
            formatted_mac = (
                ":".join(mac_clean[i : i + 2] for i in range(0, 12, 2)).lower() if len(mac_clean) == 12 else v.lower()
            )
            if k == "macwifi":
                mac_wifi = formatted_mac
            elif k == "macethernet":
                mac_ethernet = formatted_mac
            elif k in ("mac", "network_device") and not mac_generic:
                mac_generic = formatted_mac

    disc_mod = sys.modules.get("custom_components.vidaa.protocol.discovery")
    fn_arp_mac: Any = getattr(disc_mod, "get_arp_mac", get_arp_mac)
    raw_arp = fn_arp_mac(host)
    arp_mac = raw_arp.lower() if raw_arp else None

    if arp_mac and arp_mac == mac_ethernet:
        mac_address = mac_ethernet
        secondary_mac = mac_wifi
    elif arp_mac and arp_mac == mac_wifi:
        mac_address = mac_wifi
        secondary_mac = mac_ethernet
    else:
        mac_address = mac_wifi or mac_ethernet or mac_generic or arp_mac
        secondary_mac = mac_ethernet if mac_address == mac_wifi else (mac_wifi if mac_address == mac_ethernet else None)

    if secondary_mac and secondary_mac == mac_address:
        secondary_mac = None

    detected_model = None
    for line in model_desc.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            k_s, v_s = k.strip().lower(), v.strip()
            if k_s == "model" and v_s:
                detected_model = v_s
                break

    raw_model_name = (upnp.get("modelName") or "").strip()
    model = (
        (raw_model_name if raw_model_name and raw_model_name != "Renderer" else None)
        or (upnp.get("modelNumber") or "").strip()
        or detected_model
        or "VIDAA TV"
    )
    udn = getattr(discovery_info, "ssdp_udn", None)
    unique_id = mac_address or udn

    manufacturer_clean = (manufacturer or "").strip()
    detected_brand_code: str | None = None
    for line in model_desc.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            k, v = k.strip().lower(), v.strip().lower()
            if k == "brand":
                detected_brand_code = normalize_brand_code(v)
                break

    if manufacturer_clean.lower() in GENERIC_MANUFACTURERS:
        manufacturer = BRAND_MAP.get(detected_brand_code or "", "Hisense") if detected_brand_code else "Hisense"
    elif not detected_brand_code:
        detected_brand_code = normalize_brand_code(manufacturer_clean)

    brand_code = detected_brand_code or "his"
    title = (
        friendly_name
        if friendly_name and friendly_name != "Renderer"
        else f"{BRAND_MAP.get(brand_code, 'Hisense')} TV ({host})"
    )

    return DiscoveredTvInfo(
        host=host,
        title=title,
        model=model,
        manufacturer=manufacturer or "Hisense",
        mac_address=mac_address,
        secondary_mac_address=secondary_mac,
        unique_id=unique_id,
        is_vidaa=True,
        brand=brand_code,
    )
