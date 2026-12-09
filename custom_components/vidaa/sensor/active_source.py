"""Active input source sensor for VIDAA Smart TV."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from ..client import VidaaClient
from ..tv.media import parse_sourcelist_payload
from ..tv.navigation import get_source_icon
from .tracking import VidaaMqttTrackingSensor

if TYPE_CHECKING:
    from .. import VidaaConfigEntry


class VidaaActiveSourceSensor(VidaaMqttTrackingSensor):
    """Sensor reporting current physical input source."""

    _attr_translation_key = "active_source"

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client, entry, default_on="Standby", default_off="Off")
        self._attr_unique_id = f"{self._entry_id}_active_source"
        self._available_sources: list[str] = []
        self._connected_inputs: list[str] = []
        self._custom_labels: dict[str, str] = {}
        self._connected_device: str | None = None
        self._last_known_source: str | None = None
        self._sync_from_client()

    def _sync_from_client(self) -> None:
        """Hydrate source catalog and active physical input from cached client telemetry."""
        active_src: str | None = None
        sources = getattr(self._client, "sources", None)
        if isinstance(sources, list) and sources:
            self._available_sources, self._connected_inputs, self._custom_labels, active_src = parse_sourcelist_payload(
                sources
            )
            if active_src:
                self._last_known_source = active_src

        if getattr(self._client, "connected", False) is not True:
            self._attr_native_value = self._default_off
            self._connected_device = None
            return
        if getattr(self._client, "is_on", False) is not True:
            self._attr_native_value = "Standby"
            self._connected_device = None
            return

        current_app = getattr(self._client, "current_app", None)
        if isinstance(current_app, str) and current_app:
            self._attr_native_value = "Home Launcher" if current_app == "Home Launcher" else "App"
            self._connected_device = None
            return

        current_src = getattr(self._client, "current_source", None)
        resolved_src = current_src if isinstance(current_src, str) and current_src else active_src
        if resolved_src:
            self._attr_native_value = resolved_src
            self._last_known_source = resolved_src
            conn_dev = getattr(self._client, "connected_device", None)
            self._connected_device = (
                conn_dev if isinstance(conn_dev, str) and conn_dev else self._custom_labels.get(resolved_src)
            )

    def _register_custom_callbacks(self) -> None:
        self._client.register_sourcelist_callback(self._handle_sourcelist_update)

    def _unregister_custom_callbacks(self) -> None:
        self._client.unregister_sourcelist_callback(self._handle_sourcelist_update)

    def _handle_state_update(self, state: dict[str, Any]) -> None:
        statetype = state.get("statetype")
        if not self._client.connected:
            self._attr_native_value = "Off"
            self._connected_device = None
        elif statetype == "fake_sleep_0" or not self._client.is_on:
            self._attr_native_value = "Standby"
            self._connected_device = None
        elif statetype == "sourceswitch":
            resolved = state.get("sourcename") or state.get("sourceName") or state.get("displayname")
            if not resolved and "sourceid" in state:
                client_src = getattr(self._client, "current_source", None)
                resolved = client_src if isinstance(client_src, str) and client_src else str(state["sourceid"])
            self._attr_native_value = resolved or "HDMI"
            self._last_known_source = self._attr_native_value
            self._connected_device = (
                state.get("displayname2")
                or state.get("source_detail")
                or self._custom_labels.get(self._attr_native_value)
            )
        elif statetype == "livetv":
            self._attr_native_value = "TV"
            self._last_known_source = "TV"
            self._connected_device = None
        elif statetype == "app":
            self._attr_native_value = "App"
            self._connected_device = None
        elif statetype in ("launcher", "remote_launcher"):
            self._attr_native_value = "Home Launcher"
            self._connected_device = None
        elif state.get("sourcename") or state.get("sourceName"):
            raw_src = state.get("sourcename") or state.get("sourceName")
            src_name = str(raw_src) if raw_src else "HDMI"
            self._attr_native_value = src_name
            self._last_known_source = src_name
            self._connected_device = (
                state.get("displayname2") or state.get("source_detail") or self._custom_labels.get(src_name)
            )
        self._schedule_state_update()

    def _handle_sourcelist_update(self, sources: list[dict[str, Any]]) -> None:
        if sources:
            self._available_sources, self._connected_inputs, self._custom_labels, active_src = parse_sourcelist_payload(
                sources
            )
            if active_src:
                self._last_known_source = active_src
                if self._client.connected and self._client.is_on:
                    self._attr_native_value = active_src
            val = self._attr_native_value
            if isinstance(val, str) and val and val in self._custom_labels and not self._connected_device:
                self._connected_device = self._custom_labels[val]
            self._schedule_state_update()

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return physical input source attributes."""
        attrs: dict[str, Any] = {}
        if (
            self._attr_native_value
            and self._attr_native_value not in ("Off", "Standby", "App", "Home Launcher")
            and self._connected_device
            and "hdmi" in str(self._attr_native_value).lower()
        ):
            attrs["display_name"] = f"{self._attr_native_value} ({self._connected_device})"
        if self._last_known_source:
            attrs["last_known_source"] = self._last_known_source
        attrs.update(
            {
                key: val
                for key, val in (
                    ("available_sources", self._available_sources),
                    ("connected_inputs", self._connected_inputs),
                    ("connected_device", self._connected_device),
                )
                if val
            }
        )
        return attrs

    @property
    def icon(self) -> str:
        """Return dynamic MDI icon based on active input source."""
        val = self._attr_native_value
        return get_source_icon(val if isinstance(val, str) else None)
