"""Unit tests for Live TV channel presets and UPnP AVTransport media casting."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.protocol.upnp import (
    PATH_AV_TRANSPORT,
    SERVICE_AV_TRANSPORT,
    VidaaUpnpClient,
)
from custom_components.vidaa.tv.channels import (
    channel_infos_to_client_channels,
    format_channel_presets_text,
    parse_channel_presets,
    record_observed_channel,
)
from custom_components.vidaa.tv.media_actions import async_execute_play_media
from custom_components.vidaa.tv.state import apply_state_update


def test_channel_preset_parsing_formatting_and_observation() -> None:
    """Verify channel preset parsing, canonical formatting, and preset-preserving observation."""
    parsed = parse_channel_presets("7: Seven HD\n9 = Nine HD\n10.1, Ten HD\nSBS: 3\n2")
    assert parsed == {
        "7": {"number": "7", "name": "Seven HD"},
        "9": {"number": "9", "name": "Nine HD"},
        "10.1": {"number": "10.1", "name": "Ten HD"},
        "3": {"number": "3", "name": "SBS"},
        "2": {"number": "2", "name": ""},
    }
    assert format_channel_presets_text(parsed) == "7: Seven HD\n9: Nine HD\n10.1: Ten HD\n3: SBS\n2"

    protected = {"7"}
    assert record_observed_channel(parsed, "7", "Wrong Name", protected_numbers=protected) is False
    assert parsed["7"]["name"] == "Seven HD"

    assert record_observed_channel(parsed, "20", "ABC News", protected_numbers=protected) is True
    assert parsed["20"] == {"number": "20", "name": "ABC News"}

    client_channels = channel_infos_to_client_channels(parsed)
    assert any(ch["channel_num"] == "20" and ch["channel_name"] == "ABC News" for ch in client_channels)


def test_apply_state_update_records_observed_livetv_channels(mock_client) -> None:
    """Live TV state broadcasts populate client._observed_channels and client.channels."""
    mock_client.channels = []
    mock_client._observed_channels = {}

    apply_state_update(
        mock_client,
        {"statetype": "livetv", "channel_num": "701", "channel_name": "7HD"},
    )
    assert mock_client._observed_channels["701"] == {"number": "701", "name": "7HD"}
    assert mock_client.channels == [{"channel_num": "701", "channel_name": "7HD", "num": "701", "name": "7HD"}]


@pytest.mark.anyio
async def test_upnp_avtransport_set_uri_play_stop_and_escape() -> None:
    """VidaaUpnpClient sends escaped SetAVTransportURI followed by Play and Stop."""
    upnp = VidaaUpnpClient("192.168.1.50")
    with patch.object(upnp, "async_send_soap", AsyncMock(return_value=(200, "<ok/>"))) as mock_soap:
        ok = await upnp.async_play_uri("http://192.168.1.10:8123/api/tts_proxy/clip.mp3?a=1&b=2")
        assert ok is True
        assert mock_soap.await_count == 2
        set_call = mock_soap.await_args_list[0].args
        assert set_call[0] == PATH_AV_TRANSPORT
        assert set_call[1] == SERVICE_AV_TRANSPORT
        assert set_call[2] == "SetAVTransportURI"
        assert "clip.mp3?a=1&amp;b=2" in set_call[3]

        play_call = mock_soap.await_args_list[1].args
        assert play_call[2] == "Play"
        assert "<Speed>1</Speed>" in play_call[3]

        assert await upnp.async_stop() is True
        assert mock_soap.await_args_list[2].args[2] == "Stop"


@pytest.mark.anyio
async def test_play_media_upnp_cast_and_fallback() -> None:
    """HTTP stream URLs try UPnP AVTransport first and fall back to launch_app; URLs fall back to UPnP."""
    client = MagicMock()
    client.async_upnp_play_uri = AsyncMock(return_value=True)
    client.async_launch_app = AsyncMock(return_value=True)

    # 1. Stream URL succeeds via UPnP AVTransport without calling launch_app
    assert await async_execute_play_media(client, {}, "music", "http://192.168.1.10:8123/tts.mp3") is True
    client.async_upnp_play_uri.assert_awaited_once_with("http://192.168.1.10:8123/tts.mp3")
    client.async_launch_app.assert_not_awaited()

    # 2. If UPnP rejects, stream URL falls back to launch_app
    client.async_upnp_play_uri = AsyncMock(return_value=False)
    assert await async_execute_play_media(client, {}, "video/mp4", "https://example.com/vid.mp4") is True
    client.async_launch_app.assert_awaited_once_with("", "https://example.com/vid.mp4", "https://example.com/vid.mp4")

    # 3. Generic URL tries launch_app first, then UPnP if launch_app returns False
    client.async_launch_app = AsyncMock(return_value=False)
    client.async_upnp_play_uri = AsyncMock(return_value=True)
    assert await async_execute_play_media(client, {}, "url", "http://192.168.1.10:8123/audio.wav") is True
    client.async_upnp_play_uri.assert_awaited_once_with("http://192.168.1.10:8123/audio.wav")
