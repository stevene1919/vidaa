"""Unit tests for VidaaMqttBridge lifecycle, publishing, and command handling."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa import async_setup_entry, async_unload_entry
from custom_components.vidaa.const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
)
from custom_components.vidaa.diagnostics import async_get_config_entry_diagnostics
from custom_components.vidaa.mqtt.bridge import VidaaMqttBridge, is_mqtt_available
from custom_components.vidaa.mqtt.schema import is_mqtt_loaded
from tests.mqtt.test_mqtt_bridge import (
    _make_hass,
)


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


@pytest.mark.anyio
async def test_bridge_stop_cancels_in_flight_background_tasks_before_offline(mock_client, mock_entry) -> None:
    """async_stop cancels/drains spawned background tasks before publishing offline, and individual loop respects _active."""
    import asyncio

    hass = _make_hass(mqtt_loaded=True)
    hass.async_create_background_task = MagicMock(side_effect=lambda coro, _name=None: asyncio.create_task(coro))
    mock_entry.options = {
        CONF_ENABLE_MQTT: True,
        CONF_MQTT_TOPIC_PREFIX: "vidaa/test_tv",
        CONF_MQTT_INDIVIDUAL_TOPICS: True,
    }
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.state = "on"
    mock_client.volume = 10

    published: list[tuple[str, str]] = []
    block_publish = asyncio.Event()
    blocked_once = asyncio.Event()
    should_block = False

    async def _fake_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        if should_block and not blocked_once.is_set():
            blocked_once.set()
            await block_publish.wait()
        published.append((topic, payload))

    with (
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_fake_publish),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", AsyncMock(return_value=MagicMock())),
    ):
        bridge = VidaaMqttBridge(hass, mock_entry, mock_client)
        assert await bridge.async_start() is True

        # Trigger a background state publish that blocks mid-flight
        should_block = True
        mock_client.volume = 25
        bridge._on_state_event()
        await blocked_once.wait()
        assert len(bridge._background_tasks) == 1

        # async_stop must cancel and drain the in-flight task, then publish offline last
        await bridge.async_stop()
        assert bridge._background_tasks == set()
        assert published[-1] == ("vidaa/test_tv/availability", "offline")

        # Calling _async_publish_state when _active flips False mid-loop aborts before remaining individual topics
        should_block = False
        count_before = len(published)
        bridge._active = True
        bridge._last_state_json = None

        async def _deactivate_on_state(_hass, topic, payload, qos=0, retain=False, **_kwargs):
            published.append((topic, payload))
            if topic == "vidaa/test_tv/state":
                bridge._active = False

        with patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_deactivate_on_state):
            await bridge._async_publish_state()

        assert len(published) == count_before + 1
        assert published[-1][0] == "vidaa/test_tv/state"
