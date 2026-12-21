"""Unit tests for the VIDAA MQTT Bridge options flow step."""

from __future__ import annotations

from types import MappingProxyType, SimpleNamespace
from unittest.mock import MagicMock

import pytest

from custom_components.vidaa.const import (
    CONF_ENABLE_MQTT,
    CONF_MQTT_ALLOW_COMMANDS,
    CONF_MQTT_INDIVIDUAL_TOPICS,
    CONF_MQTT_TOPIC_PREFIX,
)
from custom_components.vidaa.flow.options import VidaaOptionsFlowHandler


def _make_entry(*, options: dict | None = None, title: str = "Living Room TV") -> MagicMock:
    entry = MagicMock()
    entry.entry_id = "entry_1"
    entry.title = title
    entry.data = MappingProxyType({"ip_address": "192.168.1.100", "mac_address": "e8:51:77:aa:bb:cc"})
    entry.options = MappingProxyType(options or {})
    entry.runtime_data = None
    return entry


@pytest.mark.anyio
async def test_mqtt_menu_hidden_when_ha_mqtt_unavailable() -> None:
    """MQTT menu option is hidden when HA MQTT is not loaded and not previously enabled."""
    handler = VidaaOptionsFlowHandler(_make_entry())
    handler.hass = MagicMock()
    handler.hass.config = SimpleNamespace(components=set())
    handler.hass.config_entries.async_entries = MagicMock(return_value=[])

    result = await handler.async_step_init()
    assert "mqtt" not in result["menu_options"]


@pytest.mark.anyio
async def test_mqtt_menu_visible_when_ha_mqtt_loaded_or_previously_enabled() -> None:
    """MQTT menu option is shown when HA MQTT is loaded or when already enabled on the entry."""
    handler = VidaaOptionsFlowHandler(_make_entry())
    handler.hass = MagicMock()
    handler.hass.config = SimpleNamespace(components={"mqtt"})
    handler.hass.config_entries.async_entries = MagicMock(return_value=[])

    result = await handler.async_step_init()
    assert "mqtt" in result["menu_options"]

    # Also shown when HA MQTT was removed so user can disable it cleanly
    handler_prev = VidaaOptionsFlowHandler(_make_entry(options={CONF_ENABLE_MQTT: True}))
    handler_prev.hass = MagicMock()
    handler_prev.hass.config = SimpleNamespace(components=set())
    handler_prev.hass.config_entries.async_entries = MagicMock(return_value=[])

    result_prev = await handler_prev.async_step_init()
    assert "mqtt" in result_prev["menu_options"]


@pytest.mark.anyio
async def test_mqtt_options_form_validation_and_save() -> None:
    """MQTT options form validates topic prefix and persists normalized options."""
    handler = VidaaOptionsFlowHandler(_make_entry())
    handler.hass = MagicMock()

    form = await handler.async_step_mqtt()
    assert form["step_id"] == "mqtt"
    assert form["errors"] == {}

    bad = await handler.async_step_mqtt(
        user_input={
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "vidaa/#",
            CONF_MQTT_ALLOW_COMMANDS: True,
            CONF_MQTT_INDIVIDUAL_TOPICS: False,
        }
    )
    assert bad["type"] == "form"
    assert bad["errors"] == {CONF_MQTT_TOPIC_PREFIX: "invalid_mqtt_topic"}

    saved = await handler.async_step_mqtt(
        user_input={
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "/vidaa/bedroom_tv/",
            CONF_MQTT_ALLOW_COMMANDS: True,
            CONF_MQTT_INDIVIDUAL_TOPICS: True,
        }
    )
    assert saved["type"] == "create_entry"
    assert saved["data"][CONF_ENABLE_MQTT] is True
    assert saved["data"][CONF_MQTT_TOPIC_PREFIX] == "vidaa/bedroom_tv"
    assert saved["data"][CONF_MQTT_ALLOW_COMMANDS] is True
    assert saved["data"][CONF_MQTT_INDIVIDUAL_TOPICS] is True


@pytest.mark.anyio
async def test_mqtt_options_duplicate_prefix_and_status_placeholder() -> None:
    """MQTT options rejects duplicate topic prefixes across TVs and sets mqtt_status placeholder."""
    other_entry = _make_entry(options={CONF_ENABLE_MQTT: True, CONF_MQTT_TOPIC_PREFIX: "vidaa/bedroom_tv"})
    other_entry.entry_id = "entry_2"
    own_entry = _make_entry()

    handler = VidaaOptionsFlowHandler(own_entry)
    handler.hass = MagicMock()
    handler.hass.config = SimpleNamespace(components=set())
    handler.hass.config_entries.async_entries = MagicMock(return_value=[own_entry, other_entry])

    form_warn = await handler.async_step_mqtt()
    assert "Warning:" in form_warn["description_placeholders"]["mqtt_status"]

    handler.hass.config = SimpleNamespace(components={"mqtt"})
    form_ok = await handler.async_step_mqtt()
    assert "active" in form_ok["description_placeholders"]["mqtt_status"]

    dup = await handler.async_step_mqtt(
        user_input={
            CONF_ENABLE_MQTT: True,
            CONF_MQTT_TOPIC_PREFIX: "vidaa/bedroom_tv",
            CONF_MQTT_ALLOW_COMMANDS: False,
            CONF_MQTT_INDIVIDUAL_TOPICS: False,
        }
    )
    assert dup["type"] == "form"
    assert dup["errors"] == {CONF_MQTT_TOPIC_PREFIX: "duplicate_mqtt_topic"}


@pytest.mark.anyio
async def test_mqtt_options_disable_ignores_empty_or_invalid_prefix() -> None:
    """Disabling MQTT succeeds even if topic prefix is cleared or invalid and preserves prior prefix."""
    handler = VidaaOptionsFlowHandler(
        _make_entry(options={CONF_ENABLE_MQTT: True, CONF_MQTT_TOPIC_PREFIX: "vidaa/living_room_tv"})
    )
    handler.hass = MagicMock()

    disabled = await handler.async_step_mqtt(
        user_input={
            CONF_ENABLE_MQTT: False,
            CONF_MQTT_TOPIC_PREFIX: "",
            CONF_MQTT_ALLOW_COMMANDS: False,
            CONF_MQTT_INDIVIDUAL_TOPICS: False,
        }
    )
    assert disabled["type"] == "create_entry"
    assert disabled["data"][CONF_ENABLE_MQTT] is False
    assert disabled["data"][CONF_MQTT_TOPIC_PREFIX] == "vidaa/living_room_tv"
