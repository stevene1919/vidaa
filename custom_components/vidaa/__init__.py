"""VIDAA Smart TV custom component integration."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .mqtt import VidaaMqttBridge

try:
    from homeassistant import config_entries
    from homeassistant.components import persistent_notification
    from homeassistant.config_entries import ConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
    from homeassistant.helpers import (
        config_validation as cv,
        device_registry as dr,
        entity_registry as er,
        issue_registry as ir,
    )
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    from homeassistant.helpers.event import async_track_time_interval
    from homeassistant.helpers.trigger import PluggableAction

    _HAS_HA = True
except ImportError:
    _HAS_HA = False
    config_entries = None  # type: ignore[assignment]
    ConfigEntry = Any  # type: ignore[misc,assignment]
    HomeAssistant = Any  # type: ignore[misc,assignment]
    ConfigEntryAuthFailed = Exception  # type: ignore[misc,assignment]
    ConfigEntryNotReady = Exception  # type: ignore[misc,assignment]
    PluggableAction = Any  # type: ignore[misc,assignment]

from .artwork import ArtworkReachabilityTracker, register_artwork_reachability_probe
from .client import VidaaClient
from .const import (
    CONF_ENABLE_APP_ICONS,
    CONF_ENABLE_MQTT,
    CONF_ENABLE_PICTURE_CONTROLS,
    CONF_ENABLE_SOUND_CONTROLS,
    DEFAULT_ENABLE_APP_ICONS,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_ENABLE_PICTURE_CONTROLS,
    DEFAULT_ENABLE_SOUND_CONTROLS,
    DOMAIN,
    LEGACY_DOMAIN,
)
from .lifecycle import (
    DEFAULT_CLOCK_SYNC_INTERVAL,
    async_sync_certificate_repair_issue,
    prune_retired_entities,
    register_clock_sync_hooks,
    register_device_info_enrichment,
    register_device_trigger_hooks,
    sync_hostname_repair_issue,
)
from .migration import (
    _async_check_and_manage_legacy_repair,
    _check_and_manage_legacy_repair,
    async_migrate_entry,
)
from .protocol import resolve_ca_certificate, resolve_certificates
from .services import async_setup_services
from .setup_helpers import async_build_entry_client, register_client_auth_callbacks, update_entry_tokens

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[str] = [
    "media_player",
    "remote",
    "sensor",
    "binary_sensor",
    "button",
    "switch",
    "select",
    "number",
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN) if _HAS_HA else None

__all__ = [
    "CONFIG_SCHEMA",
    "DEFAULT_CLOCK_SYNC_INTERVAL",
    "DOMAIN",
    "PLATFORMS",
    "HisenseVidaaConfigEntry",
    "HisenseVidaaData",
    "VidaaConfigEntry",
    "VidaaData",
    "_async_check_and_manage_legacy_repair",
    "_check_and_manage_legacy_repair",
    "async_migrate_entry",
    "async_remove_config_entry_device",
    "async_remove_entry",
    "async_setup",
    "async_setup_entry",
    "async_track_time_interval",
    "async_unload_entry",
    "dr",
    "er",
    "ir",
    "update_listener",
]


@dataclass
class VidaaData:
    """Runtime data for VIDAA Smart TV integration."""

    client: VidaaClient
    platforms: list[str]
    options: dict[str, Any]
    turn_on: PluggableAction | None = None
    artwork_tracker: ArtworkReachabilityTracker | None = None
    mqtt_bridge: VidaaMqttBridge | None = None


HisenseVidaaData = VidaaData

type VidaaConfigEntry = ConfigEntry[VidaaData]
type HisenseVidaaConfigEntry = VidaaConfigEntry


async def async_setup(hass: HomeAssistant, config: dict[str, Any]) -> bool:
    """Set up the VIDAA Smart TV integration services."""
    await async_setup_services(hass)
    await _async_check_and_manage_legacy_repair(hass)

    if hasattr(hass, "config_entries") and hasattr(hass.config_entries, "async_entries"):
        for legacy_entry in hass.config_entries.async_entries(LEGACY_DOMAIN):
            _LOGGER.info(
                "Found legacy %s config entry '%s'; migrating to %s", LEGACY_DOMAIN, legacy_entry.title, DOMAIN
            )
            await async_migrate_entry(hass, legacy_entry)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: VidaaConfigEntry) -> bool:
    """Set up VIDAA Smart TV from a config entry."""
    await _async_check_and_manage_legacy_repair(hass)

    version = getattr(entry, "version", None)
    minor_version = getattr(entry, "minor_version", 1)
    if isinstance(version, int) and (version < 2 or (version == 2 and minor_version < 3)):
        await async_migrate_entry(hass, entry)

    sync_hostname_repair_issue(hass, entry)
    client, use_ssl, auth_profile = await async_build_entry_client(
        hass,
        entry,
        client_cls=VidaaClient,
        session=async_get_clientsession(hass),
        resolve_certificates_fn=resolve_certificates,
        resolve_ca_certificate_fn=resolve_ca_certificate,
    )

    await async_sync_certificate_repair_issue(hass, entry, client, use_ssl=use_ssl, auth_profile=auth_profile)
    register_client_auth_callbacks(hass, entry, client, ir)

    if not client.access_token or not client.client_id or not client.username:
        _LOGGER.warning("[%s] Missing credentials or authentication tokens; starting reauthentication", client.ip)
        client.auth_failed = True
        ir.async_delete_issue(hass, DOMAIN, f"auth_token_invalidated_{entry.entry_id}")
        raise ConfigEntryAuthFailed(
            "Missing credentials or authentication tokens; reauthentication required.",
            translation_domain=DOMAIN,
            translation_key="missing_credentials",
        )
    if await client.async_check_and_refresh_token():
        update_entry_tokens(hass, entry, client)

    platforms_to_setup = [p for p in PLATFORMS if p != "number"]
    enable_picture = entry.options.get(CONF_ENABLE_PICTURE_CONTROLS, DEFAULT_ENABLE_PICTURE_CONTROLS)
    enable_sound = entry.options.get(CONF_ENABLE_SOUND_CONTROLS, DEFAULT_ENABLE_SOUND_CONTROLS)
    prune_retired_entities(
        hass,
        entry,
        enable_picture_controls=enable_picture,
        enable_sound_controls=enable_sound,
    )
    if enable_picture or enable_sound:
        platforms_to_setup.append("number")

    try:
        await client.async_connect_and_run()
    except (ConfigEntryAuthFailed, ConfigEntryNotReady):
        raise
    except Exception as err:
        raise ConfigEntryNotReady(
            f"Cannot connect to VIDAA TV at {client.ip}: {err}",
            translation_domain=DOMAIN,
            translation_key="cannot_connect",
            translation_placeholders={"ip": str(client.ip), "error": str(err)},
        ) from err

    mqtt_bridge: VidaaMqttBridge | None = None
    bridge_started = False
    try:
        artwork_tracker = ArtworkReachabilityTracker(
            enabled=entry.options.get(CONF_ENABLE_APP_ICONS, DEFAULT_ENABLE_APP_ICONS)
        )

        if entry.options.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT):
            from .mqtt import VidaaMqttBridge as _VidaaMqttBridge

            mqtt_bridge = _VidaaMqttBridge(hass, entry, client)

        entry.runtime_data = VidaaData(
            client=client,
            platforms=platforms_to_setup,
            options=dict(entry.options),
            turn_on=PluggableAction(),
            artwork_tracker=artwork_tracker,
            mqtt_bridge=mqtt_bridge,
        )

        await hass.config_entries.async_forward_entry_setups(entry, platforms_to_setup)
        if not hasattr(config_entries, "OptionsFlowWithReload"):
            entry.async_on_unload(entry.add_update_listener(update_listener))

        register_clock_sync_hooks(hass, entry, client, track_time_interval=async_track_time_interval)
        register_device_info_enrichment(hass, entry, client)
        register_device_trigger_hooks(hass, entry, client)
        register_artwork_reachability_probe(hass, entry, client, artwork_tracker)

        if mqtt_bridge is not None:
            bridge_started = True
            await mqtt_bridge.async_start()
    except BaseException:
        if mqtt_bridge is not None and bridge_started:
            with contextlib.suppress(Exception):
                await mqtt_bridge.async_stop()
        disconnect_fn = getattr(client, "async_disconnect", None)
        if callable(disconnect_fn):
            with contextlib.suppress(Exception):
                disconnect_res: Any = disconnect_fn()
                if asyncio.iscoroutine(disconnect_res) or isinstance(disconnect_res, asyncio.Future):
                    await disconnect_res
        raise

    return True


async def async_remove_config_entry_device(
    hass: HomeAssistant, config_entry: VidaaConfigEntry, device_entry: Any
) -> bool:
    """Allow removing a device only if it is no longer the active device for this entry."""
    raw_identifiers = getattr(device_entry, "identifiers", None)
    identifiers = set(raw_identifiers) if isinstance(raw_identifiers, (set, list, tuple, frozenset)) else set()
    active_identifiers = {(DOMAIN, config_entry.entry_id), (LEGACY_DOMAIN, config_entry.entry_id)}
    return not bool(active_identifiers & identifiers)


async def async_remove_entry(hass: HomeAssistant, entry: VidaaConfigEntry) -> None:
    """Clean up persistent Repairs issues belonging to a removed entry."""
    ir.async_delete_issue(hass, DOMAIN, f"certificate_missing_{entry.entry_id}")
    ir.async_delete_issue(hass, DOMAIN, f"auth_token_invalidated_{entry.entry_id}")
    persistent_notification.async_dismiss(hass, f"vidaa_reauth_{entry.entry_id}")


async def update_listener(hass: HomeAssistant, entry: VidaaConfigEntry) -> None:
    """Handle options update."""
    runtime_data = getattr(entry, "runtime_data", None)
    if runtime_data and runtime_data.options == dict(entry.options):
        return
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: VidaaConfigEntry) -> bool:
    """Unload a config entry."""
    runtime_data = getattr(entry, "runtime_data", None)
    platforms = runtime_data.platforms if runtime_data else PLATFORMS
    client = runtime_data.client if runtime_data else None
    mqtt_bridge = getattr(runtime_data, "mqtt_bridge", None) if runtime_data else None

    if mqtt_bridge is not None:
        await mqtt_bridge.async_stop()

    unload_ok = await hass.config_entries.async_unload_platforms(entry, platforms)
    if unload_ok and client:
        await client.async_disconnect()
    return unload_ok
