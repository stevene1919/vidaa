"""Pytest fixtures and configuration for VIDAA TV tests."""

from __future__ import annotations

import sys
from pathlib import Path
from types import MappingProxyType
from unittest.mock import AsyncMock, MagicMock

import pytest

# Ensure repository root is in Python path for test execution
repo_root = Path(__file__).parent.parent
if str(repo_root) not in sys.path:
    sys.path.insert(0, str(repo_root))

# Install lightweight mock stubs if running in an environment without Home Assistant
from . import stubs  # noqa: F401


@pytest.fixture
def anyio_backend():
    return "asyncio"


class MockMQTTMessage:
    """Mock paho-mqtt message object."""

    def __init__(self, topic: str, payload: bytes | str):
        self.topic = topic
        self.payload = payload.encode("utf-8") if isinstance(payload, str) else payload


@pytest.fixture
def mock_mqtt_message():
    """Factory fixture to create mock MQTT messages."""

    def _create(topic: str, payload: str | bytes):
        return MockMQTTMessage(topic, payload)

    return _create


@pytest.fixture(autouse=True)
def isolate_host_network_environment(monkeypatch):
    """Ensures test suite does not query real host ARP tables or network devices by default."""
    import os

    real_exists = os.path.exists

    def mock_exists(path):
        if path == "/proc/net/arp":
            return False
        return real_exists(path)

    monkeypatch.setattr("os.path.exists", mock_exists)
    monkeypatch.setattr(
        "custom_components.vidaa.flow.reauth.ReauthFlowMixin._async_port_open",
        AsyncMock(return_value=True),
    )


@pytest.fixture
def mock_entry(mock_client):
    from types import SimpleNamespace

    from homeassistant.config_entries import ConfigEntry

    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "test_entry_id"
    entry.title = "Living Room TV"
    entry.data = MappingProxyType(
        {
            "ip_address": "192.168.1.100",
            "mac_address": "e8:51:77:aa:bb:cc",
            "auth_profile": "modern",
            "model": "65U7G",
            "manufacturer": "Hisense",
            "sw_version": "V1.0",
        }
    )
    entry.options = MappingProxyType({"enable_remote": True, "enable_wol": True})
    entry.runtime_data = SimpleNamespace(
        client=mock_client,
        platforms=[],
        options=entry.options,
    )
    return entry


@pytest.fixture
def mock_client():
    from custom_components.vidaa.tv.actions import async_turn_off_tv, async_turn_on_tv

    client = MagicMock()
    client.ip = "192.168.1.100"
    client.connected = True
    client.is_on = True
    client.auth_profile = "modern"
    client.access_token_time = 1700000000
    client.access_token_duration = 3600
    client.refresh_token_time = 1700000000
    client.refresh_token_duration = 86400
    client.current_app = "Netflix"
    client.connected_device = None
    client.source = "HDMI 1"
    client.tv_state = "on"
    client.device_name = None
    client.model_name = None
    client.manufacturer = None
    client.firmware_version = None
    client.clock_offset = 0
    client.last_clock_sync = 0.0
    client.tv_timestamp = None
    client.picture_settings = []
    client.sound_settings = []
    client.channels = []
    client._observed_channels = {}
    client.color = None
    client.sharpness = None
    client.bass = None
    client.treble = None
    client.has_active_signal = False
    client.auth_failed = False
    client.sync_clock = MagicMock(return_value=0)
    client.async_sync_clock = AsyncMock(return_value=0)
    client.async_connect_and_run = AsyncMock()
    client.async_disconnect = AsyncMock()
    client.async_check_and_refresh_token = AsyncMock(return_value=False)
    client.async_query_initial_state = AsyncMock()

    async def _mock_turn_on(*args, **kwargs):
        kwargs.setdefault("settle_delay", 0)
        return await async_turn_on_tv(client, *args, **kwargs)

    async def _mock_turn_off():
        return await async_turn_off_tv(client)

    client.async_turn_on = AsyncMock(side_effect=_mock_turn_on)
    client.async_turn_off = AsyncMock(side_effect=_mock_turn_off)
    client.async_wait_until_awake = AsyncMock(return_value=True)
    client.async_set_volume = AsyncMock(return_value=True)
    client.async_send_key = AsyncMock(return_value=True)
    client.async_send_command = AsyncMock(return_value=True)
    client.async_set_sound_mode = AsyncMock(return_value=True)
    client.async_set_picture_mode = AsyncMock(return_value=True)
    client.async_set_backlight = AsyncMock(return_value=True)
    client.async_set_brightness = AsyncMock(return_value=True)
    client.async_set_contrast = AsyncMock(return_value=True)
    client.async_set_color = AsyncMock(return_value=True)
    client.async_set_sharpness = AsyncMock(return_value=True)
    client.async_set_bass = AsyncMock(return_value=True)
    client.async_set_treble = AsyncMock(return_value=True)
    client.async_set_picture_setting = AsyncMock(return_value=True)
    client.async_set_sound_setting = AsyncMock(return_value=True)
    client.async_send_text_input = AsyncMock(return_value=True)
    client.async_launch_app = AsyncMock(return_value=True)
    client.async_change_source = AsyncMock(return_value=True)
    client.async_cycle_source = AsyncMock(return_value=True)
    client.async_get_picture_settings = AsyncMock()
    client.async_get_sound_settings = AsyncMock()
    client.async_get_device_fingerprint = AsyncMock(return_value={})
    client.async_upnp_play_uri = AsyncMock(return_value=False)
    client.async_upnp_set_av_transport_uri = AsyncMock(return_value=False)
    client.async_upnp_play = AsyncMock(return_value=False)
    client.async_disconnect.side_effect = lambda *a, **k: client.disconnect(*a, **k)
    client.async_connect_and_run.side_effect = lambda *a, **k: client.connect_and_run(*a, **k)
    client.async_sync_clock.side_effect = lambda *a, **k: client.sync_clock(*a, **k) or 0
    client.async_get_device_fingerprint.side_effect = lambda *a, **k: client.get_device_fingerprint(*a, **k) or {}
    client.async_check_and_refresh_token.side_effect = lambda *a, **k: client.check_and_refresh_token(*a, **k) or False
    return client
