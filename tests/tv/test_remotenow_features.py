"""Tests for RemoteNOW-derived features: channel lists, keyboard sensing, list refreshes, and key aliases."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.vidaa.binary_sensor import VidaaKeyboardActiveBinarySensor
from custom_components.vidaa.protocol.dispatcher import dispatch_incoming_mqtt_message
from custom_components.vidaa.protocol.topics import build_topic_paths
from custom_components.vidaa.tv.actions_input import (
    async_change_channel_param,
    async_get_channel_list,
    async_get_channel_list_info,
)
from custom_components.vidaa.tv.aliases_keys import KEY_ALIASES
from custom_components.vidaa.tv.callbacks import CallbackRegistryMixin
from custom_components.vidaa.tv.channels import (
    merge_tv_channels,
    parse_channellist_info_payload,
    parse_channellist_payload,
)
from custom_components.vidaa.tv.media_actions import async_execute_play_media
from custom_components.vidaa.tv.settings import (
    _build_setting_set_payload,
    async_get_picture_settings,
)
from custom_components.vidaa.tv.state import TvStateMixin, apply_state_update


def _make_mock_client() -> MagicMock:
    client = MagicMock()
    client.ip = "192.168.50.12"
    client.connected = True
    client.mqtt_client = MagicMock()
    client.topics = build_topic_paths("test_client")
    client.async_publish = AsyncMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)
    client.async_change_channel_param = AsyncMock(return_value=True)
    client._auth_future = None
    client._auth_code_future = None
    client._token_future = None
    client._connect_ack_future = None
    client._pairing_event_future = None
    return client


def test_remotenow_key_aliases_present() -> None:
    """Verify extended RemoteNOW key aliases resolve properly."""
    assert KEY_ALIASES["next"] == "KEY_NEXT"
    assert KEY_ALIASES["previous"] == "KEY_PREVIOUS"
    assert KEY_ALIASES["timeshift"] == "KEY_TIMESHIFT"
    assert KEY_ALIASES["record"] == "KEY_RECORD"
    assert KEY_ALIASES["pvr"] == "KEY_PVR"
    assert KEY_ALIASES["tv_mute"] == "KEY_TVMUTE"
    assert KEY_ALIASES["tv_unmute"] == "KEY_TVUNMUTE"


def test_channel_list_parsers_and_merge() -> None:
    """Verify getchannellistinfo, channellist, and merge_tv_channels."""
    info = parse_channellist_info_payload([{"list_para": "1", "list_name": "DTV"}])
    assert info == [{"list_para": "1", "list_name": "DTV"}]

    channels = parse_channellist_payload(
        {
            "list": [
                {"channel_num": "7", "channel_name": "Seven", "channel_param": "dtv_7"},
                {"channel_num": "9", "channel_name": "Nine", "channel_param": "dtv_9"},
            ]
        }
    )
    assert len(channels) == 2
    assert channels[0]["channel_param"] == "dtv_7"

    merged = merge_tv_channels({"7": {"number": "7", "name": ""}, "10": {"number": "10", "name": "Ten"}}, channels)
    assert [c["channel_num"] for c in merged] == ["7", "9", "10"]
    assert merged[0]["channel_param"] == "dtv_7"


@pytest.mark.anyio
async def test_channel_list_and_changechannel_actions() -> None:
    """Verify getchannellistinfo, channellist, changechannel, and play_media channel_param fast-path."""
    client = _make_mock_client()

    assert await async_get_channel_list_info(client) is True
    client.async_publish.assert_awaited_with(f"{client.topics.platform}actions/getchannellistinfo", "")

    assert await async_get_channel_list(client, "1", "DTV") is True
    client.async_publish.assert_awaited_with(
        f"{client.topics.platform}actions/channellist",
        json.dumps({"list_para": "1", "list_name": "DTV"}),
    )

    assert await async_change_channel_param(client, "dtv_7") is True
    client.async_publish.assert_awaited_with(
        f"{client.topics.ui}actions/changechannel",
        json.dumps({"channel_param": "dtv_7"}),
    )

    client.channels = [{"channel_num": "7", "channel_name": "Seven", "channel_param": "dtv_7"}]
    assert await async_execute_play_media(client, {}, "channel", "Seven") is True
    client.async_change_channel_param.assert_awaited_once_with("dtv_7")
    client.async_send_key.assert_not_awaited()


def test_dispatcher_keyboard_channellist_and_refresh_broadcasts() -> None:
    """Verify dispatcher handles vkbinvoke, bwsinputdata, channellist, and refresh broadcasts."""
    client = _make_mock_client()

    dispatch_incoming_mqtt_message(client, f"{client.topics.broadcast}ui_service/actions/vkbinvoke", "1")
    client._dispatch_keyboard_update.assert_called_with(True)

    dispatch_incoming_mqtt_message(
        client,
        f"{client.topics.broadcast}platform_service/actions/bwsinputdata",
        json.dumps({"vkbstatus": 0, "inputdata": ""}),
    )
    client._dispatch_keyboard_update.assert_called_with(False)

    dispatch_incoming_mqtt_message(client, f"{client.topics.broadcast}platform_service/actions/sourceinsert", "")
    client._schedule_list_refresh.assert_called_with("sourcelist")

    dispatch_incoming_mqtt_message(client, f"{client.topics.broadcast}ui_service/actions/applistverchange", "")
    client._schedule_list_refresh.assert_called_with("applist")

    dispatch_incoming_mqtt_message(client, f"{client.topics.broadcast}platform_service/actions/channelverchange", "")
    client._schedule_list_refresh.assert_called_with("channellist")

    dispatch_incoming_mqtt_message(
        client,
        f"{client.topics.mobile}platform_service/data/getchannellistinfo",
        json.dumps([{"list_para": "1", "list_name": "DTV"}]),
    )
    client._dispatch_channellist_info_update.assert_called_once()

    dispatch_incoming_mqtt_message(
        client,
        f"{client.topics.mobile}platform_service/data/channellist",
        json.dumps({"list": [{"channel_num": "7", "channel_name": "Seven", "channel_param": "dtv_7"}]}),
    )
    client._dispatch_channellist_update.assert_called_once()


def test_keyboard_active_binary_sensor() -> None:
    """Verify VidaaKeyboardActiveBinarySensor reflects client.keyboard_active."""
    client = _make_mock_client()
    client.keyboard_active = True
    entry = SimpleNamespace(entry_id="test_entry", data={}, options={}, title="Test TV")

    sensor = VidaaKeyboardActiveBinarySensor(client, entry)  # type: ignore[arg-type]
    assert sensor.available is True
    assert sensor.is_on is True

    client.keyboard_active = False
    assert sensor.is_on is False


class _DummyCallbackClient(CallbackRegistryMixin, TvStateMixin):
    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self._init_runtime_state()
        self._init_callbacks()
        self._loop = loop
        self.topics = build_topic_paths("dummy_client")
        self.async_publish = AsyncMock(return_value=True)
        self.async_get_channel_list = AsyncMock(return_value=True)
        self.async_get_channel_list_info = AsyncMock(return_value=True)


@pytest.mark.anyio
async def test_callback_mixin_keyboard_channellist_and_refresh() -> None:
    """Verify CallbackRegistryMixin handles keyboard, channellist, and refresh scheduling."""
    loop = asyncio.get_running_loop()
    client = _DummyCallbackClient(loop)

    events: list[bool] = []
    client.register_keyboard_callback(events.append)
    client._dispatch_keyboard_update(True)
    client._dispatch_keyboard_update(False)
    assert events == [True, False]
    client.unregister_keyboard_callback(events.append)

    client._dispatch_channellist_info_update([{"list_para": "1", "list_name": "DTV"}])
    await asyncio.sleep(0)
    client.async_get_channel_list.assert_awaited_once_with("1", "DTV")

    client._observed_channels = {"7": {"number": "7", "name": ""}}
    client._dispatch_channellist_update(
        {"list": [{"channel_num": "7", "channel_name": "Seven", "channel_param": "dtv_7"}]}
    )
    assert client.channels[0]["channel_param"] == "dtv_7"

    client._schedule_list_refresh("sourcelist")
    client._schedule_list_refresh("applist")
    client._schedule_list_refresh("channellist")
    await asyncio.sleep(0)
    client.async_publish.assert_any_await(f"{client.topics.ui}actions/sourcelist", "")
    client.async_publish.assert_any_await(f"{client.topics.ui}actions/applist", "")
    client.async_get_channel_list_info.assert_awaited_once()


@pytest.mark.anyio
async def test_settings_payload_edge_cases_and_ui_service_query() -> None:
    """Verify _build_setting_set_payload types and dual-service picture menu query."""
    assert json.loads(_build_setting_set_payload(4, True))["menu_value_type"] == "int"
    assert json.loads(_build_setting_set_payload(4, 50.0))["menu_value"] == 50
    assert json.loads(_build_setting_set_payload(4, "-5")) == {
        "action": "set_value",
        "menu_id": 4,
        "menu_value": -5,
        "menu_value_type": "int",
    }
    assert json.loads(_build_setting_set_payload(91, "Cinema Day"))["menu_value_type"] == "string"

    client = _make_mock_client()
    await async_get_picture_settings(client)
    client.async_publish.assert_any_await(
        f"{client.topics.ui}actions/picturesetting",
        json.dumps({"action": "get_menu_info"}),
    )
    client.async_publish.assert_any_await(
        f"{client.topics.platform}actions/picturesetting",
        json.dumps({"action": "get_menu_info"}),
    )


def test_state_update_channel_param_and_remote_setting() -> None:
    """Verify apply_state_update stores channel_param and handles remote_setting state."""
    client = _DummyCallbackClient(asyncio.new_event_loop())
    try:
        apply_state_update(client, {"statetype": "remote_setting"})
        assert client.is_on is True

        apply_state_update(
            client,
            {"statetype": "livetv", "channel_num": "7", "channel_name": "Seven", "channel_param": "dtv_7"},
        )
        assert client.channel_param == "dtv_7"
        assert client.channel_number == "7"
    finally:
        client._loop.close()
