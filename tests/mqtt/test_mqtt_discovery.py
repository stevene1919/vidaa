"""Unit tests for Home Assistant MQTT Auto-Discovery in the VIDAA MQTT bridge."""

from __future__ import annotations

import asyncio
import json
from types import MappingProxyType, SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_DISCOVERY,
    CONF_MQTT_TOPIC_PREFIX,
)
from custom_components.vidaa.flow.options import VidaaOptionsFlowHandler
from custom_components.vidaa.mqtt.bridge import VidaaMqttBridge
from custom_components.vidaa.mqtt.discovery import build_discovery_configs, discovery_node_id


def _make_hass() -> MagicMock:
    hass = MagicMock()
    hass.config = SimpleNamespace(components={"mqtt"})
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[])
    hass.bus = MagicMock()
    hass.bus.async_listen_once = MagicMock(return_value=MagicMock())
    hass.loop = SimpleNamespace()
    hass.async_create_background_task = MagicMock(side_effect=lambda coro, _name=None: coro.close() or MagicMock())
    return hass


def test_build_discovery_configs_readonly_vs_commands(mock_client, mock_entry) -> None:
    """Discovery emits read-only sensors by default and interactive entities when commands are enabled."""
    mock_client.sources = [{"sourcename": "HDMI 1"}, {"sourcename": "HDMI 2"}]
    mock_client.apps = [{"appName": "YouTube"}, {"appName": "Netflix"}]
    mock_client.manufacturer = "Hisense"
    mock_client.model_name = "65U7G"
    mock_client.firmware_version = "V1.0"

    node_id = discovery_node_id(mock_entry, "vidaa/living_room_tv")

    ro_configs = build_discovery_configs("vidaa/living_room_tv", mock_client, mock_entry, allow_commands=False)
    assert f"homeassistant/binary_sensor/{node_id}/power/config" in ro_configs
    assert f"homeassistant/binary_sensor/{node_id}/muted/config" in ro_configs
    assert f"homeassistant/sensor/{node_id}/volume/config" in ro_configs
    assert f"homeassistant/switch/{node_id}/power/config" not in ro_configs

    rw_configs = build_discovery_configs("vidaa/living_room_tv", mock_client, mock_entry, allow_commands=True)
    power_cfg = rw_configs[f"homeassistant/switch/{node_id}/power/config"]
    assert power_cfg["command_topic"] == "vidaa/living_room_tv/set/power"
    assert power_cfg["availability"][0]["topic"] == "vidaa/living_room_tv/availability"
    assert power_cfg["device"]["identifiers"] == [node_id]
    assert (
        rw_configs[f"homeassistant/number/{node_id}/volume/config"]["command_topic"]
        == "vidaa/living_room_tv/set/volume"
    )
    assert rw_configs[f"homeassistant/select/{node_id}/source/config"]["options"] == ["HDMI 1", "HDMI 2"]
    assert rw_configs[f"homeassistant/select/{node_id}/app/config"]["options"] == ["YouTube", "Netflix"]


@pytest.mark.anyio
async def test_bridge_publishes_and_clears_discovery(mock_client, mock_entry) -> None:
    """Bridge publishes deduplicated retained discovery payloads and clears them when disabled."""
    hass = _make_hass()
    hass.async_create_background_task = MagicMock(side_effect=lambda coro, _name=None: asyncio.create_task(coro))
    mock_entry.options = {
        CONF_ENABLE_MQTT: True,
        CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv",
        CONF_MQTT_ALLOW_COMMANDS: True,
        CONF_MQTT_DISCOVERY: True,
    }
    mock_client.sources = [{"sourcename": "HDMI 1"}]
    mock_client.apps = [{"appName": "YouTube"}]

    published: list[tuple[str, str, bool]] = []

    async def _fake_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        published.append((topic, payload, retain))

    with (
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_fake_publish),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", AsyncMock(return_value=MagicMock())),
    ):
        bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
        assert await bridge.async_start() is True
        assert bridge.get_diagnostics_status()["discovery"] is True

        discovery_msgs = [t for t, p, r in published if t.startswith("homeassistant/") and p and r]
        assert len(discovery_msgs) >= 7
        switch_payload = json.loads(
            next(p for t, p, _ in published if t.endswith("/switch/vidaa_test_entry_id/power/config"))
        )
        assert switch_payload["command_topic"] == "vidaa/test_tv/set/power"

        before = len(published)
        await bridge._async_publish_discovery()
        assert len(published) == before

        await bridge.async_clear_discovery()
        cleared = [t for t, p, r in published[before:] if t.startswith("homeassistant/") and p == "" and r]
        assert len(cleared) >= 12


