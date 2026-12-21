"""Pure-Python payload builders and topic validators for the VIDAA MQTT bridge."""

from __future__ import annotations

import contextlib
import re
from typing import Any

INDIVIDUAL_STATE_KEYS: tuple[str, ...] = (
    "power",
    "volume",
    "muted",
    "source",
    "app",
    "channel",
    "picture_mode",
    "sound_mode",
)

_SLUG_RE = re.compile(r"[^a-z0-9]+")
_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]")
_WHITESPACE_RE = re.compile(r"\s")

__all__ = [
    "INDIVIDUAL_STATE_KEYS",
    "build_info_payload",
    "build_state_payload",
    "default_topic_prefix",
    "format_scalar_value",
    "is_mqtt_available",
    "is_mqtt_loaded",
    "slugify_tv_name",
    "validate_topic_prefix",
]


def is_mqtt_loaded(hass: Any = None) -> bool:
    """Return True if Home Assistant's built-in MQTT integration is currently loaded."""
    if hass is None:
        return False

    config = getattr(hass, "config", None)
    components = getattr(config, "components", None) if config is not None else None
    return isinstance(components, (set, frozenset, list, tuple)) and "mqtt" in components


def is_mqtt_available(hass: Any = None) -> bool:
    """Return True if Home Assistant's built-in MQTT integration is loaded or configured."""
    if hass is None:
        return False

    if is_mqtt_loaded(hass):
        return True

    config_entries = getattr(hass, "config_entries", None)
    if config_entries is not None and hasattr(config_entries, "async_entries"):
        with contextlib.suppress(Exception):
            entries = config_entries.async_entries("mqtt")
            if isinstance(entries, (list, tuple, set)) and any(
                getattr(entry, "disabled_by", None) is None for entry in entries
            ):
                return True

    return False


def slugify_tv_name(name: str | None, fallback: str = "tv") -> str:
    """Convert a TV name or identifier into a safe MQTT topic segment."""
    if not isinstance(name, str):
        return fallback
    slug = _SLUG_RE.sub("_", name.strip().lower()).strip("_")
    return slug or fallback


def default_topic_prefix(title: str | None, entry_id: str | None = None) -> str:
    """Return the default MQTT base topic prefix for a VIDAA config entry."""
    fallback = slugify_tv_name(entry_id, fallback="tv")
    return f"vidaa/{slugify_tv_name(title, fallback=fallback)}"


def validate_topic_prefix(raw: str | None) -> str | None:
    """Validate and normalize an MQTT topic prefix, returning None if invalid."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip().strip("/")
    if not cleaned:
        return None
    if "//" in cleaned or "+" in cleaned or "#" in cleaned:
        return None
    if _WHITESPACE_RE.search(cleaned) or _CONTROL_CHARS_RE.search(cleaned):
        return None
    return cleaned


def _extract_source_names(sources: Any) -> list[str]:
    """Return sorted, deduplicated display names from raw client sources."""
    if not isinstance(sources, list):
        return []
    seen: set[str] = set()
    names: list[str] = []
    for item in sources:
        if not isinstance(item, dict):
            continue
        raw = item.get("sourcename") or item.get("sourceName") or item.get("displayname") or item.get("name")
        if isinstance(raw, str):
            name = raw.strip()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _extract_app_names(apps: Any) -> list[str]:
    """Return deduplicated display names from raw client apps."""
    if not isinstance(apps, list):
        return []
    seen: set[str] = set()
    names: list[str] = []
    for item in apps:
        if not isinstance(item, dict):
            continue
        raw = item.get("appName") or item.get("name")
        if isinstance(raw, str):
            name = raw.strip()
            if name and name not in seen:
                seen.add(name)
                names.append(name)
    return names


def _scalar(value: Any, allowed: tuple[type, ...] = (str, int, float, bool)) -> Any:
    """Return value if it is a JSON-serializable primitive, else None."""
    return value if isinstance(value, allowed) else None


def build_state_payload(client: Any) -> dict[str, Any]:
    """Build a normalized JSON-serializable state snapshot from a VidaaClient."""
    is_on = bool(getattr(client, "is_on", False))
    raw_state = _scalar(getattr(client, "state", None), (str,))
    state_str = raw_state if raw_state else ("on" if is_on else "off")
    raw_volume = _scalar(getattr(client, "volume", 0), (int, float))
    audio_output = _scalar(getattr(client, "audio_output_mode", None), (str,))
    if audio_output is None:
        vol_type = _scalar(getattr(client, "volume_type", None), (int,))
        if vol_type is not None and not isinstance(vol_type, bool):
            audio_output = "ARC / eARC" if vol_type == 1 else "TV Speakers"

    return {
        "power": "on" if is_on else "off",
        "state": state_str,
        "volume": 0 if raw_volume is None or isinstance(raw_volume, bool) else int(raw_volume),
        "muted": bool(getattr(client, "muted", False)),
        "source": _scalar(getattr(client, "current_source", None), (str,)),
        "source_id": _scalar(getattr(client, "current_source_id", None), (str,)),
        "connected_device": _scalar(getattr(client, "connected_device", None), (str,)),
        "app": _scalar(getattr(client, "current_app", None), (str,)),
        "app_id": _scalar(getattr(client, "current_app_id", None), (str,)),
        "channel": _scalar(getattr(client, "current_channel", None), (str,)),
        "channel_number": _scalar(getattr(client, "channel_number", None), (str,)),
        "program": _scalar(getattr(client, "current_program", None), (str,)),
        "picture_mode": _scalar(getattr(client, "picture_mode", None), (str,)),
        "sound_mode": _scalar(getattr(client, "sound_mode", None), (str,)),
        "backlight": _scalar(getattr(client, "backlight", None), (int,)),
        "brightness": _scalar(getattr(client, "brightness", None), (int,)),
        "contrast": _scalar(getattr(client, "contrast", None), (int,)),
        "hdr_mode": _scalar(getattr(client, "hdr_mode", None), (str,)),
        "audio_format": _scalar(getattr(client, "audio_format", None), (str,)),
        "audio_output": audio_output,
        "sleep_timer": _scalar(getattr(client, "sleep_timer", None), (int,)),
        "hotel_mode": bool(getattr(client, "hotel_mode", False)),
    }


def build_info_payload(client: Any, entry: Any = None) -> dict[str, Any]:
    """Build a non-sensitive JSON-serializable device info and capabilities payload."""
    entry_title = _scalar(getattr(entry, "title", None), (str,)) if entry is not None else None
    device_name = _scalar(getattr(client, "device_name", None), (str,))
    name = entry_title or device_name

    return {
        "name": name,
        "manufacturer": _scalar(getattr(client, "manufacturer", None), (str,)),
        "model": _scalar(getattr(client, "model_name", None), (str,)),
        "firmware": _scalar(getattr(client, "firmware_version", None), (str,)),
        "brand": _scalar(getattr(client, "brand", None), (str,)),
        "ip": _scalar(getattr(client, "ip", None), (str,)),
        "sources": _extract_source_names(getattr(client, "sources", None)),
        "apps": _extract_app_names(getattr(client, "apps", None)),
    }


def format_scalar_value(value: Any) -> str:
    """Format a scalar state attribute for individual MQTT topic publishing."""
    if isinstance(value, bool):
        return "true" if value else "false"
    if value is None:
        return ""
    return str(value)
