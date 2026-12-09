"""Unit tests for VidaaMqttBridge lifecycle, publishing, and command handling."""

from __future__ import annotations

import json
import logging
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.mqtt import ReceiveMessage

from custom_components.vidaa import async_setup_entry, async_unload_entry
from custom_components.vidaa.const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
)
from custom_components.vidaa.diagnostics import async_get_config_entry_diagnostics
from custom_components.vidaa.mqtt.bridge import VidaaMqttBridge, is_mqtt_available
from custom_components.vidaa.mqtt.schema import is_mqtt_loaded


def _make_hass(*, mqtt_loaded: bool = True) -> MagicMock:
    hass = MagicMock()
    hass.config = SimpleNamespace(components={"mqtt"} if mqtt_loaded else set())
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[])
    hass.bus = MagicMock()
    hass.bus.async_listen_once = MagicMock(return_value=MagicMock())
    hass.loop = SimpleNamespace()  # No call_later so tasks run directly via async_create_background_task
    created_coros: list = []

    def _spawn(coro, _name=None):
        created_coros.append(coro)
        coro.close()
        return MagicMock()

    hass.async_create_background_task = MagicMock(side_effect=_spawn)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass._created_coros = created_coros
    return hass


@pytest.mark.anyio
async def test_bridge_noop_when_ha_mqtt_unavailable(mock_client, mock_entry) -> None:
    """Bridge gracefully skips startup if HA MQTT integration is not loaded."""
    hass = _make_hass(mqtt_loaded=False)
    assert is_mqtt_available(hass) is False

    bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
    started = await bridge.async_start()
    assert started is False
    assert bridge.get_diagnostics_status()["active"] is False


@pytest.mark.anyio
async def test_bridge_publish_dedup_individual_and_stop(mock_client, mock_entry) -> None:
    """Bridge publishes availability/state/info/individual topics, deduplicates, and cleans up on stop."""
    hass = _make_hass(mqtt_loaded=True)
    mock_entry.options = {
        CONF_ENABLE_MQTT: True,
        CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv",
        CONF_MQTT_ALLOW_COMMANDS: False,
        CONF_MQTT_INDIVIDUAL_TOPICS: True,
    }
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.state = "on"
    mock_client.volume = 15
    mock_client.muted = False
    mock_client.current_source = "HDMI 1"
    mock_client.current_app = "YouTube"
    mock_client.sources = [{"sourcename": "HDMI 1"}]
    mock_client.apps = [{"appName": "YouTube"}]

    published: list[tuple[str, str, bool]] = []

    async def _fake_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        published.append((topic, payload, retain))

    with (
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_fake_publish),
        patch(
            "custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", AsyncMock(return_value=MagicMock())
        ) as mock_sub,
    ):
        bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
        assert await bridge.async_start() is True
        # Only <prefix>/get is subscribed when allow_commands=False
        mock_sub.assert_awaited_once()
        assert mock_sub.call_args.args[1] == "vidaa/test_tv/get"

        topics = [t for t, _, _ in published]
        assert "vidaa/test_tv/availability" in topics
        assert "vidaa/test_tv/state" in topics
        assert "vidaa/test_tv/info" in topics
        assert "vidaa/test_tv/power" in topics
        assert "vidaa/test_tv/volume" in topics

        # Deduplication: re-publishing unchanged state produces zero new messages
        count_before = len(published)
        await bridge._async_publish_state()
        await bridge._async_publish_info()
        assert len(published) == count_before

        # Changing volume only updates state JSON + volume individual topic
        mock_client.volume = 22
        await bridge._async_publish_state()
        new_topics = [t for t, _, _ in published[count_before:]]
        assert new_topics == ["vidaa/test_tv/state", "vidaa/test_tv/volume"]

        await bridge.async_stop()
        assert published[-1] == ("vidaa/test_tv/availability", "offline", True)


