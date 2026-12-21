"""Post-setup lifecycle helpers for VIDAA Smart TV (TLS/repair checks, pruning, clock sync, enrichment)."""

from __future__ import annotations

import contextlib
import ipaddress
import logging
import os
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

try:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir
    from homeassistant.helpers.event import async_track_time_interval
except ImportError:  # pragma: no cover - non-HA unit test fallback
    HomeAssistant = Any  # type: ignore[misc,assignment]
    dr = Any  # type: ignore[assignment]
    er = Any  # type: ignore[assignment]
    ir = Any  # type: ignore[assignment]
    async_track_time_interval = Any  # type: ignore[assignment]

from .const import (
    CONF_CERTFILE,
    CONF_IP_ADDRESS,
    CONF_KEYFILE,
    CONF_MAC_ADDRESS,
    DOMAIN,
    LEGACY_DOMAIN,
)
from .lifecycle_hooks import (
    DEFAULT_CLOCK_SYNC_INTERVAL,
    register_clock_sync_hooks,
    register_device_info_enrichment,
)
from .triggers.device_events import register_device_trigger_hooks

if TYPE_CHECKING:
    from . import VidaaConfigEntry
    from .client import VidaaClient

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "DEFAULT_CLOCK_SYNC_INTERVAL",
    "async_ensure_entry_mac",
    "async_resolve_entry_tls",
    "async_sync_certificate_repair_issue",
    "prune_retired_entities",
    "register_clock_sync_hooks",
    "register_device_info_enrichment",
    "register_device_trigger_hooks",
    "sync_hostname_repair_issue",
]


async def async_ensure_entry_mac(hass: HomeAssistant, entry: VidaaConfigEntry) -> str | None:
    """Return the entry MAC address, resolving via ARP and persisting if missing."""
    data = entry.data
    mac = data.get(CONF_MAC_ADDRESS)
    if isinstance(mac, str) and mac:
        return mac
    with contextlib.suppress(Exception):
        from .protocol.network_utils import get_arp_mac

        raw_mac = await hass.async_add_executor_job(get_arp_mac, data[CONF_IP_ADDRESS])
        if raw_mac:
            mac = dr.format_mac(raw_mac)
            new_unique_id: str | None = entry.unique_id or mac
            if (
                not entry.unique_id
                and hasattr(hass, "config_entries")
                and hasattr(hass.config_entries, "async_entries")
            ):
                for other in hass.config_entries.async_entries(DOMAIN):
                    if other.entry_id != entry.entry_id and getattr(other, "unique_id", None) == mac:
                        _LOGGER.warning(
                            "[%s] Resolved MAC %s already belongs to entry '%s'; keeping existing unique_id",
                            data.get(CONF_IP_ADDRESS),
                            mac,
                            other.title,
                        )
                        new_unique_id = entry.unique_id
                        break
            hass.config_entries.async_update_entry(
                entry,
                data={**entry.data, CONF_MAC_ADDRESS: mac},
                unique_id=new_unique_id,
            )
    return mac


async def async_resolve_entry_tls(
    hass: HomeAssistant,
    entry: VidaaConfigEntry,
    auth_profile: str,
    use_ssl: bool,
    *,
    resolve_certificates_fn: Callable[..., tuple[str | None, str | None]],
    resolve_ca_certificate_fn: Callable[..., str | None],
) -> tuple[bool, str | None, str | None, str | None]:
    """Resolve client TLS certificates, private key, and CA certificate off the event loop."""
    certfile = entry.options.get(CONF_CERTFILE, entry.data.get(CONF_CERTFILE))
    keyfile = entry.options.get(CONF_KEYFILE, entry.data.get(CONF_KEYFILE))
    if auth_profile in ("legacy", "static") and not use_ssl:
        use_ssl = True

    ca_cert = None
    if use_ssl and auth_profile not in ("legacy", "static"):
        raw_config_dir = getattr(getattr(hass, "config", None), "config_dir", None)
        config_dir = os.fspath(raw_config_dir) if isinstance(raw_config_dir, (str, os.PathLike)) else None
        certfile, keyfile = await hass.async_add_executor_job(
            resolve_certificates_fn, auth_profile, certfile, keyfile, None, config_dir
        )
        ca_cert = await hass.async_add_executor_job(resolve_ca_certificate_fn, None, None, config_dir)
    elif auth_profile in ("legacy", "static"):

        def _check_legacy_files(c: str | None, k: str | None) -> tuple[str | None, str | None]:
            return (c if (c and os.path.isfile(c)) else None, k if (k and os.path.isfile(k)) else None)

        certfile, keyfile = await hass.async_add_executor_job(_check_legacy_files, certfile, keyfile)

    return use_ssl, certfile, keyfile, ca_cert


