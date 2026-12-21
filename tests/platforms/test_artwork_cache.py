"""Tests for local artwork caching, failure backoff, media player icon sync, and hotel_mode callback."""

from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.components.media_player import MediaPlayerState

from custom_components.vidaa.artwork import ArtworkReachabilityTracker, resolve_artwork_url
from custom_components.vidaa.artwork_cache import (
    ARTWORK_STATIC_URL_PATH,
    async_cache_artwork_urls,
    scan_cached_artwork,
)
from custom_components.vidaa.media_player import VidaaMediaPlayer


@pytest.mark.anyio
async def test_artwork_failure_backoff_and_local_cache(tmp_path, mock_client, mock_entry) -> None:
    """Artwork tracker backs off consecutive failures and resolves local cached URLs even offline."""
    tracker = ArtworkReachabilityTracker(ttl=3600.0, failure_ttl=300.0)
    tracker._failure_count = 1
    assert tracker.effective_failure_ttl() == 300.0
    tracker._failure_count = 2
    assert tracker.effective_failure_ttl() == 900.0
    tracker._failure_count = 3
    assert tracker.effective_failure_ttl() == 2700.0
    tracker._failure_count = 4
    assert tracker.effective_failure_ttl() == 3600.0
    tracker.reachable = False
    tracker._last_probe = time.monotonic() - 400.0
    assert tracker.is_fresh() is True

    remote_url = "https://img.vidaahub.com/vidaa/2023/11/netflix.png"
    mock_resp = MagicMock()
    mock_resp.status = 200
    mock_resp.headers = {"Content-Type": "image/png"}
    mock_resp.read = AsyncMock(return_value=b"\x89PNG\r\n\x1a\nfake")

    mock_session = MagicMock()
    mock_session.get = MagicMock(
        return_value=MagicMock(__aenter__=AsyncMock(return_value=mock_resp), __aexit__=AsyncMock(return_value=False))
    )

    hass = MagicMock()
    hass.data = {}
    hass.http = None
    hass.async_add_executor_job = AsyncMock(side_effect=lambda fn, *args: fn(*args))

    tracker.reachable = True
    await async_cache_artwork_urls(hass, mock_session, str(tmp_path), [remote_url], tracker)

    local_url = tracker.get_cached_url(remote_url)
    assert local_url is not None
    assert local_url.startswith(f"{ARTWORK_STATIC_URL_PATH}/")
    assert local_url.endswith(".png")
    assert scan_cached_artwork(str(tmp_path), [remote_url]) == {remote_url: local_url}

    mock_entry.runtime_data = SimpleNamespace(client=mock_client, options=mock_entry.options, artwork_tracker=tracker)
    tracker.reachable = False
    assert resolve_artwork_url(mock_entry, remote_url) == local_url
    assert resolve_artwork_url(mock_entry, "https://img.vidaahub.com/uncached.png") is None


@pytest.mark.anyio
async def test_media_player_icon_matches_state_and_hotel_mode_callback(mock_client, mock_entry) -> None:
    """Media player icon tracks live state even before broadcast and hotel_mode callback schedules update."""
    mock_client.connected = True
    mock_client.is_on = False
    mock_client.current_source = "HDMI2"
    mock_client.async_turn_on = AsyncMock(return_value=True)
    mock_client.async_turn_off = AsyncMock(return_value=True)

    mp = VidaaMediaPlayer(mock_client, mock_entry)
    mp.hass = MagicMock()
    mp.async_write_ha_state = MagicMock()
    mp.schedule_update_ha_state = MagicMock()

    await mp.async_added_to_hass()
    hotel_cb = mock_client.register_hotel_mode_callback.call_args[0][0]
    hotel_cb(True)
    mp.schedule_update_ha_state.assert_called_once()

    # Simulate client turning on before a state broadcast arrives
    async def _turn_on(_macs):
        mock_client.is_on = True
        return True

    mock_client.async_turn_on = AsyncMock(side_effect=_turn_on)
    await mp.async_turn_on()
    assert mp.state == MediaPlayerState.ON
    assert mp.icon == "mdi:hdmi-port"

    async def _turn_off():
        mock_client.is_on = False
        return True

    mock_client.async_turn_off = AsyncMock(side_effect=_turn_off)
    await mp.async_turn_off()
    assert mp.state == MediaPlayerState.OFF
    assert mp.icon == "mdi:television-off"
