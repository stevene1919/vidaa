"""Home Assistant MQTT bridge lifecycle for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from homeassistant.components import mqtt
from homeassistant.const import EVENT_COMPONENT_LOADED, EVENT_HOMEASSISTANT_STOP
from homeassistant.core import HomeAssistant

from ..const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
    DEFAULT_ENABLE_MQTT,
    DEFAULT_MQTT_ALLOW_COMMANDS,
    DEFAULT_MQTT_INDIVIDUAL_TOPICS,
)
from .commands import async_execute_mqtt_command, async_execute_mqtt_json_commands
from .schema import (
    INDIVIDUAL_STATE_KEYS,
    build_info_payload,
    build_state_payload,
    default_topic_prefix,
    format_scalar_value,
    is_mqtt_available,
    validate_topic_prefix,
)

if TYPE_CHECKING:
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)
_PUBLISH_DEBOUNCE_SECONDS = 0.05

__all__ = ["VidaaMqttBridge", "is_mqtt_available"]


class VidaaMqttBridge:
    """Bidirectional bridge between a VidaaClient and Home Assistant's MQTT integration."""

    def __init__(self, hass: HomeAssistant, entry: Any, client: VidaaClient) -> None:
        """Initialize the MQTT bridge for a single TV config entry."""
        self.hass = hass
        self.entry = entry
        self.client = client

        options = getattr(entry, "options", {})
        raw_prefix = options.get(CONF_MQTT_TOPIC_PREFIX)
        validated = validate_topic_prefix(raw_prefix)
        self.prefix = validated or default_topic_prefix(getattr(entry, "title", None), getattr(entry, "entry_id", None))
        self.allow_commands = bool(options.get(CONF_MQTT_ALLOW_COMMANDS, DEFAULT_MQTT_ALLOW_COMMANDS))
        self.individual_topics = bool(options.get(CONF_MQTT_INDIVIDUAL_TOPICS, DEFAULT_MQTT_INDIVIDUAL_TOPICS))

        self._active = False
        self._subscribed = False
        self._logged_publish_error = False
        self._unsubscribes: list[Callable[[], Any]] = []
        self._stop_listener_unsub: Callable[[], Any] | None = None
        self._component_listener_unsub: Callable[[], Any] | None = None
        self._registered_callbacks: list[tuple[Callable[[Callable[..., Any]], None], Callable[..., Any]]] = []
        self._timers: dict[str, asyncio.TimerHandle] = {}
        self._command_lock = asyncio.Lock()

        self._last_availability: str | None = None
        self._last_state_json: str | None = None
        self._last_info_json: str | None = None
        self._last_individual_values: dict[str, str] = {}

    async def async_start(self) -> bool:
        """Start the MQTT bridge, register client callbacks, and publish initial state."""
        if self._active:
            return True

        if not is_mqtt_available(self.hass):
            bus = getattr(self.hass, "bus", None)
            if self._component_listener_unsub is None and bus is not None and hasattr(bus, "async_listen"):
                with contextlib.suppress(Exception):
                    self._component_listener_unsub = bus.async_listen(EVENT_COMPONENT_LOADED, self._on_component_loaded)
            _LOGGER.warning(
                "[%s] MQTT bridge enabled but Home Assistant MQTT integration is not configured yet",
                self.client.ip,
            )
            return False

        if hasattr(mqtt, "async_wait_for_mqtt_client"):
            try:
                ready = await mqtt.async_wait_for_mqtt_client(self.hass)
            except Exception as err:
                _LOGGER.warning("[%s] Failed waiting for Home Assistant MQTT client: %s", self.client.ip, err)
                return False
            if not ready:
                _LOGGER.warning("[%s] Home Assistant MQTT client did not become ready in time", self.client.ip)
                return False

        self._active = True
        self._register_client_callbacks()

        if hasattr(mqtt, "async_subscribe_connection_status"):
            with contextlib.suppress(Exception):
                unsub_status = mqtt.async_subscribe_connection_status(self.hass, self._on_mqtt_connection_status)
                if callable(unsub_status):
                    self._unsubscribes.append(unsub_status)

        bus = getattr(self.hass, "bus", None)
        if bus is not None and hasattr(bus, "async_listen_once"):
            with contextlib.suppress(Exception):
                self._stop_listener_unsub = bus.async_listen_once(EVENT_HOMEASSISTANT_STOP, self._on_hass_stop)

        await self._async_publish_availability(online=bool(self.client.connected))
        await self._async_publish_state()
        await self._async_publish_info()
        await self._async_subscribe_topic(f"{self.prefix}/get", self._on_get_message)

        if self.allow_commands:
            await self._async_subscribe_commands()

        return True

    async def async_stop(self) -> None:
        """Stop the MQTT bridge, clean up timers/subscriptions, and publish offline."""
        was_active = self._active
        self._active = False
        self._subscribed = False

        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()

        for unsub in self._unsubscribes:
            with contextlib.suppress(Exception):
                unsub()
        self._unsubscribes.clear()

        if self._stop_listener_unsub is not None:
            with contextlib.suppress(Exception):
                self._stop_listener_unsub()
            self._stop_listener_unsub = None

        if self._component_listener_unsub is not None:
            with contextlib.suppress(Exception):
                self._component_listener_unsub()
            self._component_listener_unsub = None

        for unregister_fn, cb in self._registered_callbacks:
            with contextlib.suppress(Exception):
                unregister_fn(cb)
        self._registered_callbacks.clear()

        if was_active:
            await self._async_publish_availability(online=False)

    def get_diagnostics_status(self) -> dict[str, Any]:
        """Return non-sensitive bridge status for Home Assistant diagnostics."""
        options = getattr(self.entry, "options", {})
        return {
            "enabled": bool(options.get(CONF_ENABLE_MQTT, DEFAULT_ENABLE_MQTT)),
            "active": self._active,
            "topic_prefix": self.prefix,
            "allow_commands": self.allow_commands,
            "individual_topics": self.individual_topics,
            "subscribed": self._subscribed,
        }

    def _register_client_callbacks(self) -> None:
        pairs: list[tuple[str, Callable[..., Any]]] = [
            ("connected", self._on_connected),
            ("disconnected", self._on_disconnected),
            ("state", self._on_state_event),
            ("volume", self._on_state_event),
            ("picture", self._on_state_event),
            ("sound", self._on_state_event),
            ("hotel_mode", self._on_state_event),
            ("sourcelist", self._on_info_event),
            ("applist", self._on_info_event),
            ("device_info", self._on_info_event),
        ]
        for event_name, handler in pairs:
            reg = getattr(self.client, f"register_{event_name}_callback", None)
            unreg = getattr(self.client, f"unregister_{event_name}_callback", None)
            if callable(reg) and callable(unreg):
                reg(handler)
                self._registered_callbacks.append((unreg, handler))

    async def _on_hass_stop(self, _event: Any = None) -> None:
        await self.async_stop()

    def _on_component_loaded(self, event: Any) -> None:
        data = getattr(event, "data", None)
        if isinstance(data, dict) and data.get("component") == "mqtt" and not self._active:
            if self._component_listener_unsub is not None:
                with contextlib.suppress(Exception):
                    self._component_listener_unsub()
                self._component_listener_unsub = None
            self._spawn_task(self.async_start(), "late_mqtt_start")

    def _reset_publish_cache(self) -> None:
        self._last_availability = None
        self._last_state_json = None
        self._last_info_json = None
        self._last_individual_values.clear()

    async def _async_republish_all(self) -> None:
        if not self._active:
            return
        self._reset_publish_cache()
        await self._async_publish_availability(online=bool(self.client.connected))
        await self._async_publish_state()
        await self._async_publish_info()

    def _on_mqtt_connection_status(self, connected: bool) -> None:
        if connected and self._active:
            self._spawn_task(self._async_republish_all(), "reconnect_republish")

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

    def _spawn_task(self, coro: Any, suffix: str) -> None:
        entry_id = getattr(self.entry, "entry_id", "vidaa")
        self.hass.async_create_background_task(coro, f"vidaa_mqtt_{suffix}_{entry_id}")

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

    async def _async_safe_publish(self, topic: str, payload: str, *, retain: bool) -> bool:
        try:
            await mqtt.async_publish(self.hass, topic, payload, qos=0, retain=retain)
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

    async def _async_subscribe_topic(self, topic: str, callback: Callable[[mqtt.ReceiveMessage], Any]) -> bool:
        try:
            unsub = await mqtt.async_subscribe(self.hass, topic, callback, qos=0)
            if callable(unsub):
                self._unsubscribes.append(unsub)
            return True
        except Exception as err:
            _LOGGER.warning("[%s] Failed to subscribe to MQTT topic %s: %s", self.client.ip, topic, err)
            return False

    async def _async_subscribe_commands(self) -> None:
        for topic in (f"{self.prefix}/set", f"{self.prefix}/set/+"):
            if not await self._async_subscribe_topic(topic, self._on_command_message):
                return
        self._subscribed = True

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

    async def _on_command_message(self, msg: mqtt.ReceiveMessage) -> None:
        if not self._active:
            return
        if getattr(msg, "retain", False):
            _LOGGER.debug("[%s] Ignoring retained MQTT command on %s", self.client.ip, msg.topic)
            return

        raw_payload = msg.payload
        payload_str = (
            raw_payload.decode("utf-8", errors="replace") if isinstance(raw_payload, bytes) else str(raw_payload)
        )
        topic = str(msg.topic)

        async with self._command_lock:
            if topic == f"{self.prefix}/set":
                results = await async_execute_mqtt_json_commands(self.hass, self.entry, self.client, payload_str)
                for cmd, ok, err in results:
                    await self._async_publish_command_result(cmd, ok, err)
                return

            prefix_set = f"{self.prefix}/set/"
            if topic.startswith(prefix_set):
                action = topic[len(prefix_set) :]
                ok, err = await async_execute_mqtt_command(self.hass, self.entry, self.client, action, payload_str)
                await self._async_publish_command_result(action, ok, err)

    async def _async_publish_command_result(self, command: str, ok: bool, error: str | None) -> None:
        result: dict[str, Any] = {"command": command, "status": "ok" if ok else "error"}
        if error:
            result["error"] = error
        await self._async_safe_publish(
            f"{self.prefix}/command_result",
            json.dumps(result, separators=(",", ":")),
            retain=False,
        )
