"""MQTT command parser and dispatcher for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import CONF_KEY_DELAY, DEFAULT_KEY_DELAY, POWER_KEYS
from ..helpers import async_ensure_tv_on, async_turn_on_entry, check_client_command_readiness
from ..tv.media import is_live_tv_source

_LOGGER = logging.getLogger(__name__)

COMMAND_ORDER: tuple[str, ...] = (
    "power",
    "source",
    "app",
    "channel",
    "volume",
    "mute",
    "media",
    "audio_only",
    "picture_mode",
    "sound_mode",
    "backlight",
    "brightness",
    "contrast",
    "key",
    "key_sequence",
    "text",
)
SUPPORTED_COMMANDS: frozenset[str] = frozenset(COMMAND_ORDER)

__all__ = [
    "COMMAND_ORDER",
    "SUPPORTED_COMMANDS",
    "async_execute_mqtt_command",
    "async_execute_mqtt_json_commands",
]


def _turn_on_coro(hass: HomeAssistant, entry: Any, client: Any) -> Callable[[], Coroutine[Any, Any, None]]:
    return lambda: async_turn_on_entry(hass, entry, client)


def _parse_bool_toggle(payload: Any) -> str | None:
    if isinstance(payload, bool):
        return "on" if payload else "off"
    if isinstance(payload, (int, float)) and not isinstance(payload, bool):
        if payload == 1:
            return "on"
        if payload == 0:
            return "off"
        return None
    norm = str(payload).strip().lower()
    if norm in ("on", "1", "true", "wake"):
        return "on"
    if norm in ("off", "0", "false", "standby"):
        return "off"
    if norm == "toggle":
        return "toggle"
    return None


async def _handle_power(hass: HomeAssistant, entry: Any, client: Any, payload: Any) -> bool:
    mode = _parse_bool_toggle(payload)
    if mode is None:
        raise ValueError(f"Invalid power payload: {payload!r}")
    if mode == "toggle":
        mode = "off" if getattr(client, "is_on", False) else "on"
    if mode == "on":
        await async_turn_on_entry(hass, entry, client)
        return True
    check_client_command_readiness(client, require_on=False)
    return bool(await client.async_turn_off())


async def _handle_volume(client: Any, payload: Any) -> bool:
    check_client_command_readiness(client, require_on=True)
    if isinstance(payload, bool):
        raise ValueError(f"Invalid volume payload: {payload!r}")
    if isinstance(payload, (int, float)):
        level = int(payload)
        if not 0 <= level <= 100:
            raise ValueError(f"Volume must be between 0 and 100, got {level}")
        return bool(await client.async_set_volume(level))

    raw = str(payload).strip()
    lower = raw.lower()
    if lower == "up":
        return bool(await client.async_send_key("KEY_VOLUMEUP"))
    if lower == "down":
        return bool(await client.async_send_key("KEY_VOLUMEDOWN"))
    if raw.startswith(("+", "-")):
        delta = int(raw)
        current = int(getattr(client, "volume", 0) or 0)
        target = max(0, min(100, current + delta))
        return bool(await client.async_set_volume(target))

    level = int(raw)
    if not 0 <= level <= 100:
        raise ValueError(f"Volume must be between 0 and 100, got {level}")
    return bool(await client.async_set_volume(level))


async def _handle_mute(client: Any, payload: Any) -> bool:
    check_client_command_readiness(client, require_on=True)
    mode = _parse_bool_toggle(payload)
    if mode is None or str(payload).strip().lower() in ("wake", "standby"):
        raise ValueError(f"Invalid mute payload: {payload!r}")
    is_muted = bool(getattr(client, "muted", False))
    if mode == "toggle" or (mode == "on" and not is_muted) or (mode == "off" and is_muted):
        return bool(await client.async_send_key("KEY_MUTE"))
    return True


async def _handle_media(client: Any, payload: Any) -> bool:
    check_client_command_readiness(client, require_on=True)
    action = str(payload).strip().lower()
    live_tv = is_live_tv_source(getattr(client, "current_source", None), getattr(client, "current_app", None))
    key_map = {
        "play": "KEY_PLAY",
        "pause": "KEY_PAUSE",
        "stop": "KEY_STOP",
        "next": "KEY_CHANNELUP" if live_tv else "KEY_FORWARDS",
        "previous": "KEY_CHANNELDOWN" if live_tv else "KEY_BACK",
        "prev": "KEY_CHANNELDOWN" if live_tv else "KEY_BACK",
    }
    key = key_map.get(action)
    if key is None:
        raise ValueError(f"Invalid media payload: {payload!r}")
    return bool(await client.async_send_key(key))


async def _handle_audio_only(client: Any, payload: Any) -> bool:
    check_client_command_readiness(client, require_on=True)
    mode = _parse_bool_toggle(payload)
    if mode not in ("on", "off") or str(payload).strip().lower() in ("wake", "standby"):
        raise ValueError(f"Invalid audio_only payload: {payload!r}")
    if mode == "on":
        if not await client.async_send_key("KEY_INFO"):
            return False
        await asyncio.sleep(0.5)
        return bool(await client.async_send_key("KEY_AUDIO"))
    return bool(await client.async_send_key("KEY_INFO"))


async def _handle_app(hass: HomeAssistant, entry: Any, client: Any, payload: Any) -> bool:
    if isinstance(payload, dict):
        app_val = str(payload.get("app") or "").strip()
        app_id = str(payload.get("app_id") or "").strip()
        app_name = str(payload.get("app_name") or app_val or app_id).strip()
        app_url = str(payload.get("url") or app_val).strip()
    else:
        app_val = str(payload).strip()
        app_id = ""
        app_name = app_val
        app_url = app_val

    if not app_val and not app_id and not app_url:
        raise ValueError("Empty app payload")

    await async_ensure_tv_on(
        client, turn_on_coro=_turn_on_coro(hass, entry, client), action_description="launching app"
    )
    if app_id or (isinstance(payload, dict) and payload.get("url")):
        return bool(await client.async_launch_app(app_id, app_name, app_url))
    return bool(await client.async_launch_app_by_name(app_val))


async def _handle_channel(client: Any, payload: Any) -> bool:
    digits = [ch for ch in str(payload).strip() if ch.isdigit()]
    if not digits:
        raise ValueError(f"Invalid channel payload: {payload!r}")
    check_client_command_readiness(client, require_on=True)
    for i, digit in enumerate(digits):
        if i > 0:
            await asyncio.sleep(0.25)
        if not await client.async_send_command(f"KEY_{digit}"):
            return False
    await asyncio.sleep(0.25)
    return bool(await client.async_send_command("KEY_OK"))


async def _handle_key_sequence(entry: Any, client: Any, payload: Any) -> bool:
    from ..services.target import parse_key_sequence

    if isinstance(payload, str):
        raw = payload.strip()
        if raw.startswith("["):
            parsed: Any = json.loads(raw)
        else:
            parsed = raw
    else:
        parsed = payload
    sequence = parse_key_sequence(parsed)
    if not sequence:
        raise ValueError("Empty key_sequence payload")
    check_client_command_readiness(client, require_on=True)
    options = getattr(entry, "options", {}) if entry is not None else {}
    delay = float(options.get(CONF_KEY_DELAY, DEFAULT_KEY_DELAY))
    for i, key in enumerate(sequence):
        if i > 0 and delay > 0:
            await asyncio.sleep(delay)
        if not await client.async_send_command(key):
            return False
    return True


async def _handle_text(client: Any, payload: Any) -> bool:
    check_client_command_readiness(client, require_on=True)
    if isinstance(payload, dict):
        text = str(payload.get("text", ""))
        action = str(payload.get("action", "insert"))
    else:
        text = str(payload)
        action = "insert"
    return bool(await client.async_send_text_input(text, action=action))


async def _handle_level_setting(client: Any, action: str, payload: Any) -> bool:
    check_client_command_readiness(client, require_on=True)
    if isinstance(payload, bool):
        raise ValueError(f"Invalid {action} payload: {payload!r}")
    level = int(payload)
    if not 0 <= level <= 100:
        raise ValueError(f"{action} must be between 0 and 100, got {level}")
    setter = getattr(client, f"async_set_{action}")
    return bool(await setter(level))


async def async_execute_mqtt_command(
    hass: HomeAssistant,
    entry: Any,
    client: Any,
    action: str,
    payload: Any,
) -> tuple[bool, str | None]:
    """Execute a single MQTT command against VidaaClient, returning (ok, error)."""
    cmd = action.strip().lower()
    if cmd not in SUPPORTED_COMMANDS:
        return False, f"Unsupported command: {cmd}"

    try:
        ok = await _dispatch_command(hass, entry, client, cmd, payload)
        if not ok:
            return False, f"Command '{cmd}' was rejected or failed"
        return True, None
    except (HomeAssistantError, ValueError, TypeError) as err:
        return False, str(err)
    except Exception as err:
        _LOGGER.debug("[%s] Unexpected MQTT command error for %s: %s", getattr(client, "ip", "?"), cmd, err)
        return False, str(err)


async def _dispatch_command(hass: HomeAssistant, entry: Any, client: Any, cmd: str, payload: Any) -> bool:
    if cmd == "power":
        return await _handle_power(hass, entry, client, payload)
    if cmd == "volume":
        return await _handle_volume(client, payload)
    if cmd == "mute":
        return await _handle_mute(client, payload)
    if cmd == "media":
        return await _handle_media(client, payload)
    if cmd == "audio_only":
        return await _handle_audio_only(client, payload)
    if cmd == "source":
        target = str(payload).strip()
        if not target:
            raise ValueError("Empty source payload")
        await async_ensure_tv_on(
            client, turn_on_coro=_turn_on_coro(hass, entry, client), action_description="changing source"
        )
        return bool(await client.async_change_source_by_name_or_id(target))
    if cmd == "app":
        return await _handle_app(hass, entry, client, payload)
    if cmd == "key":
        key = str(payload).strip()
        if not key:
            raise ValueError("Empty key payload")
        check_client_command_readiness(client, require_on=key.lower() not in POWER_KEYS)
        return bool(await client.async_send_command(key))
    if cmd == "key_sequence":
        return await _handle_key_sequence(entry, client, payload)
    if cmd == "channel":
        return await _handle_channel(client, payload)
    if cmd == "text":
        return await _handle_text(client, payload)
    if cmd in ("picture_mode", "sound_mode"):
        mode = str(payload).strip()
        if not mode:
            raise ValueError(f"Empty {cmd} payload")
        check_client_command_readiness(client, require_on=True)
        setter = client.async_set_picture_mode if cmd == "picture_mode" else client.async_set_sound_mode
        return bool(await setter(mode))
    return await _handle_level_setting(client, cmd, payload)


async def async_execute_mqtt_json_commands(
    hass: HomeAssistant,
    entry: Any,
    client: Any,
    raw_payload: str,
) -> list[tuple[str, bool, str | None]]:
    """Parse and execute a batch JSON command payload in deterministic order."""
    try:
        data = json.loads(raw_payload)
    except json.JSONDecodeError as json_err:
        return [("set", False, f"Invalid JSON payload: {json_err.msg}")]

    if not isinstance(data, dict) or not data:
        return [("set", False, "Batch JSON payload must be a non-empty JSON object")]

    results: list[tuple[str, bool, str | None]] = []
    normalized: dict[str, Any] = {}
    for raw_key, value in data.items():
        key = str(raw_key).strip().lower()
        if key not in SUPPORTED_COMMANDS:
            results.append((key, False, f"Unsupported command: {key}"))
        else:
            normalized[key] = value

    for cmd in COMMAND_ORDER:
        if cmd not in normalized:
            continue
        if cmd == "power" and len(normalized) > 1:
            mode = _parse_bool_toggle(normalized["power"])
            waking = mode == "on" or (mode == "toggle" and not getattr(client, "is_on", False))
            if waking:
                try:
                    await async_ensure_tv_on(
                        client,
                        turn_on_coro=_turn_on_coro(hass, entry, client),
                        action_description="executing batch MQTT commands",
                    )
                    results.append(("power", True, None))
                except (HomeAssistantError, ValueError, TypeError) as wake_err:
                    results.append(("power", False, str(wake_err)))
                except Exception as wake_err:
                    results.append(("power", False, str(wake_err)))
                continue
        ok, err = await async_execute_mqtt_command(hass, entry, client, cmd, normalized[cmd])
        results.append((cmd, ok, err))

    return results