@pytest.mark.anyio
async def test_bridge_commands_ignore_retained_and_publish_result(mock_client, mock_entry) -> None:
    """Command listener ignores retained messages and publishes command_result for live commands."""
    hass = _make_hass(mqtt_loaded=True)
    mock_entry.options = {
        CONF_ENABLE_MQTT: True,
        CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv",
        CONF_MQTT_ALLOW_COMMANDS: True,
    }
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = True
    mock_client.async_set_volume = AsyncMock(return_value=True)

    published: list[tuple[str, str, bool]] = []
    unsub_mock = MagicMock()

    async def _fake_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        published.append((topic, payload, retain))

    with (
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_fake_publish),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", AsyncMock(return_value=unsub_mock)),
    ):
        bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
        assert await bridge.async_start() is True
        assert bridge.get_diagnostics_status()["subscribed"] is True

        # Retained command must be ignored
        await bridge._on_command_message(ReceiveMessage("vidaa/test_tv/set/volume", b"40", retain=True))
        mock_client.async_set_volume.assert_not_awaited()

        # Live command executes and emits non-retained command_result
        await bridge._on_command_message(ReceiveMessage("vidaa/test_tv/set/volume", b"40", retain=False))
        mock_client.async_set_volume.assert_awaited_once_with(40)
        assert published[-1][0] == "vidaa/test_tv/command_result"
        assert published[-1][2] is False
        assert json.loads(published[-1][1]) == {"command": "volume", "status": "ok"}

        await bridge.async_stop()
        assert unsub_mock.call_count == 3


@pytest.mark.anyio
async def test_bridge_get_refresh_reconnect_republish_and_command_lock(mock_client, mock_entry) -> None:
    """<prefix>/get and broker reconnect re-publish state; concurrent commands serialize via lock."""
    import asyncio

    hass = _make_hass(mqtt_loaded=True)
    mock_entry.options = {
        CONF_ENABLE_MQTT: True,
        CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv",
        CONF_MQTT_ALLOW_COMMANDS: True,
    }
    mock_client.connected = True
    mock_client.auth_failed = False
    mock_client.is_on = True
    mock_client.state = "on"
    mock_client.volume = 10

    published: list[tuple[str, str, bool]] = []
    status_cbs: list = []

    async def _fake_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        published.append((topic, payload, retain))

    def _fake_sub_status(_hass, cb):
        status_cbs.append(cb)
        return MagicMock()

    in_flight = 0
    max_concurrent = 0

    async def _slow_set_volume(_vol):
        nonlocal in_flight, max_concurrent
        in_flight += 1
        max_concurrent = max(max_concurrent, in_flight)
        await asyncio.sleep(0.02)
        in_flight -= 1
        return True

    mock_client.async_set_volume = AsyncMock(side_effect=_slow_set_volume)

    with (
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_fake_publish),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", AsyncMock(return_value=MagicMock())),
        patch(
            "custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe_connection_status", side_effect=_fake_sub_status
        ),
    ):
        bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
        assert await bridge.async_start() is True
        count_initial = len(published)

        # Retained /get is ignored
        await bridge._on_get_message(ReceiveMessage("vidaa/test_tv/get", b"", retain=True))
        assert len(published) == count_initial

        # Live /get resets cache and re-publishes availability, state, info
        await bridge._on_get_message(ReceiveMessage("vidaa/test_tv/get", b"", retain=False))
        repub_topics = [t for t, _, _ in published[count_initial:]]
        assert repub_topics == ["vidaa/test_tv/availability", "vidaa/test_tv/state", "vidaa/test_tv/info"]

        # Broker reconnect callback spawns _async_republish_all
        assert len(status_cbs) == 1
        status_cbs[0](True)
        assert hass.async_create_background_task.called

        # Live /get with "poll" queries live TV state before re-publishing
        mock_client.async_query_initial_state = AsyncMock()
        await bridge._on_get_message(ReceiveMessage("vidaa/test_tv/get", b"poll", retain=False))
        mock_client.async_query_initial_state.assert_awaited_once_with(min_interval=0.0)

        # Concurrent commands serialize cleanly through _command_lock
        await asyncio.gather(
            bridge._on_command_message(ReceiveMessage("vidaa/test_tv/set/volume", b"20", retain=False)),
            bridge._on_command_message(ReceiveMessage("vidaa/test_tv/set/volume", b"30", retain=False)),
        )
        assert max_concurrent == 1

        await bridge.async_stop()


