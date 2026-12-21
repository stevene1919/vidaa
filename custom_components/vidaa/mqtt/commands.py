"""MQTT command parser and dispatcher for VIDAA Smart TV."""

from __future__ import annotations

import asyncio  # noqa: F401 - patched in tests
import json
import logging
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from ..const import POWER_KEYS
from ..helpers import async_ensure_tv_on, async_turn_on_entry, check_client_command_readiness  # noqa: F401
from .command_handlers import (
    handle_app,
    handle_audio_only,
    handle_channel,
    handle_key_sequence,
    handle_level_setting,
    handle_media,
    handle_mute,
    handle_power,
    handle_text,
    handle_volume,
    parse_bool_toggle,
    turn_on_coro,
)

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
        return await handle_power(hass, entry, client, payload)
    if cmd == "volume":
        return await handle_volume(client, payload)
    if cmd == "mute":
        return await handle_mute(client, payload)
    if cmd == "media":
        return await handle_media(client, payload)
    if cmd == "audio_only":
        return await handle_audio_only(client, payload)
    if cmd == "source":
        target = str(payload).strip()
        if not target:
            raise ValueError("Empty source payload")
        await async_ensure_tv_on(
            client, turn_on_coro=turn_on_coro(hass, entry, client), action_description="changing source"
        )
        return bool(await client.async_change_source_by_name_or_id(target))
    if cmd == "app":
        return await handle_app(hass, entry, client, payload)
    if cmd == "key":
        key = str(payload).strip()
        if not key:
            raise ValueError("Empty key payload")
        check_client_command_readiness(client, require_on=key.lower() not in POWER_KEYS)
        return bool(await client.async_send_command(key))
    if cmd == "key_sequence":
        return await handle_key_sequence(entry, client, payload)
    if cmd == "channel":
        return await handle_channel(client, payload)
    if cmd == "text":
        return await handle_text(client, payload)
    if cmd in ("picture_mode", "sound_mode"):
        mode = str(payload).strip()
        if not mode:
            raise ValueError(f"Empty {cmd} payload")
        check_client_command_readiness(client, require_on=True)
        setter = client.async_set_picture_mode if cmd == "picture_mode" else client.async_set_sound_mode
        return bool(await setter(mode))
    return await handle_level_setting(client, cmd, payload)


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
            mode = parse_bool_toggle(normalized["power"])
            waking = mode == "on" or (mode == "toggle" and not getattr(client, "is_on", False))
            if waking:
                try:
                    await async_ensure_tv_on(
                        client,
                        turn_on_coro=turn_on_coro(hass, entry, client),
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
