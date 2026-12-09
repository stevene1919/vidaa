"""Picture and Sound setting data structures, menu parsers, and constants for VIDAA Smart TV."""

from __future__ import annotations

import json
import logging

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
    "async_set_brightness",
    "async_set_contrast",
    "async_set_picture_mode",
    "async_set_picture_setting",
    "async_set_sound_mode",
    "async_set_sound_setting",
    "find_menu_item_by_name",
    "parse_settings_payload",
]


async def async_get_picture_settings(client: _ClientAttrBase) -> None:
    """Requests current picture settings menu information from the TV asynchronously."""
    if client.connected and client.mqtt_client:
        await client.async_publish(
            f"{client.topics.platform}actions/picturesetting",
            json.dumps({"action": "get_menu_info"}),
        )


async def async_set_picture_setting(client: _ClientAttrBase, menu_id: int, menu_value: str | int | float) -> bool:
    """Changes a specific picture setting value asynchronously."""
    if client.connected and client.mqtt_client:
        payload = json.dumps(
            {
                "action": "notify_value_changed",
                "menu_id": int(menu_id),
                "menu_value": str(menu_value),
            }
        )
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


async def async_set_backlight(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV backlight level (0–100) asynchronously."""
    bl_item = find_menu_item_by_name(client.picture_settings, "Backlight", DEFAULT_MENU_ID_BACKLIGHT)
    menu_id = bl_item.menu_id if bl_item else DEFAULT_MENU_ID_BACKLIGHT
    clamped = max(0, min(100, int(level)))
    res = await client.async_set_picture_setting(menu_id, clamped)
    if res:
        client.backlight = clamped
    return res


async def async_set_brightness(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV brightness level (0–100) asynchronously."""
    br_item = find_menu_item_by_name(client.picture_settings, "Brightness", DEFAULT_MENU_ID_BRIGHTNESS)
    menu_id = br_item.menu_id if br_item else DEFAULT_MENU_ID_BRIGHTNESS
    clamped = max(0, min(100, int(level)))
    res = await client.async_set_picture_setting(menu_id, clamped)
    if res:
        client.brightness = clamped
    return res


async def async_set_contrast(client: _ClientAttrBase, level: int) -> bool:
    """Sets the TV contrast level (0–100) asynchronously."""
    ct_item = find_menu_item_by_name(client.picture_settings, "Contrast", DEFAULT_MENU_ID_CONTRAST)
    menu_id = ct_item.menu_id if ct_item else DEFAULT_MENU_ID_CONTRAST
    clamped = max(0, min(100, int(level)))
    res = await client.async_set_picture_setting(menu_id, clamped)
    if res:
        client.contrast = clamped
    return res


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
        payload = json.dumps(
            {
                "action": "notify_value_changed",
                "menu_id": int(menu_id),
                "menu_value": str(menu_value),
            }
        )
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
