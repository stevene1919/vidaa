"""Helper functions and schema definitions for VIDAA config flow."""

from __future__ import annotations

import asyncio
import contextlib
import ipaddress
import logging
import sys
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac

try:
    from homeassistant.components.file_upload import process_uploaded_file
except ImportError:
    from collections.abc import Iterator
    from contextlib import contextmanager

    @contextmanager
    def process_uploaded_file(hass: Any, file_id: str) -> Iterator[Path]:
        yield Path(file_id)


from .. import protocol
from ..const import (
    BRAND_MAP,
    CONF_ACCESS_TOKEN,
    CONF_ACCESS_TOKEN_DURATION,
    CONF_ACCESS_TOKEN_TIME,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CERTFILE,
    CONF_CLIENT_ID,
    CONF_ENABLE_AUDIO_ONLY,
    CONF_ENABLE_MEDIA_CONTROLS,
    CONF_ENABLE_PICTURE_CONTROLS,
    CONF_ENABLE_SOUND_CONTROLS,
    CONF_ENABLE_WOL,
    CONF_INCLUDE_APPS_IN_SOURCES,
    CONF_IP_ADDRESS,
    CONF_KEYFILE,
    CONF_MAC_ADDRESS,
    CONF_MANUFACTURER,
    CONF_MODEL,
    CONF_PASSWORD,
    CONF_REFRESH_TOKEN,
    CONF_REFRESH_TOKEN_DURATION,
    CONF_REFRESH_TOKEN_TIME,
    CONF_SECONDARY_MAC_ADDRESS,
    CONF_SW_VERSION,
    CONF_USE_SSL,
    CONF_USERNAME,
    DEFAULT_BRAND,
    DEFAULT_ENABLE_AUDIO_ONLY,
    DEFAULT_ENABLE_MEDIA_CONTROLS,
    DEFAULT_ENABLE_WOL,
    DEFAULT_INCLUDE_APPS_IN_SOURCES,
    DEFAULT_USE_SSL,
    DOMAIN,
    GENERIC_MANUFACTURERS,
)
from ..protocol import (
    detect_brand_from_cert_paths,
    extract_and_install_certs,
    normalize_brand_code,
    resolve_certificates,
)
from ..tv.fingerprint import get_arp_mac
from .isolation import sanitize_cert_scope

if TYPE_CHECKING:
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)


class UploadedCertProcessingError(Exception):
    """Exception raised when processing an uploaded certificate file fails with an error translation key."""

    def __init__(self, error_key: str, message: str | None = None) -> None:
        super().__init__(message or error_key)
        self.error_key = error_key


async def async_process_uploaded_cert_file(
    hass: HomeAssistant,
    uploaded_file_id: str,
    *,
    scope: str | None = None,
) -> tuple[str, str, str | None]:
    """Process an uploaded certificate bundle/archive and extract client certificates.

    Returns:
        (cert_path, key_path, brand_hint)

    Raises:
        UploadedCertProcessingError: if file extraction or decryption fails.
    """
    base_dir = (
        Path(hass.config.path(".storage", "vidaa", "certs"))
        if hasattr(hass, "config") and hasattr(hass.config, "path")
        else Path("/config/.storage/vidaa/certs")
    )
    safe_scope = sanitize_cert_scope(scope)
    storage_dir = base_dir / safe_scope if safe_scope else base_dir

    def _extract() -> tuple[str, str, str | None]:
        fn_process = getattr(
            sys.modules.get("custom_components.vidaa.repairs"), "process_uploaded_file", process_uploaded_file
        )
        fn_extract = getattr(
            sys.modules.get("custom_components.vidaa.repairs"), "extract_and_install_certs", extract_and_install_certs
        )
        with fn_process(hass, uploaded_file_id) as uploaded_path:
            cert_p, key_p = fn_extract(uploaded_path, storage_dir)
            hint = detect_brand_from_cert_paths(cert_p, key_p, str(uploaded_path), uploaded_file_id)
            return cert_p, key_p, hint

    try:
        if hasattr(hass, "async_add_executor_job") and callable(hass.async_add_executor_job):
            res: Any = hass.async_add_executor_job(_extract)
            if asyncio.iscoroutine(res) or isinstance(res, asyncio.Future):
                return cast(tuple[str, str, str | None], await res)
            # If hass is a MagicMock whose async_add_executor_job returns a MagicMock
            # that is not awaitable and not a tuple, fall back to executing _extract()
            if isinstance(res, tuple):
                return res
        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _extract)
    except ValueError as ex:
        _LOGGER.warning("Failed to extract certificates from upload: %s", ex)
        err_msg = str(ex).lower()
        if "size limit" in err_msg or "exceeds maximum" in err_msg:
            raise UploadedCertProcessingError("file_too_large", str(ex)) from ex
        if "decrypt" in err_msg:
            raise UploadedCertProcessingError("p12_decrypt_failed", str(ex)) from ex
        if (
            "both a certificate and" in err_msg
            or "both a client certificate and" in err_msg
            or "malformed" in err_msg
            or "failed parsing" in err_msg
            or "does not match" in err_msg
        ):
            raise UploadedCertProcessingError("invalid_pem_bundle", str(ex)) from ex
        if "no vidaa pkcs#12" in err_msg:
            raise UploadedCertProcessingError("no_p12_found", str(ex)) from ex
        raise UploadedCertProcessingError("invalid_cert_archive", str(ex)) from ex
    except Exception as ex:
        _LOGGER.warning("Unexpected error during certificate extraction: %s", ex)
        raise UploadedCertProcessingError("invalid_cert_archive", str(ex)) from ex


