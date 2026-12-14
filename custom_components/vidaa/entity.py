"""Base entity for the VIDAA Smart TV integration."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import TYPE_CHECKING, Any

from homeassistant.helpers.device_registry import CONNECTION_NETWORK_MAC, DeviceInfo
from homeassistant.helpers.entity import Entity

if TYPE_CHECKING:
    from . import VidaaConfigEntry

from .client import VidaaClient
from .const import (
    BRAND_MAP,
    CONF_BRAND,
    CONF_MAC_ADDRESS,
    CONF_MANUFACTURER,
    CONF_MODEL,
    CONF_SECONDARY_MAC_ADDRESS,
    CONF_SW_VERSION,
    DEFAULT_BRAND,
    DEFAULT_NAME,
    DOMAIN,
    LEGACY_DOMAIN,
)

__all__ = ["HisenseVidaaEntity", "VidaaEntity"]


class VidaaEntity(Entity):
    """Base entity representation for VIDAA Smart TV."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        client: VidaaClient,
        entry: VidaaConfigEntry,
    ) -> None:
        """Initialize the base entity."""
        self._client = client
        self._entry: VidaaConfigEntry = entry
        self._entry_id = entry.entry_id
        self._mac = entry.data.get(CONF_MAC_ADDRESS)
        self._name = entry.title or DEFAULT_NAME
        self._model = entry.data.get(CONF_MODEL, "VIDAA TV")
        client_brand = getattr(client, "brand", DEFAULT_BRAND)
        self._brand = client_brand if client_brand != "auto" else entry.data.get(CONF_BRAND, DEFAULT_BRAND)
        if self._brand == "auto":
            self._brand = DEFAULT_BRAND
        brand_default_mfg = BRAND_MAP.get(self._brand, "Hisense")
        self._manufacturer = entry.data.get(CONF_MANUFACTURER) or brand_default_mfg
        self._sw_version = entry.data.get(CONF_SW_VERSION)
        self._options_override: Mapping[str, Any] | None = None

    @property
    def _options(self) -> Mapping[str, Any]:
        """Return current config entry options (or explicit test override)."""
        if self._options_override is not None:
            return self._options_override
        return self._entry.options

    @_options.setter
    def _options(self, value: Mapping[str, Any]) -> None:
        self._options_override = value

    @property
    def device_info(self) -> DeviceInfo:
        """Return Home Assistant DeviceInfo linking to this TV."""
        model = self._client.model_name or self._model
        brand_mfg = BRAND_MAP.get(getattr(self._client, "brand", self._brand), "Hisense")
        manufacturer = self._client.manufacturer or self._manufacturer or brand_mfg
        sw_version = self._client.firmware_version or self._sw_version
        hw_version = getattr(self._client, "hw_version", None) or self._entry.data.get("hw_version")
        serial_num = getattr(self._client, "serial_number", None) or self._entry.data.get("serial_number")
        ip = getattr(self._client, "ip", None) or self._entry.data.get("ip_address")
        config_url = getattr(self._client, "upnp_location", None) or (
            f"http://{ip}:38400/MediaServer/rendererdevicedesc.xml" if ip else None
        )

        kwargs: dict[str, Any] = {
            "identifiers": {(DOMAIN, self._entry_id), (LEGACY_DOMAIN, self._entry_id)},
            "name": self._name,
            "manufacturer": manufacturer,
            "model": model,
            "sw_version": sw_version,
        }
        if hw_version:
            kwargs["hw_version"] = str(hw_version)
        if serial_num:
            kwargs["serial_number"] = str(serial_num)
        if config_url:
            kwargs["configuration_url"] = str(config_url)
        connections: set[tuple[str, str]] = set()
        for mac_addr in (
            self._mac,
            self._entry.options.get(CONF_SECONDARY_MAC_ADDRESS),
            self._entry.data.get(CONF_SECONDARY_MAC_ADDRESS),
            getattr(self._client, "mac_wifi", None),
            getattr(self._client, "mac_ethernet", None),
        ):
            if mac_addr:
                connections.add((CONNECTION_NETWORK_MAC, mac_addr.replace("-", ":").lower()))
        if connections:
            kwargs["connections"] = connections
        device_info_factory: Callable[..., DeviceInfo] = DeviceInfo
        return device_info_factory(**kwargs)

    @property
    def available(self) -> bool:
        """Return True if the TV entity is available."""
        return bool(self._entry_id and self._client)

    def _schedule_ha_update(self) -> None:
        """Safely schedule a Home Assistant state update if entity is attached."""
        if getattr(self, "hass", None) is not None:
            self.schedule_update_ha_state()


# Backwards-compatible alias during migration
HisenseVidaaEntity = VidaaEntity
