"""Device info, volume, picture, and sound state updaters for VIDAA Smart TV."""

from __future__ import annotations

import contextlib
import time
from typing import TYPE_CHECKING, Any

from .settings import (
    DEFAULT_MENU_ID_BACKLIGHT,
    DEFAULT_MENU_ID_BASS,
    DEFAULT_MENU_ID_BRIGHTNESS,
    DEFAULT_MENU_ID_COLOR,
    DEFAULT_MENU_ID_CONTRAST,
    DEFAULT_MENU_ID_PICTURE_MODE,
    DEFAULT_MENU_ID_SHARPNESS,
    DEFAULT_MENU_ID_SOUND_MODE,
    DEFAULT_MENU_ID_TREBLE,
    parse_settings_payload,
)

if TYPE_CHECKING:
    from ..protocol._types import _ClientAttrBase


def apply_device_info_update(client: _ClientAttrBase, data: Any) -> None:
    """Updates client device information attributes from TV device info payload."""
    if not isinstance(data, dict):
        return

    name = (
        data.get("devicename")
        or data.get("device_name")
        or data.get("friendly_name")
        or data.get("tv_name")
        or data.get("name")
    )
    if name and str(name).strip() and str(name).strip() != "Renderer":
        client.device_name = str(name).strip()

    model = (
        data.get("model_name")
        or data.get("model_code")
        or data.get("tv_model")
        or data.get("model")
        or data.get("modelNumber")
    )
    if model and str(model).strip():
        client.model_name = str(model).strip()

    manufacturer_name = data.get("manufacturer") or data.get("brand") or data.get("brand_name") or data.get("vendor")
    if manufacturer_name and str(manufacturer_name).strip():
        m_str = str(manufacturer_name).strip()
        from ..const import BRAND_MAP, GENERIC_MANUFACTURERS

        if m_str.lower() not in GENERIC_MANUFACTURERS:
            client.manufacturer = BRAND_MAP.get(m_str.lower(), m_str)

    firmware_version = (
        data.get("firmware_version")
        or data.get("sw_version")
        or data.get("tv_version")
        or data.get("uVersion")
        or data.get("version")
    )
    if firmware_version and str(firmware_version).strip():
        client.firmware_version = str(firmware_version).strip()

    mac_eth = data.get("eth0") or data.get("mac_eth") or data.get("mac_ethernet")
    if mac_eth and str(mac_eth).strip():
        cleaned_eth = str(mac_eth).replace(":", "").replace("-", "").lower().strip()
        if len(cleaned_eth) == 12:
            client.mac_ethernet = ":".join(cleaned_eth[i : i + 2] for i in range(0, 12, 2))

    mac_wifi = data.get("wlan0") or data.get("mac_wifi") or data.get("mac_wlan")
    if mac_wifi and str(mac_wifi).strip():
        cleaned_wifi = str(mac_wifi).replace(":", "").replace("-", "").lower().strip()
        if len(cleaned_wifi) == 12:
            client.mac_wifi = ":".join(cleaned_wifi[i : i + 2] for i in range(0, 12, 2))

    fake_sleep_val = data.get("fake_sleep")
    if fake_sleep_val in (0, "0", False):
        if getattr(client, "state", "off") in ("off", ""):
            client.state = "on"
            client._last_wake_time = time.time()
    elif "fake_sleep_state" in data:
        sleep_state = data["fake_sleep_state"]
        if sleep_state in (0, "0", False):
            client.state = "off"
            client._last_standby_time = time.time()
        elif sleep_state in (1, "1", True) and getattr(client, "state", "off") in ("off", ""):
            client.state = "on"
            client._last_wake_time = time.time()
    if hasattr(client, "_update_wake_event"):
        client._update_wake_event()


