"""Unit tests for extended VIDAA device triggers (app, source, MQTT link status)."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE

from custom_components.vidaa.const import DOMAIN
from custom_components.vidaa.device_trigger import (
    async_attach_trigger,
    async_get_trigger_capabilities,
    async_validate_trigger_config,
)
from custom_components.vidaa.triggers.device_events import (
    EVENT_DEVICE_TRIGGER,
    TRIGGER_ACTIVE_APP_CHANGED,
    TRIGGER_INPUT_SOURCE_CHANGED,
    TRIGGER_MQTT_CONNECTION_LOST,
    TRIGGER_MQTT_CONNECTION_RESTORED,
    register_device_trigger_hooks,
)


def _make_hass():
    hass = MagicMock()
    listeners: dict[str, list] = {}

    def _listen(event_type, cb):
        listeners.setdefault(event_type, []).append(cb)
        return lambda: listeners[event_type].remove(cb) if cb in listeners[event_type] else None

    def _fire(event_type, event_data=None):
        event = SimpleNamespace(event_type=event_type, data=event_data or {}, context=None)
        for cb in list(listeners.get(event_type, [])):
            cb(event)

    hass.bus = MagicMock()
    hass.bus.async_listen = MagicMock(side_effect=_listen)
    hass.bus.async_fire = MagicMock(side_effect=_fire)
    return hass


@pytest.mark.anyio
async def test_extended_device_trigger_validation_and_capabilities() -> None:
    """Validate extended device trigger types and optional 'to' capability field."""
    hass = _make_hass()
    mock_entry = MagicMock(domain=DOMAIN, state=ConfigEntryState.LOADED)
    hass.config_entries.async_get_entry.return_value = mock_entry
    dev_entry = SimpleNamespace(id="dev_1", name="TV", name_by_user="TV", config_entries=["e1"])

    with patch("custom_components.vidaa.helpers.dr.async_get") as mock_dr:
        mock_dr.return_value.async_get.return_value = dev_entry
        cfg = {
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_DEVICE_ID: "dev_1",
            CONF_TYPE: TRIGGER_ACTIVE_APP_CHANGED,
            "to": "YouTube",
        }
        assert await async_validate_trigger_config(hass, cfg) == cfg

    caps = await async_get_trigger_capabilities(hass, {CONF_TYPE: TRIGGER_ACTIVE_APP_CHANGED})
    assert "extra_fields" in caps
    assert await async_get_trigger_capabilities(hass, {CONF_TYPE: TRIGGER_MQTT_CONNECTION_LOST}) == {}


@pytest.mark.anyio
async def test_device_trigger_hooks_and_bus_listeners() -> None:
    """Client state and connection callbacks emit device trigger events caught by attached triggers."""
    hass = _make_hass()
    callbacks: dict[str, list] = {}

    client = MagicMock()
    client.current_app = None
    client.current_source = "HDMI 1"
    client.connected = True
    client.register_state_callback = lambda cb: callbacks.setdefault("state", []).append(cb)
    client.unregister_state_callback = lambda cb: callbacks.get("state", []).remove(cb)
    client.register_connected_callback = lambda cb: callbacks.setdefault("connected", []).append(cb)
    client.unregister_connected_callback = lambda cb: callbacks.get("connected", []).remove(cb)
    client.register_disconnected_callback = lambda cb: callbacks.setdefault("disconnected", []).append(cb)
    client.unregister_disconnected_callback = lambda cb: callbacks.get("disconnected", []).remove(cb)

    unloads: list = []
    entry = MagicMock()
    entry.entry_id = "entry_1"
    entry.async_on_unload = unloads.append

    dev_entry = SimpleNamespace(id="dev_1", name="TV", name_by_user="TV", config_entries=["entry_1"])
    dev_reg = MagicMock()
    dev_reg.async_get.return_value = dev_entry
    dev_reg.async_get_device_by_identifier.return_value = dev_entry

    fired: list[tuple[str, dict]] = []

    def _on_trigger(trigger_type):
        def _action(payload, _ctx=None):
            fired.append((trigger_type, payload["trigger"]))

        return _action

    with (
        patch("custom_components.vidaa.triggers.device_events.dr.async_get", return_value=dev_reg),
        patch("custom_components.vidaa.helpers.dr.async_get", return_value=dev_reg),
    ):
        register_device_trigger_hooks(hass, entry, client)

        unsub_app = await async_attach_trigger(
            hass,
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: "dev_1",
                CONF_TYPE: TRIGGER_ACTIVE_APP_CHANGED,
                "to": "youtube",
            },
            _on_trigger(TRIGGER_ACTIVE_APP_CHANGED),
            {},
        )
        unsub_src = await async_attach_trigger(
            hass,
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: "dev_1",
                CONF_TYPE: TRIGGER_INPUT_SOURCE_CHANGED,
            },
            _on_trigger(TRIGGER_INPUT_SOURCE_CHANGED),
            {},
        )
        unsub_lost = await async_attach_trigger(
            hass,
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: "dev_1",
                CONF_TYPE: TRIGGER_MQTT_CONNECTION_LOST,
            },
            _on_trigger(TRIGGER_MQTT_CONNECTION_LOST),
            {},
        )
        unsub_restored = await async_attach_trigger(
            hass,
            {
                CONF_PLATFORM: "device",
                CONF_DOMAIN: DOMAIN,
                CONF_DEVICE_ID: "dev_1",
                CONF_TYPE: TRIGGER_MQTT_CONNECTION_RESTORED,
            },
            _on_trigger(TRIGGER_MQTT_CONNECTION_RESTORED),
            {},
        )

        # App change to Netflix is filtered out by 'to: youtube'; YouTube matches
        client.current_app = "Netflix"
        callbacks["state"][0]({})
        assert fired == []

        client.current_app = "YouTube"
        client.current_source = "HDMI 2"
        callbacks["state"][0]({})
        assert [t for t, _ in fired] == [TRIGGER_ACTIVE_APP_CHANGED, TRIGGER_INPUT_SOURCE_CHANGED]
        assert fired[0][1]["to_app"] == "YouTube"
        assert fired[1][1]["from_source"] == "HDMI 1"
        assert fired[1][1]["to_source"] == "HDMI 2"

        client.connected = False
        callbacks["disconnected"][0]()
        client.connected = True
        callbacks["connected"][0]()
        assert [t for t, _ in fired[2:]] == [TRIGGER_MQTT_CONNECTION_LOST, TRIGGER_MQTT_CONNECTION_RESTORED]

        for fn in (unsub_app, unsub_src, unsub_lost, unsub_restored):
            fn()
        for unload_cb in unloads:
            unload_cb()
        assert callbacks["state"] == []
        assert hass.bus.async_fire.called
        assert EVENT_DEVICE_TRIGGER == "vidaa_device_trigger"
