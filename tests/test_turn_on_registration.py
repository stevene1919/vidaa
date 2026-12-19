"""Regression test for issue #88: empty PluggableAction must still be registered."""

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.helpers.trigger import PluggableAction

from custom_components.vidaa import VidaaData
from custom_components.vidaa.media_player import VidaaMediaPlayer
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
