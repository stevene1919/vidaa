"""Tests for VIDAA Smart TV remote control entity."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.remote import (
    VidaaRemote,
)


@pytest.mark.anyio
async def test_remote_lifecycle_callbacks(mock_client, mock_entry):
    """Test remote entity registration and removal of client callbacks."""
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    rem.hass = MagicMock()
    rem.schedule_update_ha_state = MagicMock()

    await rem.async_added_to_hass()
    mock_client.register_connected_callback.assert_called_with(rem._handle_connected)
    mock_client.register_state_callback.assert_called_with(rem._handle_state_update)

    rem._handle_connected()
    rem._handle_disconnected()
    assert rem.schedule_update_ha_state.call_count == 2

    await rem.async_will_remove_from_hass()
    mock_client.unregister_connected_callback.assert_called_with(rem._handle_connected)
    mock_client.unregister_state_callback.assert_called_with(rem._handle_state_update)


@pytest.mark.anyio
async def test_remote_async_exec_helper(mock_client, mock_entry):
    """Test _async_exec helper with sync and async functions."""
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    assert await rem._async_exec(lambda: 42) == 42

    async def _coro(val):
        return val * 2

    assert await rem._async_exec(_coro, 21) == 42


@pytest.mark.anyio
async def test_remote_current_activity_when_off(mock_client, mock_entry):
    """Test current_activity returns None when TV is off."""
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    mock_client.is_on = False
    assert rem.current_activity is None


@pytest.mark.anyio
async def test_remote_turn_on_with_activity_and_secondary_mac(mock_client, mock_entry):
    """Test turn_on targets secondary MAC and launches activity."""
    mock_entry.options = {
        "enable_wol": True,
        "secondary_mac_address": "e8:51:77:00:11:22",
    }
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    rem.async_write_ha_state = MagicMock()
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.async_turn_on = AsyncMock(return_value=True)

    with patch("custom_components.vidaa.remote.async_execute_select_source", AsyncMock()) as mock_sel:
        await rem.async_turn_on(activity="Netflix")
        mock_client.async_turn_on.assert_awaited_once()
        woken_macs = mock_client.async_turn_on.await_args[0][0]
        assert "e8:51:77:00:11:22" in woken_macs
        mock_sel.assert_awaited_once()


@pytest.mark.anyio
async def test_remote_turn_on_with_activity_fails_to_wake(mock_client, mock_entry):
    """Test turn_on with activity raises if TV does not wake up in time."""
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    mock_client.connected = True
    mock_client.is_on = False
    mock_client.async_turn_on = AsyncMock(return_value=True)
    mock_client.async_wait_until_awake = AsyncMock(return_value=False)

    with pytest.raises(HomeAssistantError) as exc_info:
        await rem.async_turn_on(activity="HDMI 1")
    assert exc_info.value.translation_key == "turn_on_failed"


@pytest.mark.anyio
async def test_remote_turn_off_failure_raises(mock_client, mock_entry):
    """Test turn_off raises when async_turn_off returns False."""
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.async_turn_off = AsyncMock(return_value=False)

    with pytest.raises(HomeAssistantError) as exc_info:
        await rem.async_turn_off()
    assert exc_info.value.translation_key == "send_key_failed"


@pytest.mark.anyio
async def test_remote_send_command_edge_options_and_hold(mock_client, mock_entry):
    """Test send_command with invalid delay/repeat types and mute hold."""
    mock_entry.options = {
        "key_delay": "invalid_delay",
        "key_repeat": "invalid_repeat",
    }
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    mock_client.connected = True
    mock_client.is_on = True

    # 1. Invalid option types gracefully fall back without exception
    await rem.async_send_command(["up"], num_repeats="bad_num", delay_secs="bad_delay", hold_secs="bad_hold")
    assert mock_client.async_send_command.await_count == 1

    # 2. Hold secs on mute sends KEY_MUTE_LONG_PRESS
    mock_client.async_send_key.reset_mock()
    await rem.async_send_command(["mute"], hold_secs=0.5)
    mock_client.async_send_key.assert_awaited_with("KEY_MUTE_LONG_PRESS")

    # 3. Hold secs step failure raises send_key_failed
    mock_client.async_send_command = AsyncMock(return_value=False)
    with pytest.raises(HomeAssistantError) as exc_info:
        await rem.async_send_command(["left"], hold_secs=0.2)
    assert exc_info.value.translation_key == "send_key_failed"


@pytest.mark.anyio
async def test_remote_turn_on_skips_wol_when_disabled(mock_client, mock_entry):
    """Remote turn_on passes an empty MAC list when enable_wol is False."""
    mock_entry.data = {"mac_address": "e8:51:77:aa:bb:cc"}
    mock_entry.options = {"enable_wol": False}
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    rem.async_write_ha_state = MagicMock()
    mock_client.async_turn_on = AsyncMock(return_value=True)

    await rem.async_turn_on()

    mock_client.async_turn_on.assert_awaited_once_with([])


@pytest.mark.anyio
async def test_remote_turn_on_delegates_to_pluggable_action_and_selects_activity(mock_client, mock_entry):
    """Remote turn_on honors attached PluggableAction Turn On trigger and still launches activity."""
    from homeassistant.helpers.trigger import PluggableAction

    from custom_components.vidaa import VidaaData
    from custom_components.vidaa.triggers.turn_on import async_get_turn_on_trigger

    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    pluggable = PluggableAction()
    action_ran: list[bool] = []

    def _custom_action(variables, description, context=None):
        action_ran.append(True)
        mock_client.connected = True
        mock_client.is_on = True

    PluggableAction.async_attach_trigger(hass, async_get_turn_on_trigger("device_tv"), _custom_action, {})
    pluggable.async_register(hass, async_get_turn_on_trigger("device_tv"))

    mock_entry.runtime_data = VidaaData(
        client=mock_client,
        platforms=["remote"],
        options={},
        turn_on=pluggable,
    )
    mock_client.connected = True
    mock_client.is_on = False
    mock_client.async_turn_on = AsyncMock(return_value=True)

    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    rem.hass = hass
    rem.async_write_ha_state = MagicMock()

    with (
        patch("custom_components.vidaa.remote.async_execute_select_source", AsyncMock()) as mock_sel,
        patch("custom_components.vidaa.helpers.asyncio.sleep", AsyncMock()),
    ):
        await rem.async_turn_on(activity="Netflix")

    assert action_ran == [True]
    mock_client.async_turn_on.assert_not_awaited()
    mock_sel.assert_awaited_once()


@pytest.mark.anyio
async def test_remote_send_command_accepts_generator_with_repeats(mock_client, mock_entry):
    """Generators passed to async_send_command are materialized so power checks and repeats do not exhaust them."""
    rem = VidaaRemote(client=mock_client, entry=mock_entry)
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.async_send_command = AsyncMock(return_value=True)

    await rem.async_send_command((c for c in ("KEY_UP", "KEY_DOWN")), num_repeats=2, delay_secs=0)

    assert [call.args[0] for call in mock_client.async_send_command.await_args_list] == [
        "KEY_UP",
        "KEY_DOWN",
        "KEY_UP",
        "KEY_DOWN",
    ]
