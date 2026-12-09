"""Action handlers for VIDAA Smart TV MQTT commands."""

from __future__ import annotations

import asyncio
import contextlib
import json
import sys
from collections.abc import Callable, Coroutine
from typing import Any

from homeassistant.core import HomeAssistant

from ..const import CONF_KEY_DELAY, DEFAULT_KEY_DELAY
from ..helpers import async_ensure_tv_on, async_turn_on_entry, check_client_command_readiness
from ..tv.media import is_live_tv_source

MAX_CHANNEL_DIGITS = 10
MAX_KEY_SEQUENCE_LENGTH = 50


def _maybe_parse_json_object(payload: Any) -> Any:
    if isinstance(payload, str):
        stripped = payload.strip()
        if stripped.startswith("{") and stripped.endswith("}"):
            with contextlib.suppress(json.JSONDecodeError):
                parsed = json.loads(stripped)
                if isinstance(parsed, dict):
                    return parsed
    return payload


def _cmd_mod() -> Any:
    return sys.modules.get("custom_components.vidaa.mqtt.commands")


def _sleep_fn() -> Any:
    mod = _cmd_mod()
    mod_asyncio = getattr(mod, "asyncio", None)
    return getattr(mod_asyncio, "sleep", asyncio.sleep)


def turn_on_coro(hass: HomeAssistant, entry: Any, client: Any) -> Callable[[], Coroutine[Any, Any, None]]:
    """Return a zero-arg wake coroutine honoring test monkeypatches on mqtt.commands."""
    mod = _cmd_mod()
    fn = getattr(mod, "async_turn_on_entry", async_turn_on_entry)
    return lambda: fn(hass, entry, client)


def parse_bool_toggle(payload: Any) -> str | None:
    """Parse boolean/string/numeric power or mute payload into 'on', 'off', or 'toggle'."""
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


async def handle_power(hass: HomeAssistant, entry: Any, client: Any, payload: Any) -> bool:
    """Handle power on/off/toggle command."""
    mode = parse_bool_toggle(payload)
    if mode is None:
        raise ValueError(f"Invalid power payload: {payload!r}")
    if mode == "toggle":
        mode = "off" if getattr(client, "is_on", False) else "on"
    if mode == "on":
        await turn_on_coro(hass, entry, client)()
        return True
    check_client_command_readiness(client, require_on=False)
    return bool(await client.async_turn_off())


async def handle_volume(client: Any, payload: Any) -> bool:
    """Handle absolute, step, or relative volume command."""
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
        try:
            delta = int(raw)
        except ValueError as err:
            raise ValueError(f"Invalid volume payload: {payload!r}") from err
        current = int(getattr(client, "volume", 0) or 0)
        target = max(0, min(100, current + delta))
        return bool(await client.async_set_volume(target))

    try:
        level = int(raw)
    except ValueError as err:
        raise ValueError(f"Invalid volume payload: {payload!r}") from err
    if not 0 <= level <= 100:
        raise ValueError(f"Volume must be between 0 and 100, got {level}")
    return bool(await client.async_set_volume(level))


async def handle_mute(client: Any, payload: Any) -> bool:
    """Handle idempotent mute on/off or toggle command."""
    check_client_command_readiness(client, require_on=True)
    mode = parse_bool_toggle(payload)
    if mode is None or str(payload).strip().lower() in ("wake", "standby"):
        raise ValueError(f"Invalid mute payload: {payload!r}")
    is_muted = bool(getattr(client, "muted", False))
    if mode == "toggle" or (mode == "on" and not is_muted) or (mode == "off" and is_muted):
        return bool(await client.async_send_key("KEY_MUTE"))
    return True


async def handle_media(client: Any, payload: Any) -> bool:
    """Handle media transport command."""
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


