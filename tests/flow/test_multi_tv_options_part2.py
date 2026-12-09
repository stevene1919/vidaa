"""Unit tests verifying options flow and entity behavior across multiple configured TVs."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import STATE_ON
from homeassistant.core import HomeAssistant

from custom_components.vidaa import update_listener
from custom_components.vidaa.const import (
    CONF_ENABLE_APP_ICONS,
    CONF_ENABLE_WOL,
    CONF_INCLUDE_APPS_IN_SOURCES,
)
from custom_components.vidaa.media_player import VidaaMediaPlayer
from custom_components.vidaa.sensor import VidaaActiveAppSensor
from tests.flow.test_multi_tv_options import (
    _create_mock_tv_entry,
)


@pytest.mark.anyio
async def test_multi_tv_entities_respect_individual_options_simultaneously():
    """Multiple TV entities simultaneously reflect their respective individual config options."""
    app_info = {
        "name": "Netflix",
        "appId": "1",
        "httpIcon": "iconDownloadhttps://img.vidaahub.com/nf.png",
    }

    # TV 1: Offline/privacy mode (enable_app_icons=False, include_apps_in_sources=False)
    entry_tv1, client_tv1 = _create_mock_tv_entry(
        entry_id="tv1_entry",
        title="Living Room TV",
        ip="192.168.1.101",
        mac="aa:bb:cc:11:22:33",
        sec_mac="",
        apps={"Netflix": app_info},
        sources={"HDMI1": {"sourcename": "HDMI1"}},
        options={
            CONF_ENABLE_APP_ICONS: False,
            CONF_INCLUDE_APPS_IN_SOURCES: False,
        },
    )

    # TV 2: Full online mode (enable_app_icons=True, include_apps_in_sources=True)
    entry_tv2, client_tv2 = _create_mock_tv_entry(
        entry_id="tv2_entry",
        title="Bedroom TV",
        ip="192.168.1.102",
        mac="dd:ee:ff:44:55:66",
        sec_mac="",
        apps={"Netflix": app_info},
        sources={"HDMI1": {"sourcename": "HDMI1"}},
        options={
            CONF_ENABLE_APP_ICONS: True,
            CONF_INCLUDE_APPS_IN_SOURCES: True,
        },
    )

    # Both TVs are running Netflix
    client_tv1.current_app = "Netflix"
    client_tv1.current_app_id = "1"
    client_tv1.apps = [app_info]

    client_tv2.current_app = "Netflix"
    client_tv2.current_app_id = "1"
    client_tv2.apps = [app_info]

    sensor_tv1 = VidaaActiveAppSensor(client_tv1, entry_tv1)
    sensor_tv2 = VidaaActiveAppSensor(client_tv2, entry_tv2)

    mp_tv1 = VidaaMediaPlayer(client=client_tv1, entry=entry_tv1)
    mp_tv1._source = "Netflix"
    mp_tv1._app_dict = {"Netflix": app_info}
    mp_tv1._source_dict = {"HDMI1": {"sourcename": "HDMI1"}}
    mp_tv1._state = STATE_ON

    mp_tv2 = VidaaMediaPlayer(client=client_tv2, entry=entry_tv2)
    mp_tv2._source = "Netflix"
    mp_tv2._app_dict = {"Netflix": app_info}
    mp_tv2._source_dict = {"HDMI1": {"sourcename": "HDMI1"}}
    mp_tv2._state = STATE_ON

    # TV 1 suppresses artwork and app sources per its options
    assert sensor_tv1.entity_picture is None
    assert sensor_tv1.icon == "mdi:netflix"
    assert mp_tv1.media_image_url is None
    assert mp_tv1.icon == "mdi:netflix"
    assert mp_tv1.source_list == ["HDMI1"]  # include_apps_in_sources is False

    # TV 2 displays CDN artwork and includes apps in source list per its options
    assert sensor_tv2.entity_picture == "https://img.vidaahub.com/nf.png"
    assert mp_tv2.media_image_url == "https://img.vidaahub.com/nf.png"
    assert "Netflix" in mp_tv2.source_list  # include_apps_in_sources is True
    assert "HDMI1" in mp_tv2.source_list


@pytest.mark.anyio
async def test_multi_tv_update_listener_reloads_only_target_entry():
    """Updating options on TV 1 triggers async_reload strictly for TV 1, not TV 2."""
    hass = MagicMock(spec=HomeAssistant)
    hass.config_entries = MagicMock()
    hass.config_entries.async_reload = AsyncMock()

    entry_tv1 = MagicMock(spec=ConfigEntry)
    entry_tv1.entry_id = "tv1_entry_id"
    entry_tv1.options = {CONF_ENABLE_WOL: True}
    entry_tv1.runtime_data = SimpleNamespace(options={CONF_ENABLE_WOL: True})

    entry_tv2 = MagicMock(spec=ConfigEntry)
    entry_tv2.entry_id = "tv2_entry_id"
    entry_tv2.options = {CONF_ENABLE_WOL: True}
    entry_tv2.runtime_data = SimpleNamespace(options={CONF_ENABLE_WOL: True})

    # 1. TV 1 options unchanged -> no reload
    await update_listener(hass, entry_tv1)
    hass.config_entries.async_reload.assert_not_called()

    # 2. TV 1 options updated -> reloads TV 1 only
    entry_tv1.options = {CONF_ENABLE_WOL: False}
    await update_listener(hass, entry_tv1)
    hass.config_entries.async_reload.assert_awaited_once_with("tv1_entry_id")

    hass.config_entries.async_reload.reset_mock()

    # 3. TV 2 options updated -> reloads TV 2 only
    entry_tv2.options = {CONF_ENABLE_APP_ICONS: False}
    await update_listener(hass, entry_tv2)
    hass.config_entries.async_reload.assert_awaited_once_with("tv2_entry_id")
