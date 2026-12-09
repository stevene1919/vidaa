"""Helper functions and schema definitions for VIDAA config flow."""

from __future__ import annotations

import contextlib
import ipaddress
from typing import TYPE_CHECKING, Any

import voluptuous as vol
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import format_mac

from .. import protocol
from ..const import (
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
)
from ..protocol import extract_and_install_certs, resolve_certificates
from ..tv.fingerprint import get_arp_mac
from .cert_upload import (
    UploadedCertProcessingError,
    async_process_uploaded_cert_file,
    process_uploaded_file,
)
from .device_discovery import (
    async_disconnect_existing_client,
    async_discover_device_details,
    async_probe_device_capabilities,
)

if TYPE_CHECKING:
    from ..client import VidaaClient

__all__ = [
    "UploadedCertProcessingError",
    "async_disconnect_existing_client",
    "async_discover_device_details",
    "async_probe_device_capabilities",
    "async_process_uploaded_cert_file",
    "async_resolve_mac",
    "build_entry_options",
    "build_options_schema",
    "collect_client_auth_data",
    "extract_and_install_certs",
    "normalize_ip_address",
    "process_uploaded_file",
    "resolve_ssl_certs",
    "unwrap_section_data",
]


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
