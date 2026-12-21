"""Number platform for VIDAA Smart TV integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from homeassistant.components.number import NumberEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import VidaaClient
from .const import (
    CONF_ENABLE_PICTURE_CONTROLS,
    CONF_ENABLE_SOUND_CONTROLS,
    DEFAULT_ENABLE_PICTURE_CONTROLS,
    DEFAULT_ENABLE_SOUND_CONTROLS,
    DOMAIN,
    LEGACY_DOMAIN,
)
from .number_entities import (
    HisenseVidaaBacklightNumber,
    HisenseVidaaBaseNumber,
    HisenseVidaaBrightnessNumber,
    HisenseVidaaContrastNumber,
    VidaaBacklightNumber,
    VidaaBaseNumber,
    VidaaBassNumber,
    VidaaBrightnessNumber,
    VidaaColorNumber,
    VidaaContrastNumber,
    VidaaSharpnessNumber,
    VidaaTrebleNumber,
)
from .tv.settings import find_menu_item_by_name

if TYPE_CHECKING:
    from . import VidaaConfigEntry

__all__ = [
    "PARALLEL_UPDATES",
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
    "async_setup_entry",
]

PARALLEL_UPDATES = 0

_PICTURE_SUFFIXES: tuple[str, ...] = ("backlight", "brightness", "contrast", "color", "sharpness")
_SOUND_SUFFIXES: tuple[str, ...] = ("bass", "treble")
_PROBED_PICTURE_CLASSES: tuple[type[VidaaBaseNumber], ...] = (VidaaColorNumber, VidaaSharpnessNumber)
_PROBED_SOUND_CLASSES: tuple[type[VidaaBaseNumber], ...] = (VidaaBassNumber, VidaaTrebleNumber)


def _is_probed_or_registered(
    client: VidaaClient,
    entry_id: str,
    entity_reg: Any,
    cls: type[VidaaBaseNumber],
) -> bool:
    store_attr = "sound_settings" if cls._setting_category == "sound" else "picture_settings"
    settings_store = getattr(client, store_attr, None)
    if isinstance(settings_store, (list, dict)) and settings_store:
        for name in cls._menu_names:
            if find_menu_item_by_name(settings_store, name) is not None:
                return True
    unique_id = f"{entry_id}_{cls._setting_suffix}"
    return any(entity_reg.async_get_entity_id("number", dom, unique_id) is not None for dom in (DOMAIN, LEGACY_DOMAIN))


def _remove_disabled_numbers(entity_reg: Any, entry_id: str, suffixes: tuple[str, ...]) -> None:
    for suffix in suffixes:
        unique_id = f"{entry_id}_{suffix}"
        for domain in (DOMAIN, LEGACY_DOMAIN):
            if entity_id := entity_reg.async_get_entity_id("number", domain, unique_id):
                entity_reg.async_remove(entity_id)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: VidaaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the VIDAA number platform."""
    client: VidaaClient = config_entry.runtime_data.client
    enable_picture = config_entry.options.get(CONF_ENABLE_PICTURE_CONTROLS, DEFAULT_ENABLE_PICTURE_CONTROLS)
    enable_sound = config_entry.options.get(CONF_ENABLE_SOUND_CONTROLS, DEFAULT_ENABLE_SOUND_CONTROLS)

    entity_reg = er.async_get(hass)
    if not enable_picture:
        _remove_disabled_numbers(entity_reg, config_entry.entry_id, _PICTURE_SUFFIXES)
    if not enable_sound:
        _remove_disabled_numbers(entity_reg, config_entry.entry_id, _SOUND_SUFFIXES)
    if not enable_picture and not enable_sound:
        return

    added_suffixes: set[str] = set()
    entities: list[NumberEntity] = []
    if enable_picture:
        for base_cls in (VidaaBacklightNumber, VidaaBrightnessNumber, VidaaContrastNumber):
            added_suffixes.add(base_cls._setting_suffix)
            entities.append(base_cls(client=client, entry=config_entry))
        for extra_cls in _PROBED_PICTURE_CLASSES:
            if _is_probed_or_registered(client, config_entry.entry_id, entity_reg, extra_cls):
                added_suffixes.add(extra_cls._setting_suffix)
                entities.append(extra_cls(client=client, entry=config_entry))

    if enable_sound:
        for sound_cls in _PROBED_SOUND_CLASSES:
            if _is_probed_or_registered(client, config_entry.entry_id, entity_reg, sound_cls):
                added_suffixes.add(sound_cls._setting_suffix)
                entities.append(sound_cls(client=client, entry=config_entry))

    if entities:
        async_add_entities(entities)

    def _discover_new(classes: tuple[type[VidaaBaseNumber], ...]) -> None:
        new_entities: list[NumberEntity] = []
        for cls in classes:
            if cls._setting_suffix in added_suffixes:
                continue
            if _is_probed_or_registered(client, config_entry.entry_id, entity_reg, cls):
                added_suffixes.add(cls._setting_suffix)
                new_entities.append(cls(client=client, entry=config_entry))
        if new_entities:
            async_add_entities(new_entities)

    if enable_picture and hasattr(client, "register_picture_callback"):

        def _on_pic(_data: Any) -> None:
            _discover_new(_PROBED_PICTURE_CLASSES)

        client.register_picture_callback(_on_pic)
        config_entry.async_on_unload(lambda: client.unregister_picture_callback(_on_pic))

    if enable_sound and hasattr(client, "register_sound_callback"):

        def _on_snd(_data: Any) -> None:
            _discover_new(_PROBED_SOUND_CLASSES)

        client.register_sound_callback(_on_snd)
        config_entry.async_on_unload(lambda: client.unregister_sound_callback(_on_snd))
