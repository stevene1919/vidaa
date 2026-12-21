"""Unit tests for extra probed picture and sound calibration number sliders."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.const import CONF_ENABLE_PICTURE_CONTROLS, CONF_ENABLE_SOUND_CONTROLS
from custom_components.vidaa.number import (
    VidaaBassNumber,
    VidaaColorNumber,
    VidaaSharpnessNumber,
    VidaaTrebleNumber,
    async_setup_entry,
)
from custom_components.vidaa.tv.settings import SettingMenuItem, async_set_bass, async_set_color
from custom_components.vidaa.tv.state_updates import apply_picture_update, apply_sound_update


def test_apply_picture_and_sound_updates_for_extra_sliders(mock_client) -> None:
    """Picture and sound menu updates populate color, sharpness, bass, and treble."""
    mock_client.picture_settings = {}
    mock_client.sound_settings = {}

    apply_picture_update(
        mock_client,
        {
            "menu_info": [
                {"menu_id": 95, "menu_name": "Color", "menu_value": 55, "min_value": 0, "max_value": 100},
                {"menu_id": 96, "menu_name": "Sharpness", "menu_value": 25, "min_value": 0, "max_value": 50},
            ]
        },
    )
    assert mock_client.color == 55
    assert mock_client.sharpness == 25

    apply_sound_update(
        mock_client,
        {
            "menu_info": [
                {"menu_id": 2, "menu_name": "Bass", "menu_value": 4, "min_value": -10, "max_value": 10},
                {"menu_id": 3, "menu_name": "Treble", "menu_value": -2, "min_value": -10, "max_value": 10},
            ]
        },
    )
    assert mock_client.bass == 4
    assert mock_client.treble == -2


@pytest.mark.anyio
async def test_settings_clamp_to_probed_bounds(mock_client) -> None:
    """async_set_color and async_set_bass clamp to probed min/max range."""
    mock_client.picture_settings = {95: SettingMenuItem(95, "Color", 50, min_value=0, max_value=100)}
    mock_client.sound_settings = {2: SettingMenuItem(2, "Bass", 0, min_value=-10, max_value=10)}
    mock_client.async_set_picture_setting = AsyncMock(return_value=True)
    mock_client.async_set_sound_setting = AsyncMock(return_value=True)

    await async_set_color(mock_client, 150)
    mock_client.async_set_picture_setting.assert_awaited_with(95, 100)

    await async_set_bass(mock_client, -25)
    mock_client.async_set_sound_setting.assert_awaited_with(2, -10)


@pytest.mark.anyio
async def test_probed_number_entities_disabled_by_default_and_dynamic(mock_client, mock_entry, monkeypatch) -> None:
    """Probed Color/Sharpness/Bass/Treble sliders are disabled by default and added dynamically."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    mock_reg = MagicMock()
    mock_reg.async_get_entity_id.return_value = None
    monkeypatch.setattr("homeassistant.helpers.entity_registry.async_get", lambda _h: mock_reg)

    callbacks: dict[str, list] = {}
    mock_client.register_picture_callback = lambda cb: callbacks.setdefault("pic", []).append(cb)
    mock_client.unregister_picture_callback = lambda cb: callbacks.get("pic", []).remove(cb)
    mock_client.register_sound_callback = lambda cb: callbacks.setdefault("snd", []).append(cb)
    mock_client.unregister_sound_callback = lambda cb: callbacks.get("snd", []).remove(cb)

    mock_client.picture_settings = {95: SettingMenuItem(95, "Color", 50)}
    mock_client.sound_settings = {}
    mock_entry.options = {CONF_ENABLE_PICTURE_CONTROLS: True, CONF_ENABLE_SOUND_CONTROLS: True}

    added: list = []
    await async_setup_entry(hass, mock_entry, added.extend)
    assert [type(e) for e in added] == [
        type(added[0]),
        type(added[1]),
        type(added[2]),
        VidaaColorNumber,
    ]
    assert added[3].entity_registry_enabled_default is False

    # Simulate later probe discovering Sharpness, Bass, and Treble
    mock_client.picture_settings[96] = SettingMenuItem(96, "Sharpness", 20, min_value=0, max_value=50, step=5)
    mock_client.sound_settings[2] = SettingMenuItem(2, "Bass", 3, min_value=-10, max_value=10)
    mock_client.sound_settings[3] = SettingMenuItem(3, "Treble", 1, min_value=-10, max_value=10)
    callbacks["pic"][0]({})
    callbacks["snd"][0]({})

    added_types = [type(e) for e in added]
    assert VidaaSharpnessNumber in added_types
    assert VidaaBassNumber in added_types
    assert VidaaTrebleNumber in added_types

    sharp = next(e for e in added if isinstance(e, VidaaSharpnessNumber))
    assert sharp.native_max_value == 50.0
    assert sharp.native_step == 5.0
