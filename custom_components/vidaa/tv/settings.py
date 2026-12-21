"""Picture and Sound setting data structures, menu parsers, and constants for VIDAA Smart TV."""

from __future__ import annotations

import json
import logging
from typing import Any

from ..protocol._types import _ClientAttrBase
from .settings_parse import SettingMenuItem, find_menu_item_by_name, parse_settings_payload

_LOGGER = logging.getLogger(__name__)

# Common default menu IDs across VIDAA / MTK firmware generations
DEFAULT_MENU_ID_PICTURE_MODE = 91
DEFAULT_MENU_ID_BACKLIGHT = 92
DEFAULT_MENU_ID_BRIGHTNESS = 93
DEFAULT_MENU_ID_CONTRAST = 94
DEFAULT_MENU_ID_COLOR = 95
DEFAULT_MENU_ID_SHARPNESS = 96

DEFAULT_MENU_ID_SOUND_MODE = 1
DEFAULT_MENU_ID_BASS = 2
DEFAULT_MENU_ID_TREBLE = 3
DEFAULT_MENU_ID_EQUALIZER = 4

# Standard Fallback Picture Modes
STANDARD_PICTURE_MODES = [
    "Standard",
    "Cinema Day",
    "Cinema Night",
    "Dynamic",
    "Sports",
    "Game",
    "Filmmaker Mode",
]

# Standard Fallback Sound Modes
STANDARD_SOUND_MODES = [
    "Standard",
    "Theatre",
    "Music",
    "Speech",
    "Late Night",
    "Sports",
]

__all__ = [
    "DEFAULT_MENU_ID_BACKLIGHT",
    "DEFAULT_MENU_ID_BASS",
    "DEFAULT_MENU_ID_BRIGHTNESS",
    "DEFAULT_MENU_ID_COLOR",
    "DEFAULT_MENU_ID_CONTRAST",
    "DEFAULT_MENU_ID_EQUALIZER",
    "DEFAULT_MENU_ID_PICTURE_MODE",
    "DEFAULT_MENU_ID_SHARPNESS",
    "DEFAULT_MENU_ID_SOUND_MODE",
    "DEFAULT_MENU_ID_TREBLE",
    "STANDARD_PICTURE_MODES",
    "STANDARD_SOUND_MODES",
    "SettingMenuItem",
    "async_get_picture_settings",
    "async_get_sound_settings",
    "async_set_backlight",
    "async_set_bass",
    "async_set_brightness",
    "async_set_color",
    "async_set_contrast",
    "async_set_picture_mode",
    "async_set_picture_setting",
    "async_set_sharpness",
    "async_set_sound_mode",
    "async_set_sound_setting",
    "async_set_treble",
    "find_menu_item_by_name",
    "parse_settings_payload",
]


def _build_setting_set_payload(menu_id: int, menu_value: str | int | float) -> str:
    """Build RemoteNOW-compatible set_value payload for picture/sound settings."""
    if isinstance(menu_value, bool):
        typed_value: int | str = int(menu_value)
        value_type = "int"
    elif isinstance(menu_value, int):
        typed_value = menu_value
        value_type = "int"
    elif isinstance(menu_value, float) and menu_value.is_integer():
        typed_value = int(menu_value)
        value_type = "int"
    else:
        raw_str = str(menu_value).strip()
        if raw_str.lstrip("-").isdigit() and raw_str not in ("", "-"):
            typed_value = int(raw_str)
            value_type = "int"
        else:
            typed_value = str(menu_value)
            value_type = "string"

    return json.dumps(
        {
            "action": "set_value",
            "menu_id": int(menu_id),
            "menu_value": typed_value,
            "menu_value_type": value_type,
        }
    )


async def async_get_picture_settings(client: _ClientAttrBase) -> None:
    """Requests current picture settings menu information from the TV asynchronously."""
    if client.connected and client.mqtt_client:
        payload = json.dumps({"action": "get_menu_info"})
        await client.async_publish(f"{client.topics.ui}actions/picturesetting", payload)
        await client.async_publish(f"{client.topics.platform}actions/picturesetting", payload)


async def async_set_picture_setting(client: _ClientAttrBase, menu_id: int, menu_value: str | int | float) -> bool:
    """Changes a specific picture setting value asynchronously."""
    if client.connected and client.mqtt_client:
        payload = _build_setting_set_payload(menu_id, menu_value)
        res = await client.async_publish(f"{client.topics.platform}actions/picturesetting", payload)
        if res and int(menu_id) in client.picture_settings:
            client.picture_settings[int(menu_id)].value = menu_value
        return res
    return False


