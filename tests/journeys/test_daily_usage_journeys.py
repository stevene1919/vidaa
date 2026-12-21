"""Daily living-room usage user journey tests driving real entities + FakeVidaaTV."""

from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.media_player import MediaPlayerState

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import CONF_ENABLE_MEDIA_CONTROLS, CONF_PLAYBACK_DEBOUNCE
from tests.journeys.fake_tv import (
    FakeVidaaTV,
    bind_tv_entities,
    make_journey_entry,
    make_journey_hass,
)


async def _connected_setup(
    *,
    in_standby: bool = False,
    options: dict | None = None,
) -> tuple[FakeVidaaTV, VidaaClient, Any, Any]:
    tv = FakeVidaaTV(in_standby=in_standby, is_awake=not in_standby)
    hass = make_journey_hass()
    entry = make_journey_entry(options=options)
    client = VidaaClient(
        ip=tv.ip,
        mac=tv.mac,
        client_id="cid",
        username="his$u",
        access_token="valid_access",
        refresh_token="valid_refresh",
        use_ssl=False,
        brand="his",
    )
    client._loop = hass.loop
    client.async_sync_clock = AsyncMock(return_value=0)
    client.send_wake_on_lan = MagicMock(return_value=True)
    entities = await bind_tv_entities(client, entry, hass)
    return tv, client, entities, hass


from typing import Any


@pytest.mark.anyio
async def test_morning_watch_session_all_entities_synchronized() -> None:
    """Standby TV -> user selects Netflix -> KEY_POWER wakes TV, hydrates lists, and syncs all entities."""
    tv, client, entities, _hass = await _connected_setup(
        in_standby=True,
        options={CONF_PLAYBACK_DEBOUNCE: 0},
    )

    with patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected and bool(client.app_dict))

            assert entities.mqtt_connected.is_on is True
            assert entities.media_player.state == MediaPlayerState.OFF
            assert entities.in_use.is_on is False
            assert entities.active_source.native_value == "Standby"

            with patch("custom_components.vidaa.tv.actions_power.STANDBY_WAKE_SETTLE_DELAY", 0.0):
                await entities.media_player.async_select_source("Netflix")
            await asyncio.sleep(0.05)

            assert entities.media_player.is_on is True
            assert entities.media_player.app_name == "Netflix"
            assert entities.remote.is_on is True
            assert entities.remote.current_activity == "Netflix"
            assert entities.active_app.native_value == "Netflix"
            assert entities.in_use.is_on is True
            assert any(t.endswith("/sendkey") and p == "KEY_POWER" for t, p in tv.published)
            assert any(t.endswith("/launchapp") and "Netflix" in p for t, p in tv.published)
        finally:
            await entities.cleanup()
            await client.async_disconnect()


@pytest.mark.anyio
async def test_media_controls_pause_redundant_broadcast_source_switch_and_power_off() -> None:
    """Pause sticks across redundant app broadcasts, clears on HDMI switch, and resets on power-off."""
    tv, client, entities, _hass = await _connected_setup(
        in_standby=False,
        options={CONF_ENABLE_MEDIA_CONTROLS: True, CONF_PLAYBACK_DEBOUNCE: 0},
    )

    with patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected and bool(client.app_dict))

            tv.push(
                "/remoteapp/mobile/broadcast/ui_service/state",
                {"statetype": "app", "name": "YouTube", "appId": "3", "url": "url3"},
            )
            await tv.wait_for(lambda: entities.media_player.app_name == "YouTube")
            assert entities.media_player.state == MediaPlayerState.PLAYING

            await entities.media_player.async_media_pause()
            assert entities.media_player.state == MediaPlayerState.PAUSED

            # Redundant broadcast of same app must preserve PAUSED
            tv.push(
                "/remoteapp/mobile/broadcast/ui_service/state",
                {"statetype": "app", "name": "YouTube", "appId": "3", "url": "url3"},
            )
            await asyncio.sleep(0.02)
            assert entities.media_player.state == MediaPlayerState.PAUSED

            # Switching to HDMI2 clears paused and app_name
            await entities.media_player.async_select_source("HDMI2")
            await tv.wait_for(lambda: entities.media_player.source == "HDMI2")
            assert entities.media_player.state == MediaPlayerState.PLAYING
            assert entities.media_player.app_name is None

            # Audio-only switch turns on, then resets when TV powers off
            with patch("custom_components.vidaa.switch.KEY_GAP_SECONDS", 0.0):
                await entities.audio_only.async_turn_on()
            assert entities.audio_only.is_on is True

            await entities.media_player.async_turn_off()
            await tv.wait_for(lambda: entities.media_player.state == MediaPlayerState.OFF)
            assert entities.audio_only.is_on is False
            assert entities.in_use.is_on is False
        finally:
            await entities.cleanup()
            await client.async_disconnect()


@pytest.mark.anyio
async def test_standby_maintenance_wake_ignores_retained_volume_blip() -> None:
    """Standby wake emitting gettvinfo(fake_sleep_state=0) + retained volumechange causes zero false 'on'."""
    tv, client, entities, _hass = await _connected_setup(
        in_standby=True,
        options={CONF_PLAYBACK_DEBOUNCE: 0},
    )

    with patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected and client._last_standby_time > 0)

            tv.push(
                "/remoteapp/mobile/broadcast/platform_service/actions/volumechange",
                {"volume_type": 0, "volume_value": 18},
            )
            await tv.wait_for(lambda: entities.media_player.volume_level == 0.18)

            assert entities.media_player.state == MediaPlayerState.OFF
            assert entities.remote.is_on is False
            assert entities.in_use.is_on is False
        finally:
            await entities.cleanup()
            await client.async_disconnect()


@pytest.mark.anyio
async def test_rapid_double_tap_turn_on_does_not_invert_power() -> None:
    """Double-tapping Turn On from standby sends only one KEY_POWER due to cooldown protection."""
    tv, client, entities, _hass = await _connected_setup(
        in_standby=True,
        options={CONF_PLAYBACK_DEBOUNCE: 0},
    )

    with (
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.tv.actions_power.STANDBY_WAKE_SETTLE_DELAY", 0.0),
    ):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected and client._last_standby_time > 0)

            await entities.media_player.async_turn_on()
            await entities.media_player.async_turn_on()
            await asyncio.sleep(0.05)

            power_keys = [p for t, p in tv.published if t.endswith("/sendkey") and p == "KEY_POWER"]
            assert len(power_keys) == 1
            assert entities.media_player.is_on is True
        finally:
            await entities.cleanup()
            await client.async_disconnect()


@pytest.mark.anyio
async def test_deep_sleep_wol_wake_skips_key_power_journey() -> None:
    """Turning on from deep sleep sends WoL, reconnects when TV boots, and skips KEY_POWER."""
    tv, client, entities, _hass = await _connected_setup(
        in_standby=False,
        options={CONF_PLAYBACK_DEBOUNCE: 0},
    )
    client.connected = False
    client.is_on = False
    client.nudge_reconnect = MagicMock()

    async def _boot_and_connect() -> bool:
        await client.async_connect_and_run()
        return True

    client.async_ensure_connected = AsyncMock(side_effect=_boot_and_connect)

    with patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory):
        try:
            await entities.media_player.async_turn_on()
            await tv.wait_for(lambda: client.connected and client.is_on)

            client.send_wake_on_lan.assert_called_once()
            power_keys = [p for t, p in tv.published if t.endswith("/sendkey") and p == "KEY_POWER"]
            assert power_keys == []
            assert entities.media_player.state == MediaPlayerState.ON
        finally:
            await entities.cleanup()
            await client.async_disconnect()
