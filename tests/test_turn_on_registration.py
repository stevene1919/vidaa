"""Regression test for issue #88: empty PluggableAction must still be registered."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers.trigger import PluggableAction

from custom_components.vidaa import VidaaData
from custom_components.vidaa.media_player import VidaaMediaPlayer
from custom_components.vidaa.remote import VidaaRemote
from custom_components.vidaa.triggers.turn_on import async_get_turn_on_trigger


@pytest.mark.anyio
async def test_empty_pluggable_action_registered_on_add() -> None:
    """An empty (falsy) PluggableAction is registered so triggers can attach later."""
    client = MagicMock()
    client.connected = True
    client.is_on = False
    client.async_turn_on = AsyncMock()
    client.async_query_initial_state = AsyncMock()

    pluggable = PluggableAction()
    assert bool(pluggable) is False

    entry = MagicMock()
    entry.data = {}
    entry.options = {}
    entry.runtime_data = VidaaData(client=client, platforms=["media_player"], options={}, turn_on=pluggable)

    hass = MagicMock()
    hass.data = {}

    player = VidaaMediaPlayer(client, entry)
    player.hass = hass
    player.registry_entry = SimpleNamespace(device_id="device_tv")
    player.async_write_ha_state = MagicMock()

    await player.async_added_to_hass()

    ran: list[bool] = []
    PluggableAction.async_attach_trigger(
        hass,
        async_get_turn_on_trigger("device_tv"),
        lambda variables, description, context=None: ran.append(True),
        {},
    )
    assert bool(pluggable) is True

    await player.async_turn_on()
    assert ran == [True]
    client.async_turn_on.assert_not_called()

    # remote.turn_on also delegates to the registered PluggableAction
    remote = VidaaRemote(client, entry)
    remote.hass = hass
    await remote.async_turn_on()
    assert ran == [True, True]
    client.async_turn_on.assert_not_called()


@pytest.mark.anyio
async def test_select_source_wakes_via_pluggable_action_and_unregisters_on_remove() -> None:
    """select_source wakes an off TV via PluggableAction, and entity removal unregisters it."""
    client = MagicMock()
    client.connected = True
    client.is_on = False
    client.auth_failed = False
    client.async_turn_on = AsyncMock()
    client.async_query_initial_state = AsyncMock()
    client.async_change_source = AsyncMock(return_value=True)

    async def _wake_wait(*_args, **_kwargs) -> bool:
        client.is_on = True
        return True

    client.async_wait_until_awake = AsyncMock(side_effect=_wake_wait)

    pluggable = PluggableAction()
    entry = MagicMock()
    entry.entry_id = "entry_1"
    entry.data = {}
    entry.options = {}
    entry.runtime_data = VidaaData(client=client, platforms=["media_player"], options={}, turn_on=pluggable)

    hass = MagicMock()
    hass.data = {}

    remove_callbacks: list = []
    player = VidaaMediaPlayer(client, entry)
    player.hass = hass
    player.registry_entry = SimpleNamespace(device_id="device_tv")
    player.async_write_ha_state = MagicMock()
    player.async_on_remove = remove_callbacks.append

    await player.async_added_to_hass()
    player._source_dict = {"HDMI1": {"sourceid": "HDMI1", "sourcename": "HDMI1"}}

    ran: list[bool] = []
    PluggableAction.async_attach_trigger(
        hass,
        async_get_turn_on_trigger("device_tv"),
        lambda variables, description, context=None: ran.append(True),
        {},
    )
    assert bool(pluggable) is True

    with patch("custom_components.vidaa.helpers.asyncio.sleep", AsyncMock()):
        await player.async_select_source("HDMI1")

    assert ran == [True]
    client.async_turn_on.assert_not_called()
    client.async_change_source.assert_awaited_once_with("HDMI1", "HDMI1")

    # Invoking async_on_remove callbacks unregisters the PluggableAction
    for cb in remove_callbacks:
        cb()
    assert bool(pluggable) is False