async def async_set_picture_mode(client: _ClientAttrBase, mode: str) -> bool:
    """Sets the TV picture mode preset asynchronously."""
    pm_item = find_menu_item_by_name(client.picture_settings, "Picture Mode", DEFAULT_MENU_ID_PICTURE_MODE)
    menu_id = pm_item.menu_id if pm_item else DEFAULT_MENU_ID_PICTURE_MODE
    res = await client.async_set_picture_setting(menu_id, mode)
    if res:
        client.picture_mode = mode
    return res


async def _async_set_numeric_setting(
    client: _ClientAttrBase,
    settings_store: dict[int, Any] | list[Any],
    *,
    is_sound: bool,
    target_name: str,
    default_id: int,
    client_attr: str,
    level: int,
) -> bool:
    item = find_menu_item_by_name(settings_store, target_name, default_id)
    menu_id = item.menu_id if item else default_id
    min_val = int(item.min_value) if item and isinstance(item.min_value, (int, float)) else 0
    max_val = int(item.max_value) if item and isinstance(item.max_value, (int, float)) else 100
    if min_val > max_val:
        min_val, max_val = 0, 100
    clamped = max(min_val, min(max_val, int(level)))
    setter = client.async_set_sound_setting if is_sound else client.async_set_picture_setting
    res = await setter(menu_id, clamped)
    if res:
        setattr(client, client_attr, clamped)
    return res


async def async_set_backlight(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV backlight level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.picture_settings,
        is_sound=False,
        target_name="Backlight",
        default_id=DEFAULT_MENU_ID_BACKLIGHT,
        client_attr="backlight",
        level=level,
    )


async def async_set_brightness(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV brightness level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.picture_settings,
        is_sound=False,
        target_name="Brightness",
        default_id=DEFAULT_MENU_ID_BRIGHTNESS,
        client_attr="brightness",
        level=level,
    )


async def async_set_contrast(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV contrast level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.picture_settings,
        is_sound=False,
        target_name="Contrast",
        default_id=DEFAULT_MENU_ID_CONTRAST,
        client_attr="contrast",
        level=level,
    )


async def async_set_color(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV color level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.picture_settings,
        is_sound=False,
        target_name="Color",
        default_id=DEFAULT_MENU_ID_COLOR,
        client_attr="color",
        level=level,
    )


async def async_set_sharpness(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV sharpness level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.picture_settings,
        is_sound=False,
        target_name="Sharpness",
        default_id=DEFAULT_MENU_ID_SHARPNESS,
        client_attr="sharpness",
        level=level,
    )


async def async_get_sound_settings(client: _ClientAttrBase) -> None:
    """Requests current sound settings menu information from the TV asynchronously."""
    if client.connected and client.mqtt_client:
        await client.async_publish(
            f"{client.topics.platform}actions/soundsetting",
            json.dumps({"action": "get_menu_info"}),
        )


async def async_set_sound_setting(client: _ClientAttrBase, menu_id: int, menu_value: str | int | float) -> bool:
    """Changes a specific sound setting value asynchronously."""
    if client.connected and client.mqtt_client:
        payload = _build_setting_set_payload(menu_id, menu_value)
        res = await client.async_publish(f"{client.topics.platform}actions/soundsetting", payload)
        if res and int(menu_id) in client.sound_settings:
            client.sound_settings[int(menu_id)].value = menu_value
        return res
    return False


async def async_set_sound_mode(client: _ClientAttrBase, mode: str) -> bool:
    """Sets the TV sound mode preset asynchronously."""
    sm_item = find_menu_item_by_name(client.sound_settings, "Sound Mode", DEFAULT_MENU_ID_SOUND_MODE)
    menu_id = sm_item.menu_id if sm_item else DEFAULT_MENU_ID_SOUND_MODE
    res = await client.async_set_sound_setting(menu_id, mode)
    if res:
        client.sound_mode = mode
    return res


async def async_set_bass(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV bass level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.sound_settings,
        is_sound=True,
        target_name="Bass",
        default_id=DEFAULT_MENU_ID_BASS,
        client_attr="bass",
        level=level,
    )


async def async_set_treble(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV treble level asynchronously."""
    return await _async_set_numeric_setting(
        client,
        client.sound_settings,
        is_sound=True,
        target_name="Treble",
        default_id=DEFAULT_MENU_ID_TREBLE,
        client_attr="treble",
        level=level,
    )
