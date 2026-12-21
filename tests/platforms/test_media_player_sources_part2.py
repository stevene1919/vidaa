"""Tests for Hisense VIDAA media player sources, apps, and media playback."""

import pytest

from custom_components.vidaa.const import CONF_SOURCES
from custom_components.vidaa.media_player import VidaaMediaPlayer


@pytest.mark.anyio
async def test_media_player_source_filtering_option(mock_client, mock_entry):
    """Test user-configured source filtering via CONF_SOURCES option."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mp._source_dict = {"HDMI1": {}, "HDMI2": {}, "TV": {}, "AV": {}}
    mp._app_dict = {"Netflix": {}, "YouTube": {}, "Plex": {}, "Prime Video": {}}

    # Default: all sources and apps
    full_sources = mp.source_list
    assert "HDMI1" in full_sources
    assert "Netflix" in full_sources
    assert "YouTube" in full_sources
    assert "Plex" in full_sources

    # Filtered: only select HDMI1, TV, and Netflix
    from types import MappingProxyType

    mock_entry.options = MappingProxyType({**mock_entry.options, CONF_SOURCES: ["HDMI1", "TV", "Netflix"]})
    filtered_sources = mp.source_list
    assert filtered_sources == ["HDMI1", "TV", "Netflix"]
    assert "YouTube" not in filtered_sources
    assert "Plex" not in filtered_sources

    # If TV is currently on an unselected source (e.g. HDMI2), it must be preserved
    mp._source = "HDMI2"
    preserved_sources = mp.source_list
    assert "HDMI2" in preserved_sources


@pytest.mark.anyio
async def test_play_media_channel_by_name(mock_client, mock_entry):
    """Test play_media tunes channel by resolving name to channel number."""
    mp = VidaaMediaPlayer(client=mock_client, entry=mock_entry)
    mock_client.channels = [
        {"channel_name": "ABC HD", "channel_num": "20"},
        {"channel_name": "SBS ONE", "channel_num": "3"},
    ]
    mock_client.async_send_key.reset_mock()

    await mp.async_play_media("channel", "ABC HD")

    # Should have sent KEY_2 and KEY_0
    calls = [call.args[0] for call in mock_client.async_send_key.call_args_list]
    assert "KEY_2" in calls
    assert "KEY_0" in calls
