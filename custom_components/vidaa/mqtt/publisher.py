"""MQTT publishing mixin for VIDAA Smart TV bridge."""

from __future__ import annotations

import json
import logging
import sys
from typing import TYPE_CHECKING, Any

from homeassistant.components import mqtt

from .schema import INDIVIDUAL_STATE_KEYS, build_info_payload, build_state_payload, format_scalar_value

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)


def _active_mqtt() -> Any:
    bridge_mod = sys.modules.get("custom_components.vidaa.mqtt.bridge")
    return getattr(bridge_mod, "mqtt", mqtt)


class MqttPublishMixin:
    """Mixin handling deduplicated state, info, availability, and result publishing."""

    hass: HomeAssistant
    entry: Any
    client: VidaaClient
    prefix: str
    individual_topics: bool
    _active: bool
    _logged_publish_error: bool
    _last_availability: str | None
    _last_state_json: str | None
    _last_info_json: str | None
    _last_individual_values: dict[str, str]

    def _reset_publish_cache(self) -> None:
        self._last_availability = None
        self._last_state_json = None
        self._last_info_json = None
        self._last_individual_values.clear()

    async def _async_safe_publish(self, topic: str, payload: str, *, retain: bool) -> bool:
        try:
            await _active_mqtt().async_publish(self.hass, topic, payload, qos=0, retain=retain)
            self._logged_publish_error = False
            return True
        except Exception as err:
            if not self._logged_publish_error:
                _LOGGER.warning("[%s] Failed to publish MQTT message to %s: %s", self.client.ip, topic, err)
                self._logged_publish_error = True
            else:
                _LOGGER.debug("[%s] Failed to publish MQTT message to %s: %s", self.client.ip, topic, err)
            return False

    async def _async_publish_availability(self, *, online: bool) -> None:
        status = "online" if online else "offline"
        if status == self._last_availability:
            return
        if await self._async_safe_publish(f"{self.prefix}/availability", status, retain=True):
            self._last_availability = status

    async def _async_publish_state(self) -> None:
        if not self._active:
            return
        payload = build_state_payload(self.client)
        encoded = json.dumps(payload, separators=(",", ":"))
        if encoded != self._last_state_json and await self._async_safe_publish(
            f"{self.prefix}/state", encoded, retain=True
        ):
            self._last_state_json = encoded

        if self.individual_topics:
            for key in INDIVIDUAL_STATE_KEYS:
                scalar = format_scalar_value(payload.get(key))
                if self._last_individual_values.get(key) != scalar and await self._async_safe_publish(
                    f"{self.prefix}/{key}", scalar, retain=True
                ):
                    self._last_individual_values[key] = scalar

    async def _async_publish_info(self) -> None:
        if not self._active:
            return
        encoded = json.dumps(build_info_payload(self.client, self.entry), separators=(",", ":"))
        if encoded != self._last_info_json and await self._async_safe_publish(
            f"{self.prefix}/info", encoded, retain=True
        ):
            self._last_info_json = encoded

    async def _async_republish_all(self) -> None:
        if not self._active:
            return
        self._reset_publish_cache()
        await self._async_publish_availability(online=bool(self.client.connected))
        await self._async_publish_state()
        await self._async_publish_info()

    async def _async_publish_command_result(self, command: str, ok: bool, error: str | None) -> None:
        result: dict[str, Any] = {"command": command, "status": "ok" if ok else "error"}
        if error:
            result["error"] = error
        await self._async_safe_publish(
            f"{self.prefix}/command_result",
            json.dumps(result, separators=(",", ":")),
            retain=False,
        )