def unwrap_section_data(user_input: dict[str, Any] | None) -> dict[str, Any]:
    """Unwrap nested data_entry_flow.section input while preserving flat fallback keys."""
    if not user_input:
        return {}
    res = dict(user_input)
    for k, v in list(res.items()):
        if isinstance(v, dict):
            # Promote section child fields if not already explicitly provided at root
            for child_k, child_v in v.items():
                if child_k not in res or res[child_k] is None:
                    res[child_k] = child_v
            # Remove the nested section container so it does not leak into config/options entries
            res.pop(k, None)
    return res


def build_options_schema(picture_supported: bool, sound_supported: bool) -> vol.Schema:
    """Build the configuration options schema for initial setup and options flow."""
    return vol.Schema(
        {
            vol.Optional(CONF_ENABLE_WOL, default=DEFAULT_ENABLE_WOL): bool,
            vol.Optional(CONF_INCLUDE_APPS_IN_SOURCES, default=DEFAULT_INCLUDE_APPS_IN_SOURCES): bool,
            vol.Optional(CONF_ENABLE_MEDIA_CONTROLS, default=DEFAULT_ENABLE_MEDIA_CONTROLS): bool,
            vol.Optional(CONF_ENABLE_PICTURE_CONTROLS, default=picture_supported): bool,
            vol.Optional(CONF_ENABLE_SOUND_CONTROLS, default=sound_supported): bool,
            vol.Optional(CONF_ENABLE_AUDIO_ONLY, default=DEFAULT_ENABLE_AUDIO_ONLY): bool,
        }
    )


def build_entry_options(user_input: dict[str, Any], picture_supported: bool, sound_supported: bool) -> dict[str, Any]:
    """Map user input to config entry options dictionary."""
    return {
        CONF_ENABLE_WOL: user_input.get(CONF_ENABLE_WOL, DEFAULT_ENABLE_WOL),
        CONF_INCLUDE_APPS_IN_SOURCES: user_input.get(CONF_INCLUDE_APPS_IN_SOURCES, DEFAULT_INCLUDE_APPS_IN_SOURCES),
        CONF_ENABLE_MEDIA_CONTROLS: user_input.get(CONF_ENABLE_MEDIA_CONTROLS, DEFAULT_ENABLE_MEDIA_CONTROLS),
        CONF_ENABLE_PICTURE_CONTROLS: user_input.get(CONF_ENABLE_PICTURE_CONTROLS, picture_supported),
        CONF_ENABLE_SOUND_CONTROLS: user_input.get(CONF_ENABLE_SOUND_CONTROLS, sound_supported),
        CONF_ENABLE_AUDIO_ONLY: user_input.get(CONF_ENABLE_AUDIO_ONLY, DEFAULT_ENABLE_AUDIO_ONLY),
    }