async def async_sync_certificate_repair_issue(
    hass: HomeAssistant,
    entry: VidaaConfigEntry,
    client: VidaaClient,
    *,
    use_ssl: bool,
    auth_profile: str,
) -> None:
    """Create or clear the missing-certificate repair issue off the event loop."""
    is_legacy_static = auth_profile in ("legacy", "static")
    certs_valid = (
        await hass.async_add_executor_job(
            lambda: bool(
                client.certfile
                and client.keyfile
                and os.path.isfile(client.certfile)
                and os.path.isfile(client.keyfile)
            )
        )
        if (use_ssl and not is_legacy_static)
        else True
    )

    issue_id = f"certificate_missing_{entry.entry_id}"
    if use_ssl and not is_legacy_static and not certs_valid:
        ip_addr = str(entry.data.get(CONF_IP_ADDRESS, ""))
        tv_name = str(entry.title or ip_addr or "VIDAA TV")
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=True,
            is_persistent=True,
            severity=ir.IssueSeverity.ERROR,
            translation_key="certificate_missing",
            translation_placeholders={"name": tv_name, "ip_address": ip_addr},
            data={"entry_id": entry.entry_id},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


def sync_hostname_repair_issue(hass: HomeAssistant, entry: VidaaConfigEntry) -> None:
    """Log a warning and raise/clear a repair issue when CONF_IP_ADDRESS is not an IP literal."""
    raw_host = str(entry.data.get(CONF_IP_ADDRESS, "")).strip()
    issue_id = f"hostname_not_supported_{entry.entry_id}"
    is_valid_ip = False
    if raw_host:
        with contextlib.suppress(ValueError):
            ipaddress.ip_address(raw_host)
            is_valid_ip = True

    if raw_host and not is_valid_ip:
        _LOGGER.warning(
            "[%s] Configured host '%s' is not an IP address. DNS hostnames are unsupported and may break "
            "MAC resolution, Wake-on-LAN, and discovery; please update to an IP address via Reconfigure.",
            raw_host,
            raw_host,
        )
        tv_name = str(entry.title or raw_host or "VIDAA TV")
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            is_persistent=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="hostname_not_supported",
            translation_placeholders={"name": tv_name, "ip_address": raw_host},
        )
    else:
        ir.async_delete_issue(hass, DOMAIN, issue_id)


def _remove_legacy_entity_if_present(entity_reg: Any, platform: str, unique_id: str) -> None:
    """Remove an obsolete entity across current and legacy domains if registered."""
    for domain in (DOMAIN, LEGACY_DOMAIN):
        if entity_id := entity_reg.async_get_entity_id(platform, domain, unique_id):
            entity_reg.async_remove(entity_id)


def prune_retired_entities(
    hass: HomeAssistant,
    entry: VidaaConfigEntry,
    *,
    enable_picture_controls: bool,
    enable_sound_controls: bool = True,
) -> None:
    """Remove retired or disabled entity registry entries for a config entry."""
    entity_reg = er.async_get(hass)

    for suffix in ("brand_profile", "auth_profile"):
        _remove_legacy_entity_if_present(entity_reg, "sensor", f"{entry.entry_id}_{suffix}")

    if not enable_picture_controls:
        for suffix in ("backlight", "brightness", "contrast", "color", "sharpness"):
            _remove_legacy_entity_if_present(entity_reg, "number", f"{entry.entry_id}_{suffix}")

    if not enable_sound_controls:
        for suffix in ("bass", "treble"):
            _remove_legacy_entity_if_present(entity_reg, "number", f"{entry.entry_id}_{suffix}")

    _remove_legacy_entity_if_present(entity_reg, "notify", f"{entry.entry_id}_notify")
    _remove_legacy_entity_if_present(entity_reg, "select", f"{entry.entry_id}_audio_output_select")
