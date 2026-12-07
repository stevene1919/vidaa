"""TV picture and sound settings action mixin for VIDAA Smart TV."""

from __future__ import annotations

from ..protocol._types import _ClientAttrBase
from .settings import (
    async_get_picture_settings,
    async_get_sound_settings,
    async_set_backlight,
    async_set_brightness,
    async_set_contrast,
    async_set_picture_mode,
    async_set_picture_setting,
    async_set_sound_mode,
    async_set_sound_setting,
)


class TvSettingsActionsMixin(_ClientAttrBase):
    """Mixin delegating picture calibration and sound mode configuration to settings handlers."""

    async def async_get_picture_settings(self) -> None:
        """Requests current picture settings menu information from the TV asynchronously."""
        await async_get_picture_settings(self)

    async def async_set_picture_setting(self, menu_id: int, menu_value: str | int | float) -> bool:
        """Changes a specific picture setting value asynchronously."""
        return await async_set_picture_setting(self, menu_id=menu_id, menu_value=menu_value)

    async def async_set_picture_mode(self, mode: str) -> bool:
        """Sets the TV picture mode preset asynchronously."""
        return await async_set_picture_mode(self, mode=mode)

    async def async_set_backlight(self, level: int) -> bool:
        """Sets the TV backlight level (0–100) asynchronously."""
        return await async_set_backlight(self, level=level)

    async def async_set_brightness(self, level: int) -> bool:
        """Sets the TV brightness level (0–100) asynchronously."""
        return await async_set_brightness(self, level=level)

    async def async_set_contrast(self, level: int) -> bool:
        """Sets the TV contrast level (0–100) asynchronously."""
        return await async_set_contrast(self, level=level)

    async def async_get_sound_settings(self) -> None:
        """Requests current sound settings menu information from the TV asynchronously."""
        await async_get_sound_settings(self)

    async def async_set_sound_setting(self, menu_id: int, menu_value: str | int | float) -> bool:
        """Changes a specific sound setting value asynchronously."""
        return await async_set_sound_setting(self, menu_id=menu_id, menu_value=menu_value)

    async def async_set_sound_mode(self, mode: str) -> bool:
        """Sets the TV sound mode preset asynchronously."""
        return await async_set_sound_mode(self, mode=mode)