@pytest.mark.anyio
async def test_options_flow_disabling_discovery_clears_broker_topics() -> None:
    """Disabling mqtt_discovery in options flow invokes bridge.async_clear_discovery."""
    entry = MagicMock()
    entry.entry_id = "entry_1"
    entry.title = "Living Room TV"
    entry.data = MappingProxyType({"ip_address": "192.168.1.100"})
    entry.options = MappingProxyType(
        {
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "vidaa/living_room_tv",
            CONF_MQTT_DISCOVERY: True,
        }
    )
    bridge = MagicMock()
    bridge.async_clear_discovery = AsyncMock()
    entry.runtime_data = SimpleNamespace(mqtt_bridge=bridge)

    handler = VidaaOptionsFlowHandler(entry)
    handler.hass = _make_hass()

    res = await handler.async_step_mqtt(
        user_input={
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "vidaa/living_room_tv",
            CONF_MQTT_ALLOW_COMMANDS: False,
            CONF_MQTT_DISCOVERY: False,
        }
    )
    assert res["type"] == "create_entry"
    assert res["data"][CONF_MQTT_DISCOVERY] is False
    bridge.async_clear_discovery.assert_awaited_once()


@pytest.mark.anyio
async def test_mqtt_discovery_clears_stale_topics_on_reload_and_auth_failed_offline(mock_client, mock_entry) -> None:
    """Fresh bridge clears inactive discovery topics once and marks availability offline on auth_failed."""
    from custom_components.vidaa.mqtt.bridge import VidaaMqttBridge

    mock_entry.options = MappingProxyType(
        {
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv",
            CONF_MQTT_ALLOW_COMMANDS: False,
            CONF_MQTT_DISCOVERY: True,
        }
    )
    mock_client.connected = True
    mock_client.auth_failed = False

    published: list[tuple[str, str, bool]] = []

    async def fake_publish(_hass, topic, payload, qos=0, retain=False):
        published.append((topic, payload, retain))

    hass = _make_hass()
    hass.async_create_background_task = MagicMock(side_effect=lambda coro, _name=None: asyncio.create_task(coro))
    with (
        patch("custom_components.vidaa.mqtt.bridge.is_mqtt_loaded", return_value=True),
        patch("custom_components.vidaa.mqtt.publisher.mqtt.async_publish", side_effect=fake_publish),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", AsyncMock(return_value=MagicMock())),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe_connection_status", return_value=MagicMock()),
    ):
        bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
        assert await bridge.async_start() is True

        # Switch/number/select topics from a prior allow_commands=True session are cleared once
        cleared_switch = [
            t
            for t, p, r in published
            if t.endswith("/switch/vidaa_test_entry_id/power/config") and p == "" and r is True
        ]
        assert len(cleared_switch) == 1

        # Second publish does not re-clear already-cleared stale topics
        before = len(published)
        await bridge._async_publish_discovery()
        assert len(published) == before

        # auth_failed callback marks availability offline
        auth_cb = mock_client.register_auth_failed_callback.call_args[0][0]
        mock_client.auth_failed = True
        auth_cb(mock_client)
        await asyncio.gather(*list(bridge._background_tasks), return_exceptions=True)
        assert published[-1] == ("vidaa/test_tv/availability", "offline", True)
