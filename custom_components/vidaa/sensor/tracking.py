"""Tracking sensor base class for VIDAA Smart TV."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..client import VidaaClient
from .diagnostic import VidaaBaseSensor

if TYPE_CHECKING:
    from .. import VidaaConfigEntry

__all__ = ["HisenseVidaaMqttTrackingSensor", "VidaaMqttTrackingSensor"]


class VidaaMqttTrackingSensor(VidaaBaseSensor):
    """Base class for sensors tracking live MQTT state and connection events."""

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry, default_on: str, default_off: str = "Off") -> None:
        super().__init__(client, entry)
        self._default_on = default_on
        self._default_off = default_off
        if not client.connected:
            self._attr_native_value = default_off
        elif not client.is_on and default_on != "Standby":
            self._attr_native_value = "Standby"
        else:
            self._attr_native_value = default_on

    async def async_added_to_hass(self) -> None:
        self._client.register_connected_callback(self._handle_connected)
        self._client.register_state_callback(self._handle_state_update)
        self._client.register_disconnected_callback(self._handle_disconnected)
        self._client.register_auth_failed_callback(self._handle_auth_failed)
        self._register_custom_callbacks()
        self._sync_from_client()

    async def async_will_remove_from_hass(self) -> None:
        self._client.unregister_connected_callback(self._handle_connected)
        self._client.unregister_state_callback(self._handle_state_update)
        self._client.unregister_disconnected_callback(self._handle_disconnected)
        self._client.unregister_auth_failed_callback(self._handle_auth_failed)
        self._unregister_custom_callbacks()

    @property
    def available(self) -> bool:
        """Return True if the TV entity is available."""
        return super().available and getattr(self._client, "auth_failed", False) is not True

    def _handle_auth_failed(self, *args: Any) -> None:
        self._schedule_state_update()

    def _sync_from_client(self) -> None:
        """Hydrate cached client telemetry when entity initializes or attaches."""

    def _register_custom_callbacks(self) -> None:
        """Hook for subclasses to register extra callbacks."""

    def _unregister_custom_callbacks(self) -> None:
        """Hook for subclasses to unregister extra callbacks."""

    def _handle_connected(self, *args: Any) -> None:
        if not self._client.is_on and self._default_on != "Standby":
            self._attr_native_value = "Standby"
        else:
            self._attr_native_value = self._default_on
        self._sync_from_client()
        self._schedule_state_update()

    def _handle_disconnected(self, *args: Any) -> None:
        self._attr_native_value = self._default_off
        self._schedule_state_update()

    def _handle_state_update(self, state: dict[str, Any]) -> None:
        """Override in subclasses to parse state broadcasts."""


HisenseVidaaMqttTrackingSensor = VidaaMqttTrackingSensor