async def handle_audio_only(client: Any, payload: Any) -> bool:
    """Handle audio-only (screen off) command."""
    check_client_command_readiness(client, require_on=True)
    mode = parse_bool_toggle(payload)
    if mode not in ("on", "off") or str(payload).strip().lower() in ("wake", "standby"):
        raise ValueError(f"Invalid audio_only payload: {payload!r}")
    if mode == "on":
        if not await client.async_send_key("KEY_INFO"):
            return False
        await _sleep_fn()(0.5)
        return bool(await client.async_send_key("KEY_AUDIO"))
    return bool(await client.async_send_key("KEY_INFO"))


async def handle_app(hass: HomeAssistant, entry: Any, client: Any, payload: Any) -> bool:
    """Handle app launch command (string name/URL or JSON object)."""
    payload = _maybe_parse_json_object(payload)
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

    ensure_fn = getattr(_cmd_mod(), "async_ensure_tv_on", async_ensure_tv_on)
    await ensure_fn(client, turn_on_coro=turn_on_coro(hass, entry, client), action_description="launching app")
    if app_id or (isinstance(payload, dict) and payload.get("url")):
        return bool(await client.async_launch_app(app_id, app_name, app_url))
    return bool(await client.async_launch_app_by_name(app_val))


async def handle_channel(client: Any, payload: Any) -> bool:
    """Handle numeric channel tuning command."""
    digits = [ch for ch in str(payload).strip() if ch.isdigit()]
    if not digits:
        raise ValueError(f"Invalid channel payload: {payload!r}")
    if len(digits) > MAX_CHANNEL_DIGITS:
        raise ValueError(f"Channel payload exceeds maximum of {MAX_CHANNEL_DIGITS} digits")
    check_client_command_readiness(client, require_on=True)
    sleep_fn = _sleep_fn()
    for i, digit in enumerate(digits):
        if i > 0:
            await sleep_fn(0.25)
        if not await client.async_send_command(f"KEY_{digit}"):
            return False
    await sleep_fn(0.25)
    return bool(await client.async_send_command("KEY_OK"))


async def handle_key_sequence(entry: Any, client: Any, payload: Any) -> bool:
    """Handle sequential remote key command."""
    from ..services.target import parse_key_sequence

    if isinstance(payload, str):
        raw = payload.strip()
        parsed: Any = json.loads(raw) if raw.startswith("[") else raw
    else:
        parsed = payload
    sequence = parse_key_sequence(parsed)
    if not sequence:
        raise ValueError("Empty key_sequence payload")
    if len(sequence) > MAX_KEY_SEQUENCE_LENGTH:
        raise ValueError(f"key_sequence exceeds maximum of {MAX_KEY_SEQUENCE_LENGTH} keys")
    check_client_command_readiness(client, require_on=True)
    options = getattr(entry, "options", {}) if entry is not None else {}
    delay = float(options.get(CONF_KEY_DELAY, DEFAULT_KEY_DELAY))
    sleep_fn = _sleep_fn()
    for i, key in enumerate(sequence):
        if i > 0 and delay > 0:
            await sleep_fn(delay)
        if not await client.async_send_command(key):
            return False
    return True


async def handle_text(client: Any, payload: Any) -> bool:
    """Handle virtual keyboard text input command."""
    check_client_command_readiness(client, require_on=True)
    parsed = _maybe_parse_json_object(payload)
    if isinstance(payload, dict) or (isinstance(parsed, dict) and ("text" in parsed or "action" in parsed)):
        text = str(parsed.get("text", ""))
        action = str(parsed.get("action", "insert"))
    else:
        text = str(payload)
        action = "insert"
    return bool(await client.async_send_text_input(text, action=action))


async def handle_level_setting(client: Any, action: str, payload: Any) -> bool:
    """Handle numeric picture calibration setting (backlight/brightness/contrast)."""
    check_client_command_readiness(client, require_on=True)
    if isinstance(payload, bool):
        raise ValueError(f"Invalid {action} payload: {payload!r}")
    try:
        level = int(payload)
    except (ValueError, TypeError) as err:
        raise ValueError(f"Invalid {action} payload: {payload!r}") from err
    if not 0 <= level <= 100:
        raise ValueError(f"{action} must be between 0 and 100, got {level}")
    setter = getattr(client, f"async_set_{action}")
    return bool(await setter(level))
