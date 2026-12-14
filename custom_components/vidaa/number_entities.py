"""Number entity definitions for VIDAA Smart TV picture and sound calibration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Literal

from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.exceptions import HomeAssistantError

from .const import DOMAIN
from .entity import VidaaEntity
from .helpers import check_client_command_readiness
from .tv.settings import (
    DEFAULT_MENU_ID_BACKLIGHT,
    DEFAULT_MENU_ID_BASS,
    DEFAULT_MENU_ID_BRIGHTNESS,
    DEFAULT_MENU_ID_COLOR,
    DEFAULT_MENU_ID_CONTRAST,
    DEFAULT_MENU_ID_SHARPNESS,
    DEFAULT_MENU_ID_TREBLE,
    SettingMenuItem,
    find_menu_item_by_name,
)

if TYPE_CHECKING:
    from . import VidaaConfigEntry
    from .client import VidaaClient

__all__ = [
    "HisenseVidaaBacklightNumber",
    "HisenseVidaaBaseNumber",
    "HisenseVidaaBrightnessNumber",
    "HisenseVidaaContrastNumber",
    "VidaaBacklightNumber",
    "VidaaBaseNumber",
    "VidaaBassNumber",
    "VidaaBrightnessNumber",
    "VidaaColorNumber",
    "VidaaContrastNumber",
    "VidaaSharpnessNumber",
    "VidaaTrebleNumber",
]


class VidaaBaseNumber(VidaaEntity, NumberEntity):
    """Base number entity for VIDAA TV picture and sound calibration."""

    _attr_native_min_value = 0
    _attr_native_max_value = 100
    _attr_native_step = 1
    _attr_mode = NumberMode.SLIDER

    _setting_suffix: str = ""
    _setting_attr: str = ""
    _setter_name: str = ""
    _menu_names: tuple[str, ...] = ()
    _default_menu_id: int = 0
    _setting_category: Literal["picture", "sound"] = "picture"
    _default_value: float = 50.0
    _error_translation_key: str = "set_picture_setting_failed"

    def __init__(self, client: VidaaClient, entry: VidaaConfigEntry) -> None:
        super().__init__(client=client, entry=entry)
        if self._setting_suffix:
            self._attr_unique_id = f"{self._entry_id}_{self._setting_suffix}"
        self._value = self._default_value
        self._update_value_from_client()

    @property
    def unique_id(self) -> str | None:
        return self._attr_unique_id

    @property
    def available(self) -> bool:
        """Return True if entity is available."""
        return super().available and bool(self._client and self._client.connected)

    def _find_menu_item(self) -> SettingMenuItem | None:
        store_attr = "sound_settings" if self._setting_category == "sound" else "picture_settings"
        settings_store = getattr(self._client, store_attr, None)
        if not isinstance(settings_store, (list, dict)) or not settings_store:
            return None
        for name in self._menu_names:
            if item := find_menu_item_by_name(settings_store, name, self._default_menu_id):
                return item
        return None

    @property
    def native_min_value(self) -> float:
        item = self._find_menu_item()
        if item is not None and isinstance(item.min_value, (int, float)):
            return float(item.min_value)
        return float(self._attr_native_min_value)

    @property
    def native_max_value(self) -> float:
        item = self._find_menu_item()
        if item is not None and isinstance(item.max_value, (int, float)):
            return float(item.max_value)
        return float(self._attr_native_max_value)

    @property
    def native_step(self) -> float:
        item = self._find_menu_item()
        if item is not None and isinstance(item.step, (int, float)) and item.step > 0:
            return float(item.step)
        return float(self._attr_native_step)

    @property
    def native_value(self) -> float | None:
        if self._setting_attr:
            val = getattr(self._client, self._setting_attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                return float(val)
        return self._value

    def _update_value_from_client(self) -> None:
        if self._setting_attr:
            val = getattr(self._client, self._setting_attr, None)
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                self._value = float(val)

    async def async_added_to_hass(self) -> None:
        if self._setting_category == "sound":
            self._client.register_sound_callback(self._handle_setting_update)
        else:
            self._client.register_picture_callback(self._handle_setting_update)
        self._client.register_connected_callback(self._handle_connection_change)
        self._client.register_disconnected_callback(self._handle_connection_change)
        self._client.register_auth_failed_callback(self._handle_connection_change)

    async def async_will_remove_from_hass(self) -> None:
        if self._setting_category == "sound":
            self._client.unregister_sound_callback(self._handle_setting_update)
        else:
            self._client.unregister_picture_callback(self._handle_setting_update)
        self._client.unregister_connected_callback(self._handle_connection_change)
        self._client.unregister_disconnected_callback(self._handle_connection_change)
        self._client.unregister_auth_failed_callback(self._handle_connection_change)

    def _handle_connection_change(self, *_args: Any) -> None:
        self._schedule_ha_update()

    def _handle_setting_update(self, _data: dict[str, Any]) -> None:
        self._update_value_from_client()
        self._schedule_ha_update()

    _handle_picture_update = _handle_setting_update
    _handle_sound_update = _handle_setting_update

    async def async_set_native_value(self, value: float) -> None:
        """Set new calibration slider level."""
        check_client_command_readiness(self._client, require_on=True)
        setter = getattr(self._client, self._setter_name)
        res = await setter(int(value))
        if res is False:
            raise HomeAssistantError(
                f"Failed to set {self._setting_suffix} to {value}: command delivery failed",
                translation_domain=DOMAIN,
                translation_key=self._error_translation_key,
                translation_placeholders={"menu_id": self._setting_suffix, "error": "command delivery failed"},
            )
        self._value = value
        self.async_write_ha_state()


class VidaaBacklightNumber(VidaaBaseNumber):
    """VIDAA Backlight Slider."""

    _attr_translation_key = "backlight"
    _setting_suffix = "backlight"
    _setting_attr = "backlight"
    _setter_name = "async_set_backlight"
    _menu_names = ("Backlight",)
    _default_menu_id = DEFAULT_MENU_ID_BACKLIGHT
    _default_value = 80.0


class VidaaBrightnessNumber(VidaaBaseNumber):
    """VIDAA Brightness Slider."""

    _attr_translation_key = "brightness"
    _setting_suffix = "brightness"
    _setting_attr = "brightness"
    _setter_name = "async_set_brightness"
    _menu_names = ("Brightness",)
    _default_menu_id = DEFAULT_MENU_ID_BRIGHTNESS


class VidaaContrastNumber(VidaaBaseNumber):
    """VIDAA Contrast Slider."""

    _attr_translation_key = "contrast"
    _setting_suffix = "contrast"
    _setting_attr = "contrast"
    _setter_name = "async_set_contrast"
    _menu_names = ("Contrast",)
    _default_menu_id = DEFAULT_MENU_ID_CONTRAST


class VidaaColorNumber(VidaaBaseNumber):
    """VIDAA Color Saturation Slider (disabled by default, created when probed)."""

    _attr_translation_key = "color"
    _attr_entity_registry_enabled_default = False
    _setting_suffix = "color"
    _setting_attr = "color"
    _setter_name = "async_set_color"
    _menu_names = ("Color", "Colour")
    _default_menu_id = DEFAULT_MENU_ID_COLOR


class VidaaSharpnessNumber(VidaaBaseNumber):
    """VIDAA Sharpness Slider (disabled by default, created when probed)."""

    _attr_translation_key = "sharpness"
    _attr_entity_registry_enabled_default = False
    _setting_suffix = "sharpness"
    _setting_attr = "sharpness"
    _setter_name = "async_set_sharpness"
    _menu_names = ("Sharpness",)
    _default_menu_id = DEFAULT_MENU_ID_SHARPNESS


class VidaaBassNumber(VidaaBaseNumber):
    """VIDAA Bass Slider (disabled by default, created when probed)."""

    _attr_translation_key = "bass"
    _attr_entity_registry_enabled_default = False
    _setting_suffix = "bass"
    _setting_attr = "bass"
    _setter_name = "async_set_bass"
    _menu_names = ("Bass",)
    _default_menu_id = DEFAULT_MENU_ID_BASS
    _setting_category = "sound"
    _error_translation_key = "set_sound_setting_failed"


class VidaaTrebleNumber(VidaaBaseNumber):
    """VIDAA Treble Slider (disabled by default, created when probed)."""

    _attr_translation_key = "treble"
    _attr_entity_registry_enabled_default = False
    _setting_suffix = "treble"
    _setting_attr = "treble"
    _setter_name = "async_set_treble"
    _menu_names = ("Treble",)
    _default_menu_id = DEFAULT_MENU_ID_TREBLE
    _setting_category = "sound"
    _error_translation_key = "set_sound_setting_failed"


HisenseVidaaBaseNumber = VidaaBaseNumber
HisenseVidaaBacklightNumber = VidaaBacklightNumber
HisenseVidaaBrightnessNumber = VidaaBrightnessNumber
HisenseVidaaContrastNumber = VidaaContrastNumber
