"""Device discovery and pre-pairing client lifecycle helpers for VIDAA config flow."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from typing import TYPE_CHECKING, Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac

from ..const import (
    BRAND_MAP,
    DEFAULT_BRAND,
    DOMAIN,
    GENERIC_MANUFACTURERS,
)
from ..protocol import normalize_brand_code
from ..tv.fingerprint import get_arp_mac

if TYPE_CHECKING:
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)


async def _default_resolve_mac(hass: HomeAssistant, ip_address: str | None) -> str | None:
    if not ip_address:
        return None
    with contextlib.suppress(Exception):
        raw_mac = await hass.async_add_executor_job(get_arp_mac, ip_address)
        if raw_mac:
            return format_mac(raw_mac)
    return None


async def async_discover_device_details(
    hass: HomeAssistant, client: VidaaClient | None, default_ip: str | None
) -> dict[str, str | None]:
    """Discovers friendly device name, model, manufacturer, and sw_version from UPnP/DLNA."""
    brand_initial = getattr(client, "brand", None) if client else None
    brand_display_init = BRAND_MAP.get(brand_initial, "Hisense") if brand_initial else "Hisense"
    title = f"{brand_display_init} TV ({default_ip})" if default_ip else f"{brand_display_init} TV"
    details: dict[str, Any] = {
        "title": title,
        "model": None,
        "manufacturer": None,
        "sw_version": None,
        "brand": None,
        "mac_address": None,
        "secondary_mac_address": None,
    }
    if not client:
        return details

    helpers_mod = sys.modules.get("custom_components.vidaa.flow.helpers")
    fn_resolve_mac: Any = getattr(helpers_mod, "async_resolve_mac", _default_resolve_mac)

    with contextlib.suppress(Exception):
        fp = await client.async_get_device_fingerprint(1.5)
        raw_wifi = fp.get("mac_wifi")
        raw_eth = fp.get("mac_ethernet")
        clean_wifi = format_mac(raw_wifi) if raw_wifi else None
        clean_eth = format_mac(raw_eth) if raw_eth else None
        if clean_wifi and clean_eth and clean_wifi != clean_eth:
            arp_mac = await fn_resolve_mac(hass, default_ip) if default_ip else None
            if arp_mac == clean_eth:
                details["mac_address"] = clean_eth
                details["secondary_mac_address"] = clean_wifi
            elif arp_mac == clean_wifi:
                details["mac_address"] = clean_wifi
                details["secondary_mac_address"] = clean_eth
            else:
                details["mac_address"] = clean_wifi
                details["secondary_mac_address"] = clean_eth
        elif clean_wifi or clean_eth:
            details["mac_address"] = clean_wifi or clean_eth

        discovered_name = fp.get("friendly_name") or fp.get("model_code")
        if discovered_name and discovered_name.strip() and discovered_name.strip() != "Renderer":
            details["title"] = discovered_name.strip()
        model_name = fp.get("model_name")
        candidate_model = (
            fp.get("model_code")
            or (model_name if isinstance(model_name, str) and model_name.strip() != "Renderer" else None)
            or fp.get("model_number")
            or fp.get("model")
        )
        if candidate_model:
            details["model"] = candidate_model.strip()
        if fp.get("manufacturer") or fp.get("brand"):
            raw_mfg = fp.get("manufacturer") or fp.get("brand")
            mfg_clean = (raw_mfg or "").strip()
            if mfg_clean.lower() in GENERIC_MANUFACTURERS or not mfg_clean:
                brand_val = fp.get("brand")
                if brand_val and brand_val.lower() in BRAND_MAP:
                    details["manufacturer"] = BRAND_MAP[brand_val.lower()]
                else:
                    details["manufacturer"] = brand_display_init
            else:
                details["manufacturer"] = BRAND_MAP.get(mfg_clean.lower(), mfg_clean)
        if fp.get("brand") or fp.get("manufacturer"):
            details["brand"] = normalize_brand_code(fp.get("brand") or fp.get("manufacturer"))
        if fp.get("firmware_version"):
            details["sw_version"] = fp.get("firmware_version")
        if not discovered_name or not discovered_name.strip() or discovered_name.strip() == "Renderer":
            brand_code = details["brand"] or getattr(client, "brand", None) or DEFAULT_BRAND
            brand_display = BRAND_MAP.get(brand_code, "Hisense")
            details["title"] = f"{brand_display} TV ({default_ip})" if default_ip else f"{brand_display} TV"

    return details


async def async_probe_device_capabilities(
    hass: HomeAssistant, client: VidaaClient | None, ip_address: str | None
) -> None:
    """Probe TV capabilities (picture/sound menus) to set intelligent default options."""
    if not client or not client.connected:
        return
    try:
        await client.async_get_picture_settings()
        await client.async_get_sound_settings()
        await asyncio.sleep(1.0)
    except Exception as e:
        _LOGGER.debug("[%s] Error during capability probe: %s", ip_address, e)


async def async_disconnect_existing_client(
    hass: HomeAssistant,
    ip_address: str | None,
    mac_address: str | None,
    entry_id: str | None = None,
) -> None:
    """Disconnect any running client for this IP/MAC to avoid MQTT session collision during pairing.

    ``entry_id`` restricts the disconnect to a single entry (the one being
    re-paired); when omitted, any matching client is disconnected.
    """
    entries = (
        hass.config_entries.async_entries(DOMAIN)
        if hasattr(getattr(hass, "config_entries", None), "async_entries")
        else []
    )
    for entry in entries:
        if entry_id is not None and entry.entry_id != entry_id:
            continue
        runtime_data = getattr(entry, "runtime_data", None)
        client = getattr(runtime_data, "client", runtime_data) if runtime_data else None
        if client and (
            getattr(client, "ip", None) == ip_address or (mac_address and getattr(client, "mac", None) == mac_address)
        ):
            _LOGGER.debug("Disconnecting existing running client for %s during pairing flow", ip_address)
            with contextlib.suppress(Exception):
                await client.async_disconnect()

    if hasattr(hass, "data") and isinstance(hass.data, dict) and DOMAIN in hass.data:
        for current_entry_id, entry_data in list(hass.data.get(DOMAIN, {}).items()):
            if entry_id is not None and current_entry_id != entry_id:
                continue
            client = entry_data.get("client") if isinstance(entry_data, dict) else entry_data
            if client and (
                getattr(client, "ip", None) == ip_address
                or (mac_address and getattr(client, "mac", None) == mac_address)
            ):
                _LOGGER.debug("Disconnecting existing running client for %s during pairing flow", ip_address)
                with contextlib.suppress(Exception):
                    await client.async_disconnect()