@pytest.mark.anyio
async def test_bridge_auto_starts_when_mqtt_loads_late(mock_client, mock_entry) -> None:
    """Bridge listens for EVENT_COMPONENT_LOADED and auto-starts when 'mqtt' loads later."""
    hass = _make_hass(mqtt_loaded=False)
    unsub_comp = MagicMock()
    hass.bus.async_listen = MagicMock(return_value=unsub_comp)

    bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
    assert await bridge.async_start() is False
    hass.bus.async_listen.assert_called_once()

    # Non-mqtt component load is ignored
    bridge._on_component_loaded(SimpleNamespace(data={"component": "hue"}))
    hass.async_create_background_task.assert_not_called()

    # mqtt component load unsubscribes listener and spawns async_start
    bridge._on_component_loaded(SimpleNamespace(data={"component": "mqtt"}))
    unsub_comp.assert_called_once()
    hass.async_create_background_task.assert_called_once()
    await bridge.async_stop()


@pytest.mark.anyio
async def test_bridge_publish_errors_are_nonfatal_and_throttled(mock_client, mock_entry, caplog) -> None:
    """External MQTT broker failures log WARNING once and do not raise."""
    hass = _make_hass(mqtt_loaded=True)
    mock_entry.options = {CONF_ENABLE_MQTT: True, CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv"}
    bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
    bridge._active = True

    caplog.set_level(logging.DEBUG)
    with patch(
        "custom_components.vidaa.mqtt.bridge.mqtt.async_publish",
        AsyncMock(side_effect=RuntimeError("broker offline")),
    ):
        assert await bridge._async_safe_publish("vidaa/test_tv/state", "{}", retain=True) is False
        assert await bridge._async_safe_publish("vidaa/test_tv/state", "{}", retain=True) is False

    warnings = [r for r in caplog.records if r.levelno == logging.WARNING and "Failed to publish MQTT" in r.message]
    assert len(warnings) == 1


@pytest.mark.anyio
async def test_entry_lifecycle_and_diagnostics_include_mqtt_bridge(mock_client, mock_entry) -> None:
    """async_setup_entry starts MQTT bridge when enabled, diagnostics exposes it, unload stops it."""
    hass = _make_hass(mqtt_loaded=True)
    hass.config_entries.async_forward_entry_setups = AsyncMock()
    hass.config_entries.async_unload_platforms = AsyncMock(return_value=True)
    hass.config_entries.async_entries = MagicMock(return_value=[])
    hass.loop = None

    mock_entry.version = 2
    mock_entry.minor_version = 3
    mock_entry.data = {
        "ip_address": "192.168.1.100",
        "mac_address": "e8:51:77:aa:bb:cc",
        "auth_profile": "legacy",
        "use_ssl": False,
        "access_token": "tok",
        "client_id": "cid",
        "username": "user",
    }
    mock_entry.options = {CONF_ENABLE_MQTT: True, CONF_MQTT_TOPIC_PREFIX: "vidaa/living_room_tv"}

    mock_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    mock_client.async_connect_and_run = AsyncMock()
    mock_client.async_disconnect = AsyncMock()
    mock_client.async_get_device_fingerprint = AsyncMock(return_value={})
    mock_client.topics = SimpleNamespace(ui="u", platform="p", mobile="m")

    with (
        patch("custom_components.vidaa.VidaaClient", return_value=mock_client),
        patch("custom_components.vidaa.async_get_clientsession", return_value=MagicMock()),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", AsyncMock()),
    ):
        assert await async_setup_entry(hass, mock_entry) is True
        assert mock_entry.runtime_data.mqtt_bridge is not None
        assert mock_entry.runtime_data.mqtt_bridge.get_diagnostics_status()["active"] is True

        diag = await async_get_config_entry_diagnostics(hass, mock_entry)
        assert diag["mqtt_bridge"]["active"] is True
        assert diag["mqtt_bridge"]["topic_prefix"] == "vidaa/living_room_tv"

        assert await async_unload_entry(hass, mock_entry) is True
        assert mock_entry.runtime_data.mqtt_bridge.get_diagnostics_status()["active"] is False


@pytest.mark.anyio
async def test_bridge_callbacks_marked_with_hass_callback_and_setup_retry_listener(mock_client, mock_entry) -> None:
    """Event/status listeners use @callback and SETUP_RETRY attaches EVENT_COMPONENT_LOADED listener."""
    assert getattr(VidaaMqttBridge._on_component_loaded, "_hass_callback", False) is True
    assert getattr(VidaaMqttBridge._on_mqtt_connection_status, "_hass_callback", False) is True

    hass = _make_hass(mqtt_loaded=False)
    hass.config_entries.async_entries = MagicMock(return_value=[SimpleNamespace(disabled_by=None)])
    unsub_comp = MagicMock()
    hass.bus.async_listen = MagicMock(return_value=unsub_comp)

    assert is_mqtt_available(hass) is True
    assert is_mqtt_loaded(hass) is False

    bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
    assert await bridge.async_start() is False
    hass.bus.async_listen.assert_called_once()

    # Also attaches listener if mqtt is loaded but async_wait_for_mqtt_client returns False
    hass_loaded = _make_hass(mqtt_loaded=True)
    hass_loaded.bus.async_listen = MagicMock(return_value=MagicMock())
    bridge_timeout = VidaaMqttBridge(hass_loaded, mock_entry, mock_client)
    with patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=False)):
        assert await bridge_timeout.async_start() is False
    hass_loaded.bus.async_listen.assert_called_once()
    await bridge.async_stop()
    await bridge_timeout.async_stop()


