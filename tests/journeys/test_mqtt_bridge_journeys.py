"""End-to-end journey tests for VidaaMqttBridge + VidaaClient + FakeVidaaTV."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.components.mqtt import ReceiveMessage

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
)
from custom_components.vidaa.mqtt import VidaaMqttBridge
from tests.journeys.fake_tv import FakeVidaaTV, make_journey_entry, make_journey_hass


@pytest.mark.anyio
async def test_mqtt_bridge_end_to_end_journey() -> None:
    """FakeVidaaTV <-> VidaaClient <-> VidaaMqttBridge full publish, refresh, and batch control journey."""
    tv = FakeVidaaTV(in_standby=True, is_awake=False)
    hass = make_journey_hass()
    hass.config = SimpleNamespace(components={"mqtt"})
    hass.bus = MagicMock()
    hass.bus.async_listen_once = MagicMock(return_value=MagicMock())
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[])

    entry = make_journey_entry(
        options={
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "vidaa/journey_tv",
            CONF_MQTT_ALLOW_COMMANDS: True,
            CONF_MQTT_INDIVIDUAL_TOPICS: True,
        }
    )
    client = VidaaClient(
        ip=tv.ip,
        mac=tv.mac,
        client_id="cid",
        username="his$u",
        access_token="valid_access",
        refresh_token="valid_refresh",
        use_ssl=False,
        brand="his",
    )
    client._loop = hass.loop
    client.async_sync_clock = AsyncMock(return_value=0)
    client.send_wake_on_lan = MagicMock(return_value=True)

    published: list[tuple[str, str, bool]] = []
    subscriptions: dict[str, object] = {}

    async def _fake_publish(_hass, topic, payload, qos=0, retain=False, **_kwargs):
        published.append((topic, payload, retain))

    async def _fake_subscribe(_hass, topic, cb, qos=0, **_kwargs):
        subscriptions[topic] = cb
        return MagicMock()

    bridge = VidaaMqttBridge(hass, entry, client)

    with (
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_wait_for_mqtt_client", AsyncMock(return_value=True)),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_publish", side_effect=_fake_publish),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe", side_effect=_fake_subscribe),
        patch("custom_components.vidaa.mqtt.bridge.mqtt.async_subscribe_connection_status", return_value=MagicMock()),
    ):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected and bool(client.app_dict))

            assert await bridge.async_start() is True
            assert "vidaa/journey_tv/get" in subscriptions
            assert "vidaa/journey_tv/set" in subscriptions
            assert "vidaa/journey_tv/set/+" in subscriptions

            latest_state = [json.loads(p) for t, p, _ in published if t == "vidaa/journey_tv/state"][-1]
            assert latest_state["power"] == "off"

            # Batch JSON wake + launch Netflix + set volume 25
            set_cb = subscriptions["vidaa/journey_tv/set"]
            with patch("custom_components.vidaa.tv.actions_power.STANDBY_WAKE_SETTLE_DELAY", 0.0):
                await set_cb(
                    ReceiveMessage(
                        "vidaa/journey_tv/set",
                        b'{"power":"on","app":"Netflix","volume":25}',
                        retain=False,
                    )
                )
            await asyncio.sleep(0.1)

            latest_state = [json.loads(p) for t, p, _ in published if t == "vidaa/journey_tv/state"][-1]
            assert latest_state["power"] == "on"
            assert latest_state["app"] == "Netflix"
            assert latest_state["volume"] == 25

            # Media transport command
            set_sub_cb = subscriptions["vidaa/journey_tv/set/+"]
            await set_sub_cb(ReceiveMessage("vidaa/journey_tv/set/media", b"pause", retain=False))
            assert any(t.endswith("/sendkey") and p == "KEY_PAUSE" for t, p in tv.published)

            # Read-only /get refresh re-publishes availability/state/info and individual topics
            before_get = len(published)
            get_cb = subscriptions["vidaa/journey_tv/get"]
            await get_cb(ReceiveMessage("vidaa/journey_tv/get", b"", retain=False))
            repub_topics = {t for t, _, _ in published[before_get:]}
            assert {
                "vidaa/journey_tv/availability",
                "vidaa/journey_tv/state",
                "vidaa/journey_tv/info",
                "vidaa/journey_tv/power",
                "vidaa/journey_tv/volume",
            } <= repub_topics
        finally:
            await bridge.async_stop()
            assert published[-1] == ("vidaa/journey_tv/availability", "offline", True)
            await client.async_disconnect()
