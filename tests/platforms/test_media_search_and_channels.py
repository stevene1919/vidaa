"""Unit tests for Media Browser Live TV channels, Media Search, and media-source resolution."""

from __future__ import annotations

from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.media_player import (
    MediaClass,
    MediaPlayerEntityFeature,
    MediaType,
    SearchMediaQuery,
)

from custom_components.vidaa.const import CONF_CHANNEL_PRESETS
from custom_components.vidaa.media_player import VidaaMediaPlayer


def _make_player(mock_client, mock_entry, presets: str = "") -> VidaaMediaPlayer:
    mock_entry.options = MappingProxyType({CONF_CHANNEL_PRESETS: presets})
    mock_client.app_dict = {
        "Netflix": {"name": "Netflix", "appId": "1"},
        "YouTube": {"name": "YouTube", "appId": "2"},
    }
    mock_client.apps = list(mock_client.app_dict.values())
    mock_client.source_dict = {
        "HDMI 1": {"sourcename": "HDMI 1", "sourceid": "HDMI1"},
        "HDMI 2": {"sourcename": "HDMI 2", "sourceid": "HDMI2", "displayname2": "PlayStation 5"},
    }
    player = VidaaMediaPlayer(mock_client, mock_entry)
    player.hass = MagicMock()
    return player


@pytest.mark.anyio
async def test_channel_presets_populate_media_browser_and_client(mock_client, mock_entry) -> None:
    """Configured channel presets populate Live Channels in Media Browser and client.channels."""
    player = _make_player(mock_client, mock_entry, presets="7: Seven HD\n9: Nine HD")
    assert "7" in player._channel_infos
    assert any(ch["channel_num"] == "9" and ch["channel_name"] == "Nine HD" for ch in mock_client.channels)

    root = await player.async_browse_media()
    assert [child.media_content_id for child in root.children] == ["apps", "inputs", "channels"]

    channels = await player.async_browse_media("channels", "channels")
    assert [c.title for c in channels.children] == ["Seven HD (7)", "Nine HD (9)"]

    # Live TV state update adds newly observed channel without overwriting presets
    player._apply_state_payload(
        {
            "statetype": "livetv",
            "is_on": True,
            "source": "TV",
            "connected_device": None,
            "channel_name": "Ten HD",
            "channel_num": "10",
        }
    )
    assert "10" in player._channel_infos
    assert any(ch["channel_num"] == "10" and ch["channel_name"] == "Ten HD" for ch in mock_client.channels)


@pytest.mark.anyio
async def test_media_search_across_apps_inputs_and_channels(mock_client, mock_entry) -> None:
    """async_search_media searches apps, inputs, and channels with scope, class filter, and ranking."""
    player = _make_player(mock_client, mock_entry, presets="7: Seven HD\n70: Seven Two")
    assert bool(player.supported_features & MediaPlayerEntityFeature.SEARCH_MEDIA)

    res_all = await player.async_search_media(SearchMediaQuery(search_query="seven"))
    assert [item.media_content_id for item in res_all.result] == ["7", "70"]

    res_apps = await player.async_search_media(SearchMediaQuery(search_query="tube", media_content_type=MediaType.APP))
    assert [item.title for item in res_apps.result] == ["YouTube"]

    res_class = await player.async_search_media(
        SearchMediaQuery(search_query="", media_filter_classes=[MediaClass.CHANNEL])
    )
    assert all(item.media_class == MediaClass.CHANNEL for item in res_class.result)
    assert len(res_class.result) == 4


@pytest.mark.anyio
async def test_play_media_resolves_media_source_uri(mock_client, mock_entry) -> None:
    """media-source:// URIs resolve via HA media_source before casting."""
    player = _make_player(mock_client, mock_entry)
    resolved = SimpleNamespace(url="/api/tts_proxy/hello.mp3", mime_type="audio/mpeg")
    mock_ms = MagicMock()
    mock_ms.async_resolve_media = AsyncMock(return_value=resolved)

    with (
        patch.dict("sys.modules", {"homeassistant.components.media_source": mock_ms}),
        patch(
            "homeassistant.components.media_player.async_process_play_media_url",
            return_value="http://192.168.1.5:8123/api/tts_proxy/hello.mp3",
            create=True,
        ),
        patch(
            "custom_components.vidaa.media_player.controls.async_execute_play_media",
            AsyncMock(return_value=True),
        ) as mock_exec,
    ):
        await player.async_play_media("music", "media-source://tts/google?message=hi")
        mock_exec.assert_awaited_once_with(
            mock_client,
            player._app_dict,
            "audio/mpeg",
            "http://192.168.1.5:8123/api/tts_proxy/hello.mp3",
        )