@pytest.mark.anyio
async def test_bridge_availability_serialization_and_stop_race(mock_client, mock_entry) -> None:
    """Availability publishes serialize so rapid transitions and stop() end in the true final state."""
    import asyncio

    hass = _make_hass(mqtt_loaded=True)
    mock_entry.options = {CONF_ENABLE_MQTT: True, CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv"}
    bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
    bridge._active = True

    published: list[tuple[str, str]] = []
    first_publish_started = asyncio.Event()
    release_first_publish = asyncio.Event()

    async def _slow_first_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        if len(published) == 0:
            first_publish_started.set()
            await release_first_publish.wait()
        published.append((topic, payload))

    with patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_slow_first_publish):
        t_off = asyncio.create_task(bridge._async_publish_availability(online=False))
        await first_publish_started.wait()
        t_on = asyncio.create_task(bridge._async_publish_availability(online=True))
        await asyncio.sleep(0)
        release_first_publish.set()
        await asyncio.gather(t_off, t_on)

    assert published == [("vidaa/test_tv/availability", "offline"), ("vidaa/test_tv/availability", "online")]

    # Stop racing an in-flight online=True publish ends on offline
    published.clear()
    bridge._last_availability = None
    first_publish_started.clear()
    release_first_publish.clear()
    with patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_slow_first_publish):
        t_on2 = asyncio.create_task(bridge._async_publish_availability(online=True))
        await first_publish_started.wait()
        t_stop = asyncio.create_task(bridge.async_stop())
        await asyncio.sleep(0)
        release_first_publish.set()
        await asyncio.gather(t_on2, t_stop)

    assert published[-1] == ("vidaa/test_tv/availability", "offline")


@pytest.mark.anyio
async def test_bridge_start_stop_and_concurrent_start_races(mock_client, mock_entry) -> None:
    """async_stop during wait/subscribe cleans up cleanly; concurrent async_start does not double-register."""
    import asyncio

    # 1. Stop during async_wait_for_mqtt_client
    hass = _make_hass(mqtt_loaded=True)
    mock_entry.options = {CONF_ENABLE_MQTT: True, CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv"}
    bridge = VidaaMqttBridge(hass, mock_entry, mock_client)

    wait_entered = asyncio.Event()
    release_wait = asyncio.Event()

    async def _slow_wait(_hass):
        wait_entered.set()
        await release_wait.wait()
        return True

    with patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", side_effect=_slow_wait):
        start_task = asyncio.create_task(bridge.async_start())
        await wait_entered.wait()
        # Concurrent start while already starting returns False
        assert await bridge.async_start() is False
        await bridge.async_stop()
        release_wait.set()
        assert await start_task is False

    assert bridge._active is False
    assert bridge._registered_callbacks == []

    # 2. Stop during async_subscribe immediately unsubscribes late subscription
    bridge2 = VidaaMqttBridge(hass, mock_entry, mock_client)
    sub_entered = asyncio.Event()
    release_sub = asyncio.Event()
    late_unsub = MagicMock()

    async def _slow_subscribe(_hass, _topic, _cb, qos=0, **_kwargs):
        sub_entered.set()
        await release_sub.wait()
        return late_unsub

    with (
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", AsyncMock()),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", side_effect=_slow_subscribe),
    ):
        start_task2 = asyncio.create_task(bridge2.async_start())
        await sub_entered.wait()
        await bridge2.async_stop()
        release_sub.set()
        assert await start_task2 is False

    late_unsub.assert_called_once()
    assert bridge2._active is False
