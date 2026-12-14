"""Home Assistant MQTT Auto-Discovery payload builders for VIDAA Smart TV."""

from __future__ import annotations

from typing import Any

from ..const import DEFAULT_MQTT_DISCOVERY_PREFIX
from .schema import build_info_payload, slugify_tv_name

_DISCOVERY_OBJECT_COMPONENTS: tuple[tuple[str, str], ...] = (
    ("sensor", "state"),
    ("sensor", "source"),
    ("sensor", "app"),
    ("sensor", "channel"),
    ("sensor", "volume"),
    ("binary_sensor", "power"),
    ("binary_sensor", "muted"),
    ("switch", "power"),
    ("switch", "mute"),
    ("number", "volume"),
    ("select", "source"),
    ("select", "app"),
)

__all__ = [
    "build_discovery_configs",
    "discovery_config_topics",
    "discovery_node_id",
]


def discovery_node_id(entry: Any, prefix: str) -> str:
    """Return a stable MQTT discovery node ID for a VIDAA config entry."""
    raw_id = getattr(entry, "entry_id", None) or prefix
    return f"vidaa_{slugify_tv_name(str(raw_id), fallback='tv')}"


def discovery_config_topics(
    node_id: str,
    discovery_prefix: str = DEFAULT_MQTT_DISCOVERY_PREFIX,
) -> list[str]:
    """Return all MQTT discovery config topics that may be published for a node."""
    base = discovery_prefix.strip("/") or DEFAULT_MQTT_DISCOVERY_PREFIX
    return [f"{base}/{component}/{node_id}/{obj_id}/config" for component, obj_id in _DISCOVERY_OBJECT_COMPONENTS]


def _build_device_block(node_id: str, info: dict[str, Any]) -> dict[str, Any]:
    device: dict[str, Any] = {
        "identifiers": [node_id],
        "name": info.get("name") or "VIDAA Smart TV",
    }
    if info.get("manufacturer"):
        device["manufacturer"] = info["manufacturer"]
    if info.get("model"):
        device["model"] = info["model"]
    if info.get("firmware"):
        device["sw_version"] = info["firmware"]
    return device


def build_discovery_configs(
    prefix: str,
    client: Any,
    entry: Any,
    *,
    allow_commands: bool = False,
    discovery_prefix: str = DEFAULT_MQTT_DISCOVERY_PREFIX,
) -> dict[str, dict[str, Any]]:
    """Build Home Assistant MQTT Discovery config payloads keyed by config topic."""
    node_id = discovery_node_id(entry, prefix)
    base = discovery_prefix.strip("/") or DEFAULT_MQTT_DISCOVERY_PREFIX
    info = build_info_payload(client, entry)
    device = _build_device_block(node_id, info)
    availability = [
        {
            "topic": f"{prefix}/availability",
            "payload_available": "online",
            "payload_not_available": "offline",
        }
    ]
    state_topic = f"{prefix}/state"

    def _topic(component: str, obj_id: str) -> str:
        return f"{base}/{component}/{node_id}/{obj_id}/config"

    def _base_cfg(obj_id: str, name: str, **extra: Any) -> dict[str, Any]:
        cfg: dict[str, Any] = {
            "name": name,
            "unique_id": f"{node_id}_{obj_id}",
            "state_topic": state_topic,
            "availability": availability,
            "device": device,
        }
        cfg.update(extra)
        return cfg

    configs: dict[str, dict[str, Any]] = {
        _topic("sensor", "state"): _base_cfg(
            "state",
            "State",
            value_template="{{ value_json.state }}",
            icon="mdi:television",
        ),
        _topic("sensor", "source"): _base_cfg(
            "source",
            "Source",
            value_template="{{ value_json.source | default('', true) }}",
            icon="mdi:video-input-hdmi",
        ),
        _topic("sensor", "app"): _base_cfg(
            "app",
            "App",
            value_template="{{ value_json.app | default('', true) }}",
            icon="mdi:application",
        ),
        _topic("sensor", "channel"): _base_cfg(
            "channel",
            "Channel",
            value_template="{{ value_json.channel | default('', true) }}",
            icon="mdi:television-classic",
        ),
    }

    if allow_commands:
        configs[_topic("switch", "power")] = _base_cfg(
            "power",
            "Power",
            value_template="{{ value_json.power }}",
            command_topic=f"{prefix}/set/power",
            payload_on="on",
            payload_off="off",
            state_on="on",
            state_off="off",
            icon="mdi:power",
        )
        configs[_topic("switch", "mute")] = _base_cfg(
            "mute",
            "Mute",
            value_template="{{ 'on' if value_json.muted else 'off' }}",
            command_topic=f"{prefix}/set/mute",
            payload_on="on",
            payload_off="off",
            state_on="on",
            state_off="off",
            icon="mdi:volume-mute",
        )
        configs[_topic("number", "volume")] = _base_cfg(
            "volume",
            "Volume",
            value_template="{{ value_json.volume }}",
            command_topic=f"{prefix}/set/volume",
            min=0,
            max=100,
            step=1,
            icon="mdi:volume-high",
        )
        if info.get("sources"):
            configs[_topic("select", "source")] = _base_cfg(
                "source_select",
                "Select Source",
                value_template="{{ value_json.source | default('', true) }}",
                command_topic=f"{prefix}/set/source",
                options=info["sources"],
                icon="mdi:video-input-hdmi",
            )
        if info.get("apps"):
            configs[_topic("select", "app")] = _base_cfg(
                "app_select",
                "Launch App",
                value_template="{{ value_json.app | default('', true) }}",
                command_topic=f"{prefix}/set/app",
                options=info["apps"],
                icon="mdi:apps",
            )
    else:
        configs[_topic("binary_sensor", "power")] = _base_cfg(
            "power",
            "Power",
            value_template="{{ value_json.power }}",
            payload_on="on",
            payload_off="off",
            device_class="power",
        )
        configs[_topic("binary_sensor", "muted")] = _base_cfg(
            "muted",
            "Muted",
            value_template="{{ 'on' if value_json.muted else 'off' }}",
            payload_on="on",
            payload_off="off",
            icon="mdi:volume-mute",
        )
        configs[_topic("sensor", "volume")] = _base_cfg(
            "volume",
            "Volume",
            value_template="{{ value_json.volume }}",
            icon="mdi:volume-high",
        )

    return configs
