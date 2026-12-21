"""MQTT publishing mixin for VIDAA Smart TV bridge."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.components import mqtt

from .discovery import build_discovery_configs, discovery_config_topics, discovery_node_id
from .schema import INDIVIDUAL_STATE_KEYS, build_info_payload, build_state_payload, format_scalar_value

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)
_PUBLISH_DEBOUNCE_SECONDS = 0.05


def _active_mqtt() -> Any:
    bridge_mod = sys.modules.get("custom_components.vidaa.mqtt.bridge")
    return getattr(bridge_mod, "mqtt", mqtt)


class MqttPublishMixin:
    """Mixin handling deduplicated state, info, availability, and result publishing."""

    hass: HomeAssistant
    entry: Any
    client: VidaaClient
    prefix: str
    allow_commands: bool
    individual_topics: bool
    discovery: bool
    _active: bool
    _logged_publish_error: bool
    _last_availability: str | None
    _last_state_json: str | None
    _last_info_json: str | None
    _last_individual_values: dict[str, str]
    _last_discovery_payloads: dict[str, str]
    _cleared_discovery_topics: set[str]
    _availability_lock: asyncio.Lock
    _timers: dict[str, asyncio.TimerHandle]
    _background_tasks: set[asyncio.Future[Any]]

    def _reset_publish_cache(self) -> None:
        self._last_availability = None
        self._last_state_json = None
        self._last_info_json = None
        self._last_individual_values.clear()
        self._last_discovery_payloads.clear()
        self._cleared_discovery_topics.clear()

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

    async def _async_publish_availability(self, *, online: bool, force: bool = False) -> None:
        async with self._availability_lock:
            if online and not self._active:
                return
            status = "online" if online else "offline"
            if not force and status == self._last_availability:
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
                if not getattr(self, "_active", False):
                    return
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
            if getattr(self, "discovery", False):
                await self._async_publish_discovery()

    async def _async_publish_discovery(self) -> None:
        if not self._active or not getattr(self, "discovery", False):
            return
        configs = build_discovery_configs(
            self.prefix,
            self.client,
            self.entry,
            allow_commands=bool(getattr(self, "allow_commands", False)),
        )
        node_id = discovery_node_id(self.entry, self.prefix)
        all_possible = set(discovery_config_topics(node_id))
        cleared_cache = getattr(self, "_cleared_discovery_topics", None)
        stale_topics = (all_possible | set(self._last_discovery_payloads)) - set(configs)
        if isinstance(cleared_cache, set):
            stale_topics -= cleared_cache
        for stale_topic in sorted(stale_topics):
            if await self._async_safe_publish(stale_topic, "", retain=True):
                self._last_discovery_payloads.pop(stale_topic, None)
                if isinstance(cleared_cache, set):
                    cleared_cache.add(stale_topic)

        for topic, payload in configs.items():
            if not getattr(self, "_active", False):
                return
            encoded = json.dumps(payload, separators=(",", ":"))
            if self._last_discovery_payloads.get(topic) != encoded and await self._async_safe_publish(
                topic, encoded, retain=True
            ):
                self._last_discovery_payloads[topic] = encoded
                if isinstance(cleared_cache, set):
                    cleared_cache.discard(topic)

    async def async_clear_discovery(self) -> None:
        """Clear retained Home Assistant MQTT Discovery payloads from the broker."""
        node_id = discovery_node_id(self.entry, self.prefix)
        topics = set(discovery_config_topics(node_id)) | set(self._last_discovery_payloads)
        for topic in sorted(topics):
            await self._async_safe_publish(topic, "", retain=True)
        self._last_discovery_payloads.clear()

    async def _async_republish_all(self) -> None:
        if not self._active:
            return
        self._reset_publish_cache()
        is_online = bool(self.client.connected) and not bool(getattr(self.client, "auth_failed", False))
        await self._async_publish_availability(online=is_online, force=True)
        await self._async_publish_discovery()
        await self._async_publish_state()
        await self._async_publish_info()

    def _spawn_task(self, coro: Any, suffix: str) -> None:
        entry_id = getattr(self.entry, "entry_id", "vidaa")
        task = self.hass.async_create_background_task(coro, f"vidaa_mqtt_{suffix}_{entry_id}")
        if isinstance(task, asyncio.Future):
            self._background_tasks.add(task)
            task.add_done_callback(self._background_tasks.discard)

    async def _async_cancel_background_tasks(self) -> None:
        current = asyncio.current_task()
        pending = [task for task in list(self._background_tasks) if task is not current and not task.done()]
        for task in pending:
            task.cancel()
        if pending:
            await asyncio.gather(*pending, return_exceptions=True)
        self._background_tasks.difference_update(pending)

    def _schedule_publish(self, kind: str, coro_factory: Callable[[], Any]) -> None:
        loop = getattr(self.hass, "loop", None)
        if loop is not None and hasattr(loop, "call_later"):
            if kind in self._timers:
                self._timers[kind].cancel()
            self._timers[kind] = loop.call_later(
                _PUBLISH_DEBOUNCE_SECONDS,
                lambda: self._spawn_task(coro_factory(), kind) if self._active else None,
            )
        else:
            self._spawn_task(coro_factory(), kind)

    def _on_connected(self, *_args: Any) -> None:
        if not self._active:
            return
        self._spawn_task(self._async_publish_availability(online=True), "availability_online")
        self._schedule_publish("state", self._async_publish_state)
        self._schedule_publish("info", self._async_publish_info)

    def _on_disconnected(self, *_args: Any) -> None:
        if self._active:
            self._spawn_task(self._async_publish_availability(online=False), "availability_offline")

    def _on_state_event(self, *_args: Any) -> None:
        if self._active:
            self._schedule_publish("state", self._async_publish_state)

    def _on_info_event(self, *_args: Any) -> None:
        if self._active:
            self._schedule_publish("info", self._async_publish_info)

    async def _on_get_message(self, msg: mqtt.ReceiveMessage) -> None:
        if not self._active or getattr(msg, "retain", False):
            return
        raw_payload = msg.payload
        payload_str = (
            raw_payload.decode("utf-8", errors="replace") if isinstance(raw_payload, bytes) else str(raw_payload)
        )
        if (
            payload_str.strip().lower() in ("poll", "refresh")
            and getattr(self.client, "connected", False)
            and hasattr(self.client, "async_query_initial_state")
        ):
            with contextlib.suppress(Exception):
                await self.client.async_query_initial_state(min_interval=0.0)
        await self._async_republish_all()

    async def _async_publish_command_result(self, command: str, ok: bool, error: str | None) -> None:
        result: dict[str, Any] = {"command": command, "status": "ok" if ok else "error"}
        if error:
            result["error"] = error
        await self._async_safe_publish(
            f"{self.prefix}/command_result",
            json.dumps(result, separators=(",", ":")),
            retain=False,
        )