def resolve_ssl_certs(
    auth_profile: str,
    config_dir: str | None = None,
) -> tuple[bool, str | None, str | None, bool]:
    """Resolves certificates from disk or profile.

    Returns: (success, certfile, keyfile, use_ssl)
    """
    if auth_profile in ("legacy", "static"):
        return True, None, None, True

    resolved_cert, resolved_key = resolve_certificates(auth_profile, config_dir=config_dir)
    if protocol.check_certs_exist(resolved_cert, resolved_key):
        return True, resolved_cert, resolved_key, True

    return False, None, None, DEFAULT_USE_SSL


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

    with contextlib.suppress(Exception):
        fp = await client.async_get_device_fingerprint(1.5)
        raw_wifi = fp.get("mac_wifi")
        raw_eth = fp.get("mac_ethernet")
        clean_wifi = format_mac(raw_wifi) if raw_wifi else None
        clean_eth = format_mac(raw_eth) if raw_eth else None
        if clean_wifi and clean_eth and clean_wifi != clean_eth:
            arp_mac = await async_resolve_mac(hass, default_ip) if default_ip else None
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


def normalize_ip_address(value: Any) -> str | None:
    """Validate and normalize an IPv4 or IPv6 literal, rejecting DNS hostnames."""
    if not isinstance(value, str):
        return None
    stripped = value.strip()
    if not stripped:
        return None
    try:
        return str(ipaddress.ip_address(stripped))
    except ValueError:
        return None


async def async_resolve_mac(hass: HomeAssistant, ip_address: str | None) -> str | None:
    """Resolves and formats the MAC address for a given IP using ARP."""
    if not ip_address:
        return None
    with contextlib.suppress(Exception):
        raw_mac = await hass.async_add_executor_job(get_arp_mac, ip_address)
        if raw_mac:
            return format_mac(raw_mac)
    return None


def collect_client_auth_data(
    ip_address: str | None,
    auth_profile: str,
    use_ssl: bool,
    mac_address: str | None = None,
    client: VidaaClient | None = None,
    certfile: str | None = None,
    keyfile: str | None = None,
    model: str | None = None,
    manufacturer: str | None = None,
    sw_version: str | None = None,
    brand: str | None = None,
    brand_profile: str | None = None,
    secondary_mac_address: str | None = None,
) -> dict[str, Any]:
    """Collect authentication credentials and device attributes dictionary for config entry data."""
    data: dict[str, Any] = {
        CONF_IP_ADDRESS: ip_address,
        CONF_AUTH_PROFILE: auth_profile,
        CONF_USE_SSL: use_ssl,
    }
    if mac_address:
        data[CONF_MAC_ADDRESS] = mac_address
    if secondary_mac_address:
        data[CONF_SECONDARY_MAC_ADDRESS] = secondary_mac_address
    if client:
        data.update(
            {
                CONF_CLIENT_ID: client.client_id,
                CONF_USERNAME: client.username,
                CONF_PASSWORD: client.password,
                CONF_ACCESS_TOKEN: client.access_token,
                CONF_ACCESS_TOKEN_TIME: client.access_token_time,
                CONF_ACCESS_TOKEN_DURATION: client.access_token_duration,
                CONF_REFRESH_TOKEN: client.refresh_token,
                CONF_REFRESH_TOKEN_TIME: client.refresh_token_time,
                CONF_REFRESH_TOKEN_DURATION: client.refresh_token_duration,
            }
        )
    data.update(
        {
            k: v
            for k, v in (
                (CONF_CERTFILE, certfile),
                (CONF_KEYFILE, keyfile),
                (CONF_MODEL, model),
                (CONF_MANUFACTURER, manufacturer),
                (CONF_SW_VERSION, sw_version),
            )
            if v
        }
    )
    resolved_brand = (
        (brand if brand and brand != "auto" else None)
        or (client.brand if client and client.brand != "auto" else None)
        or DEFAULT_BRAND
    )
    data[CONF_BRAND] = resolved_brand
    data["brand_profile"] = brand_profile or (brand if brand == "auto" else resolved_brand)
    return data
