"""Post-setup clock sync and device info enrichment hooks for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import logging
import sys
from datetime import timedelta
from typing import TYPE_CHECKING, Any

try:
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers import device_registry as dr
    from homeassistant.helpers.event import async_track_time_interval
except ImportError:  # pragma: no cover - non-HA unit test fallback
    HomeAssistant = Any  # type: ignore[misc,assignment]
    dr = Any  # type: ignore[assignment]
    async_track_time_interval = Any  # type: ignore[assignment]

from .const import (
    CONF_MAC_ADDRESS,
    CONF_MANUFACTURER,
    CONF_MODEL,
    CONF_SECONDARY_MAC_ADDRESS,
    CONF_SW_VERSION,
    DOMAIN,
)

if TYPE_CHECKING:
    from . import VidaaConfigEntry
    from .client import VidaaClient

_LOGGER = logging.getLogger(__name__)

DEFAULT_CLOCK_SYNC_INTERVAL = timedelta(hours=2)

__all__ = [
    "DEFAULT_CLOCK_SYNC_INTERVAL",
    "register_clock_sync_hooks",
    "register_device_info_enrichment",
]


def _active_dr() -> Any:
    lifecycle_mod = sys.modules.get("custom_components.vidaa.lifecycle")
    return getattr(lifecycle_mod, "dr", dr)


def register_clock_sync_hooks(
    hass: HomeAssistant,
    entry: VidaaConfigEntry,
    client: VidaaClient,
    *,
    track_time_interval: Any = None,
) -> None:
    """Attach periodic and wake-transition UPnP clock synchronization callbacks."""

    async def _async_sync_tv_clock(_now: Any = None) -> None:
        if not client.connected or not client.is_on:
            return
        try:
            await client.async_sync_clock(2.0)
        except Exception as err:
            _LOGGER.debug("[%s] Periodic clock sync failed: %s", client.ip, err)

    tracker = track_time_interval or async_track_time_interval
    entry.async_on_unload(tracker(hass, _async_sync_tv_clock, DEFAULT_CLOCK_SYNC_INTERVAL))

    last_power_state = [client.is_on]
    wake_tasks: set[asyncio.Future[Any]] = set()

    def _on_state_change(_state: dict[str, Any]) -> None:
        was_on = last_power_state[0]
        now_on = client.is_on
        last_power_state[0] = now_on
        if not was_on and now_on:
            task = hass.async_create_background_task(
                _async_sync_tv_clock(),
                f"vidaa_wake_clock_sync_{entry.entry_id}",
            )
            if isinstance(task, asyncio.Future):
                wake_tasks.add(task)
                task.add_done_callback(wake_tasks.discard)

    def _cancel_wake_tasks() -> None:
        for task in list(wake_tasks):
            if not task.done():
                task.cancel()
        wake_tasks.clear()

    client.register_state_callback(_on_state_change)
    entry.async_on_unload(lambda: client.unregister_state_callback(_on_state_change))
    entry.async_on_unload(_cancel_wake_tasks)


def register_device_info_enrichment(hass: HomeAssistant, entry: VidaaConfigEntry, client: VidaaClient) -> None:
    """Attach live MQTT device registry and dual-MAC config entry enrichment callback."""

    def _on_device_info_update(_data: dict[str, Any]) -> None:
        try:
            active_dr = _active_dr()
            dev_reg = active_dr.async_get(hass)
            device = None
            if hasattr(dev_reg, "async_get_device_by_identifier"):
                device = dev_reg.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
            if not device and hasattr(dev_reg, "async_get_device"):
                device = dev_reg.async_get_device(identifiers={(DOMAIN, entry.entry_id)})
            if not device:
                return

            updates: dict[str, Any] = {}
            if client.model_name and client.model_name != device.model:
                updates["model"] = client.model_name
            if client.manufacturer and client.manufacturer != device.manufacturer:
                updates["manufacturer"] = client.manufacturer
            if client.firmware_version and client.firmware_version != device.sw_version:
                updates["sw_version"] = client.firmware_version
            if client.mac_wifi or client.mac_ethernet:
                new_connections = (
                    set(device.connections)
                    if isinstance(getattr(device, "connections", None), (set, list, tuple))
                    else set()
                )
                for mac_candidate in (client.mac_wifi, client.mac_ethernet):
                    if mac_candidate:
                        new_connections.add((active_dr.CONNECTION_NETWORK_MAC, active_dr.format_mac(mac_candidate)))
                if isinstance(getattr(device, "connections", None), set) and new_connections != device.connections:
                    updates["merge_connections"] = new_connections

            if updates:
                dev_reg.async_update_device(device.id, **updates)

            new_data = dict(entry.data)
            data_changed = False

            if not new_data.get(CONF_MAC_ADDRESS) and (client.mac_wifi or client.mac_ethernet):
                new_data[CONF_MAC_ADDRESS] = active_dr.format_mac(client.mac_wifi or client.mac_ethernet)
                data_changed = True

            primary_mac = new_data.get(CONF_MAC_ADDRESS)
            detected_sec = None
            if client.mac_wifi and client.mac_ethernet and client.mac_wifi != client.mac_ethernet:
                if primary_mac == client.mac_wifi:
                    detected_sec = client.mac_ethernet
                elif primary_mac == client.mac_ethernet:
                    detected_sec = client.mac_wifi
                else:
                    detected_sec = client.mac_ethernet
            elif client.mac_ethernet and primary_mac != client.mac_ethernet:
                detected_sec = client.mac_ethernet
            elif client.mac_wifi and primary_mac != client.mac_wifi:
                detected_sec = client.mac_wifi

            if (
                detected_sec
                and not entry.options.get(CONF_SECONDARY_MAC_ADDRESS)
                and new_data.get(CONF_SECONDARY_MAC_ADDRESS) != detected_sec
            ):
                new_data[CONF_SECONDARY_MAC_ADDRESS] = detected_sec
                data_changed = True

            for update_key, conf_key in (
                ("model", CONF_MODEL),
                ("manufacturer", CONF_MANUFACTURER),
                ("sw_version", CONF_SW_VERSION),
            ):
                if update_key in updates and updates[update_key] != new_data.get(conf_key):
                    new_data[conf_key] = updates[update_key]
                    data_changed = True

            if data_changed:
                hass.config_entries.async_update_entry(entry, data=new_data)
        except Exception as err:
            _LOGGER.debug("[%s] Dynamic device registry enrichment failed: %s", client.ip, err)

    client.register_device_info_callback(_on_device_info_update)
    entry.async_on_unload(lambda: client.unregister_device_info_callback(_on_device_info_update))
