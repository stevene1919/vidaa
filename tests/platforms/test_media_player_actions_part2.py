"""Tests for Hisense VIDAA media player actions and controls."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.media_player import VidaaMediaPlayer


@pytest.mark.anyio
async def test_media_player_action_exceptions_on_auth_failed(mock_client, mock_entry):
    """Test media player raises auth_required when client.auth_failed is True."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mock_client.auth_failed = True
    mock_client.connected = False

    # 1. async_turn_on raises auth_required
    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_turn_on()
    assert exc_info.value.translation_key == "auth_required"

    # 2. async_turn_off raises auth_required
    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_turn_off()
    assert exc_info.value.translation_key == "auth_required"

    # 3. async_set_volume_level raises auth_required
    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_set_volume_level(0.5)
    assert exc_info.value.translation_key == "auth_required"


@pytest.mark.anyio
async def test_media_player_turn_on_failed_wol(mock_client, mock_entry):
    """Test media player raises turn_on_failed when client.async_turn_on returns False."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mock_client.auth_failed = False
    mock_client.async_turn_on = AsyncMock(return_value=False)

    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_turn_on()
    assert exc_info.value.translation_key == "turn_on_failed"


@pytest.mark.anyio
async def test_media_player_actions_raise_when_tv_off(mock_client, mock_entry):
    """Test media player actions raise device_off when TV is in standby/off."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mock_client.connected = True
    mock_client.is_on = False

    # 1. async_turn_off is a safe no-op when already off
    await mp.async_turn_off()
    mock_client.async_send_key.assert_not_called()

    # 2. Volume actions raise device_off
    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_set_volume_level(0.5)
    assert exc_info.value.translation_key == "device_off"

    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_volume_up()
    assert exc_info.value.translation_key == "device_off"

    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_volume_down()
    assert exc_info.value.translation_key == "device_off"

    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_mute_volume(True)
    assert exc_info.value.translation_key == "device_off"

    # 3. Transport controls raise device_off
    for action in (
        mp.async_media_play,
        mp.async_media_pause,
        mp.async_media_stop,
        mp.async_media_next_track,
        mp.async_media_previous_track,
    ):
        with pytest.raises(HomeAssistantError) as exc_info:
            await action()
        assert exc_info.value.translation_key == "device_off"

    # 4. Sound mode selection raises device_off
    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_select_sound_mode("Theater")
    assert exc_info.value.translation_key == "device_off"


@pytest.mark.anyio
async def test_media_player_turn_on_targets_both_primary_and_secondary_mac(mock_client, mock_entry):
    """Test async_turn_on collects both primary MAC and secondary MAC for WoL broadcast."""
    from types import MappingProxyType

    mock_entry.data = MappingProxyType(
        {**mock_entry.data, "mac_address": "e8:51:77:aa:bb:cc", "secondary_mac_address": "e4:3b:c9:aa:bb:cc"}
    )
    mock_entry.options = MappingProxyType({**mock_entry.options, "enable_wol": True})

    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mp.hass = MagicMock(spec=HomeAssistant)

    mock_client.async_turn_on = AsyncMock(return_value=True)

    await mp.async_turn_on()

    mock_client.async_turn_on.assert_awaited_once_with(["e8:51:77:aa:bb:cc", "e4:3b:c9:aa:bb:cc"])


@pytest.mark.anyio
async def test_media_player_select_source_auto_wakes_and_handles_wake_failure(mock_client, mock_entry):
    """Test async_select_source attempts turn_on when TV is off, and raises turn_on_failed if wake times out."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mp.hass = MagicMock(spec=HomeAssistant)
    mock_client.connected = False
    mock_client.is_on = False
    mock_client.async_turn_on = AsyncMock(return_value=True)
    mock_client.async_wait_until_awake = AsyncMock(return_value=False)

    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_select_source("HDMI 1")
    assert exc_info.value.translation_key == "turn_on_failed"
    mock_client.async_turn_on.assert_awaited_once()


@pytest.mark.anyio
async def test_media_player_play_media_auto_wakes_and_handles_wake_failure(mock_client, mock_entry):
    """Test async_play_media attempts turn_on when TV is off, and raises turn_on_failed if wake times out."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mp.hass = MagicMock(spec=HomeAssistant)
    mock_client.connected = False
    mock_client.is_on = False
    mock_client.async_turn_on = AsyncMock(return_value=True)
    mock_client.async_wait_until_awake = AsyncMock(return_value=False)

    with pytest.raises(HomeAssistantError) as exc_info:
        await mp.async_play_media("app", "Netflix")
    assert exc_info.value.translation_key == "turn_on_failed"
    mock_client.async_turn_on.assert_awaited_once()


@pytest.mark.anyio
async def test_media_player_turn_on_skips_wol_when_disabled(mock_client, mock_entry):
    """Disabling enable_wol passes an empty MAC target list instead of falling back to defaults."""
    from types import MappingProxyType

    mock_entry.data = MappingProxyType(
        {**mock_entry.data, "mac_address": "e8:51:77:aa:bb:cc", "secondary_mac_address": "e4:3b:c9:aa:bb:cc"}
    )
    mock_entry.options = MappingProxyType({**mock_entry.options, "enable_wol": False})

    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mp.hass = MagicMock(spec=HomeAssistant)
    mock_client.async_turn_on = AsyncMock(return_value=True)

    await mp.async_turn_on()

    mock_client.async_turn_on.assert_awaited_once_with([])