def apply_volume_update(client: _ClientAttrBase, data: Any) -> None:
    """Updates client volume and mute attributes from TV volume payload."""
    if not isinstance(data, dict):
        return

    volume_type = data.get("volume_type")
    if volume_type in (0, "0", 1, "1", None):
        if "volume_value" in data:
            with contextlib.suppress(ValueError, TypeError):
                client.volume = int(data["volume_value"])
        elif "volume" in data:
            with contextlib.suppress(ValueError, TypeError):
                client.volume = int(data["volume"])

    if volume_type in (2, "2"):
        if "volume_value" in data:
            client.muted = bool(data["volume_value"] in (1, "1", True))
        elif "is_mute" in data:
            client.muted = bool(data["is_mute"] in (1, "1", True))
        elif "muted" in data:
            client.muted = bool(data["muted"])
    elif "is_mute" in data:
        client.muted = bool(data["is_mute"] in (1, "1", True))
    elif "muted" in data:
        client.muted = bool(data["muted"])


def _upsert_setting_item(settings_store: dict[int, Any] | list[Any], item: Any) -> Any:
    """Insert or update a parsed picture/sound setting item in the client store."""
    existing = None
    if isinstance(settings_store, dict):
        existing = settings_store.get(item.menu_id)
    elif isinstance(settings_store, list):
        for it in settings_store:
            if getattr(it, "menu_id", None) == item.menu_id:
                existing = it
                break

    if existing is not None:
        existing.value = item.value
        if item.options:
            existing.options = item.options
        if item.min_value is not None:
            existing.min_value = item.min_value
        if item.max_value is not None:
            existing.max_value = item.max_value
        if item.step is not None:
            existing.step = item.step
        if existing.name.startswith("Menu_") or not item.name.startswith("Menu_"):
            existing.name = item.name
        return existing

    if isinstance(settings_store, dict):
        settings_store[item.menu_id] = item
    elif isinstance(settings_store, list):
        settings_store.append(item)
    return item


def apply_picture_update(client: _ClientAttrBase, data: Any) -> None:
    """Updates client picture settings from TV picture settings payload."""
    for item in parse_settings_payload(data):
        target_item = _upsert_setting_item(client.picture_settings, item)
        name_clean = target_item.name.lower()
        menu_id = target_item.menu_id
        if "mode" in name_clean or menu_id == DEFAULT_MENU_ID_PICTURE_MODE:
            client.picture_mode = str(target_item.value)
        elif "backlight" in name_clean or menu_id == DEFAULT_MENU_ID_BACKLIGHT:
            with contextlib.suppress(ValueError, TypeError):
                client.backlight = int(target_item.value)
        elif "brightness" in name_clean or menu_id == DEFAULT_MENU_ID_BRIGHTNESS:
            with contextlib.suppress(ValueError, TypeError):
                client.brightness = int(target_item.value)
        elif "contrast" in name_clean or menu_id == DEFAULT_MENU_ID_CONTRAST:
            with contextlib.suppress(ValueError, TypeError):
                client.contrast = int(target_item.value)
        elif "color" in name_clean or "colour" in name_clean or menu_id == DEFAULT_MENU_ID_COLOR:
            with contextlib.suppress(ValueError, TypeError):
                client.color = int(target_item.value)
        elif "sharpness" in name_clean or menu_id == DEFAULT_MENU_ID_SHARPNESS:
            with contextlib.suppress(ValueError, TypeError):
                client.sharpness = int(target_item.value)


def apply_sound_update(client: _ClientAttrBase, data: Any) -> None:
    """Updates client sound settings from TV sound settings payload."""
    for item in parse_settings_payload(data):
        target_item = _upsert_setting_item(client.sound_settings, item)
        name_clean = target_item.name.lower()
        menu_id = target_item.menu_id
        if "mode" in name_clean or menu_id == DEFAULT_MENU_ID_SOUND_MODE:
            client.sound_mode = str(target_item.value)
        elif "bass" in name_clean or menu_id == DEFAULT_MENU_ID_BASS:
            with contextlib.suppress(ValueError, TypeError):
                client.bass = int(target_item.value)
        elif "treble" in name_clean or menu_id == DEFAULT_MENU_ID_TREBLE:
            with contextlib.suppress(ValueError, TypeError):
                client.treble = int(target_item.value)
