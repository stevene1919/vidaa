"""Unit tests for VIDAA MQTT command parsing and execution."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.mqtt.commands import (
    async_execute_mqtt_command,
    async_execute_mqtt_json_commands,
)


@pytest.mark.anyio
async def test_power_commands(mock_client, mock_entry) -> None:
    """Power on, off, toggle, and invalid payloads behave as expected."""
    hass = MagicMock()
    mock_client.connected = True
    mock_client.auth_failed = False

    with patch(
        "custom_components.vidaa.mqtt.commands.async_turn_on_entry",
        new_callable=AsyncMock,
    ) as mock_turn_on:
        ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "power", "on")
        assert ok is True and err is None
        mock_turn_on.assert_awaited_once_with(hass, mock_entry, mock_client)

        mock_client.is_on = False
        ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "power", "toggle")
        assert ok is True and err is None
        assert mock_turn_on.await_count == 2

    mock_client.is_on = True
    mock_client.async_turn_off = AsyncMock(return_value=True)
    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "power", "off")
    assert ok is True and err is None
    mock_client.async_turn_off.assert_awaited_once()

    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "power", "toggle")
    assert ok is True and err is None
    assert mock_client.async_turn_off.await_count == 2

    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "power", "maybe")
    assert ok is False and "Invalid power payload" in (err or "")


@pytest.mark.anyio
async def test_volume_and_mute_commands(mock_client, mock_entry) -> None:
    """Volume supports absolute, up/down, relative +/- and mute is idempotent."""
    hass = MagicMock()
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = True
    mock_client.volume = 20
    mock_client.muted = False
    mock_client.async_set_volume = AsyncMock(return_value=True)
    mock_client.async_send_key = AsyncMock(return_value=True)

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", "35")) == (True, None)
    mock_client.async_set_volume.assert_awaited_with(35)

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", "+10")) == (True, None)
    mock_client.async_set_volume.assert_awaited_with(30)

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", "-50")) == (True, None)
    mock_client.async_set_volume.assert_awaited_with(0)

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", "up")) == (True, None)
    mock_client.async_send_key.assert_awaited_with("KEY_VOLUMEUP")

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", "down")) == (True, None)
    mock_client.async_send_key.assert_awaited_with("KEY_VOLUMEDOWN")

    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", "150")
    assert ok is False and "between 0 and 100" in (err or "")

    # Mute idempotency
    mock_client.async_send_key.reset_mock()
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "mute", "off")) == (True, None)
    mock_client.async_send_key.assert_not_awaited()

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "mute", "on")) == (True, None)
    mock_client.async_send_key.assert_awaited_once_with("KEY_MUTE")

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "mute", "toggle")) == (True, None)
    assert mock_client.async_send_key.await_count == 2


@pytest.mark.anyio
async def test_source_app_channel_key_text_and_settings(mock_client, mock_entry) -> None:
    """Source, app, key, key_sequence, channel, text, and picture/sound commands dispatch properly."""
    hass = MagicMock()
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = True
    mock_client.async_change_source_by_name_or_id = AsyncMock(return_value=True)
    mock_client.async_launch_app_by_name = AsyncMock(return_value=True)
    mock_client.async_launch_app = AsyncMock(return_value=True)
    mock_client.async_send_command = AsyncMock(return_value=True)
    mock_client.async_send_text_input = AsyncMock(return_value=True)
    mock_client.async_set_picture_mode = AsyncMock(return_value=True)
    mock_client.async_set_sound_mode = AsyncMock(return_value=True)
    mock_client.async_set_backlight = AsyncMock(return_value=True)
    mock_client.async_set_brightness = AsyncMock(return_value=True)
    mock_client.async_set_contrast = AsyncMock(return_value=True)

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "source", "HDMI 1")) == (True, None)
    mock_client.async_change_source_by_name_or_id.assert_awaited_once_with("HDMI 1")

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "app", "YouTube")) == (True, None)
    mock_client.async_launch_app_by_name.assert_awaited_once_with("YouTube")

    assert (
        await async_execute_mqtt_command(
            hass, mock_entry, mock_client, "app", {"app_id": "yt", "app_name": "YouTube", "url": "https://yt"}
        )
    ) == (True, None)
    mock_client.async_launch_app.assert_awaited_once_with("yt", "YouTube", "https://yt")

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "key", "home")) == (True, None)
    mock_client.async_send_command.assert_awaited_with("home")

    with patch("custom_components.vidaa.mqtt.commands.asyncio.sleep", new_callable=AsyncMock):
        assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "key_sequence", '["up", "ok"]')) == (
            True,
            None,
        )
        assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "channel", "701")) == (True, None)

    assert (
        await async_execute_mqtt_command(hass, mock_entry, mock_client, "text", {"text": "search", "action": "replace"})
    ) == (True, None)
    mock_client.async_send_text_input.assert_awaited_once_with("search", action="replace")

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "picture_mode", "Cinema Day")) == (
        True,
        None,
    )
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "sound_mode", "Theatre")) == (True, None)
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "backlight", 75)) == (True, None)
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "brightness", 50)) == (True, None)
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "contrast", 60)) == (True, None)


@pytest.mark.anyio
async def test_batch_json_ordering_and_errors(mock_client, mock_entry) -> None:
    """Batch JSON executes power before source/volume and reports invalid JSON/unknown keys."""
    hass = MagicMock()
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = False
    mock_client.async_wait_until_awake = AsyncMock(return_value=True)

    call_order: list[str] = []

    async def _turn_on(*_args, **_kwargs):
        call_order.append("power")
        mock_client.is_on = True

    async def _change_source(target):
        call_order.append(f"source:{target}")
        return True

    async def _set_volume(vol):
        call_order.append(f"volume:{vol}")
        return True

    mock_client.async_change_source_by_name_or_id = AsyncMock(side_effect=_change_source)
    mock_client.async_set_volume = AsyncMock(side_effect=_set_volume)

    with patch("custom_components.vidaa.mqtt.commands.async_turn_on_entry", side_effect=_turn_on):
        results = await async_execute_mqtt_json_commands(
            hass,
            mock_entry,
            mock_client,
            '{"volume": 20, "source": "HDMI 1", "power": "on", "bogus": 1}',
        )

    assert call_order == ["power", "source:HDMI 1", "volume:20"]
    assert ("bogus", False, "Unsupported command: bogus") in results
    assert ("power", True, None) in results
    assert ("source", True, None) in results
    assert ("volume", True, None) in results

    bad_json = await async_execute_mqtt_json_commands(hass, mock_entry, mock_client, "{bad")
    assert bad_json[0][1] is False

    mock_client.is_on = False
    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", 10)
    assert ok is False and "turned off" in (err or "").lower()


@pytest.mark.anyio
async def test_media_transport_and_batch_wake_race(mock_client, mock_entry) -> None:
    """Media transport dispatches Live TV vs app keys, and batch power-on awaits wake before volume."""
    hass = MagicMock()
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = True
    mock_client.current_source = "TV"
    mock_client.current_app = None
    mock_client.async_send_key = AsyncMock(return_value=True)

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "media", "play")) == (True, None)
    mock_client.async_send_key.assert_awaited_with("KEY_PLAY")

    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "media", "next")) == (True, None)
    mock_client.async_send_key.assert_awaited_with("KEY_CHANNELUP")

    mock_client.current_source = "HDMI 1"
    mock_client.current_app = "YouTube"
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "media", "previous")) == (True, None)
    mock_client.async_send_key.assert_awaited_with("KEY_BACK")

    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "media", "rewind_fast")
    assert ok is False and "Invalid media payload" in (err or "")

    # Audio-only on/off/invalid
    mock_client.async_send_key.reset_mock()
    with patch("custom_components.vidaa.mqtt.commands.asyncio.sleep", new_callable=AsyncMock):
        assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "audio_only", "on")) == (True, None)
        assert [c.args[0] for c in mock_client.async_send_key.await_args_list] == ["KEY_INFO", "KEY_AUDIO"]

        mock_client.async_send_key.reset_mock()
        assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "audio_only", "off")) == (True, None)
        mock_client.async_send_key.assert_awaited_once_with("KEY_INFO")

    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "audio_only", "toggle")
    assert ok is False and "Invalid audio_only payload" in (err or "")

    # Standby batch {"power": "on", "volume": 20} must wake TV before running volume
    mock_client.is_on = False
    mock_client.async_set_volume = AsyncMock(return_value=True)

    async def _wake_tv(client, **_kwargs):
        client.is_on = True

    with patch("custom_components.vidaa.mqtt.commands.async_ensure_tv_on", side_effect=_wake_tv) as mock_wake:
        results = await async_execute_mqtt_json_commands(
            hass,
            mock_entry,
            mock_client,
            '{"power": "on", "volume": 20}',
        )

    mock_wake.assert_awaited_once()
    assert results == [("power", True, None), ("volume", True, None)]
    mock_client.async_set_volume.assert_awaited_once_with(20)


@pytest.mark.anyio
async def test_individual_topic_json_and_sequence_limits(mock_client, mock_entry) -> None:
    """set/app & set/text parse JSON objects when structured, and channel/key_sequence enforce bounds."""
    hass = MagicMock()
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = True
    mock_client.async_launch_app = AsyncMock(return_value=True)
    mock_client.async_send_text_input = AsyncMock(return_value=True)
    mock_client.async_send_command = AsyncMock(return_value=True)

    # JSON object string on set/app
    assert (
        await async_execute_mqtt_command(
            hass,
            mock_entry,
            mock_client,
            "app",
            '{"app_id":"yt","app_name":"YouTube","url":"https://yt"}',
        )
    ) == (True, None)
    mock_client.async_launch_app.assert_awaited_once_with("yt", "YouTube", "https://yt")

    # JSON object string on set/text with text/action
    assert (
        await async_execute_mqtt_command(hass, mock_entry, mock_client, "text", '{"text":"hello","action":"replace"}')
    ) == (True, None)
    mock_client.async_send_text_input.assert_awaited_with("hello", action="replace")

    # JSON object string without text/action remains literal string
    assert (await async_execute_mqtt_command(hass, mock_entry, mock_client, "text", '{"foo":1}')) == (True, None)
    mock_client.async_send_text_input.assert_awaited_with('{"foo":1}', action="insert")

    # Sequence bounds
    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "channel", "12345678901")
    assert ok is False and "maximum" in (err or "").lower()

    long_seq = ",".join(["KEY_UP"] * 51)
    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "key_sequence", long_seq)
    assert ok is False and "maximum" in (err or "").lower()

    # Clean error messages for empty / non-numeric volume and level payloads
    for bad_vol in ("", "abc", "+"):
        ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "volume", bad_vol)
        assert ok is False and "Invalid volume payload" in (err or "")

    ok, err = await async_execute_mqtt_command(hass, mock_entry, mock_client, "brightness", "")
    assert ok is False and "Invalid brightness payload" in (err or "")
