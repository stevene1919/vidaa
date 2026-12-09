"""Tests for Hisense VIDAA custom integration services."""

from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError

from custom_components.vidaa import async_setup
from custom_components.vidaa.const import (
    ATTR_ACTION,
    ATTR_CHANNEL,
    ATTR_CONFIRM,
    ATTR_DELAY,
    ATTR_KEY,
    ATTR_MENU_ID,
    ATTR_MENU_VALUE,
    ATTR_REPEAT,
    ATTR_SEQUENCE,
    ATTR_TEXT,
    DOMAIN,
    SERVICE_CHANGE_CHANNEL,
    SERVICE_SEND_KEY,
    SERVICE_SEND_KEY_SEQUENCE,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SET_PICTURE_SETTING,
    SERVICE_SET_SOUND_SETTING,
)
from tests.services.test_services import (
    ALL_SERVICE_NAMES,
    _field,
    _register_handlers,
    _two_tv_hass,
)


@pytest.mark.anyio
async def test_picture_sound_and_text_input_services():
    """Test set_picture_setting, set_sound_setting, and send_text_input services."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    registered_services = {}

    def mock_async_register(domain, service, handler, *args, **kwargs):
        registered_services[f"{domain}.{service}"] = handler

    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.services.async_register = MagicMock(side_effect=mock_async_register)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    mock_client = MagicMock()
    mock_client.ip = "192.168.1.100"
    mock_client.async_send_command = AsyncMock(side_effect=mock_client.send_command)
    mock_client.async_set_picture_setting = AsyncMock(side_effect=mock_client.set_picture_setting)
    mock_client.async_set_sound_setting = AsyncMock(side_effect=mock_client.set_sound_setting)
    mock_client.async_send_text_input = AsyncMock(side_effect=mock_client.send_text_input)
    hass.data[DOMAIN] = {"entry_1": {"client": mock_client}}

    await async_setup(hass, {})

    # Picture setting
    call_pic = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SET_PICTURE_SETTING,
        data={ATTR_MENU_ID: "picture_mode", ATTR_MENU_VALUE: "Cinema Night"},
    )
    res_pic = await registered_services[f"{DOMAIN}.{SERVICE_SET_PICTURE_SETTING}"](call_pic)
    mock_client.set_picture_setting.assert_called_with("picture_mode", "Cinema Night")
    assert res_pic["menu_id"] == "picture_mode"

    # Sound setting
    call_snd = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SET_SOUND_SETTING,
        data={ATTR_MENU_ID: "sound_mode", ATTR_MENU_VALUE: "Theater"},
    )
    res_snd = await registered_services[f"{DOMAIN}.{SERVICE_SET_SOUND_SETTING}"](call_snd)
    mock_client.set_sound_setting.assert_called_with("sound_mode", "Theater")
    assert res_snd["menu_value"] == "Theater"

    # Text input
    call_txt = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_TEXT_INPUT,
        data={ATTR_TEXT: "hello world", ATTR_ACTION: "insert"},
    )
    res_txt = await registered_services[f"{DOMAIN}.{SERVICE_SEND_TEXT_INPUT}"](call_txt)
    mock_client.send_text_input.assert_called_with("hello world", "insert")
    assert res_txt["text"] == "hello world"


@pytest.mark.anyio
async def test_services_register_schemas_that_coerce_repeat_and_delay():
    """[F8-leg2] every service declares a schema; repeat/delay are coerced."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {DOMAIN: {}}
    registered_schemas = {}

    def _record(domain, service, handler, schema=None, **kwargs):
        registered_schemas[service] = schema

    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.services.async_register = MagicMock(side_effect=_record)

    await async_setup(hass, {})

    for service in ALL_SERVICE_NAMES:
        assert isinstance(registered_schemas[service], vol.Schema), service

    fields = registered_schemas[SERVICE_SEND_KEY].schema
    assert _field(fields, ATTR_KEY) is str
    assert isinstance(_field(fields, ATTR_REPEAT), vol.Coerce)
    assert _field(fields, ATTR_REPEAT).type is int
    assert isinstance(_field(fields, ATTR_DELAY), vol.Coerce)
    assert _field(fields, ATTR_DELAY).type is float

    # the target selector keys must stay accepted, otherwise HA rejects every call
    for key in (
        "entity_id",
        "device_id",
        "area_id",
        "floor_id",
        "label_id",
        "entry_id",
        "ip_address",
        "mac_address",
    ):
        assert _field(fields, key) is not None


@pytest.mark.anyio
async def test_call_against_disconnected_tvs_raises_not_connected():
    """[F8-leg2] a call that can only reach disconnected TVs must raise not_connected."""
    hass, client_living, client_kitchen = _two_tv_hass()
    handlers = await _register_handlers(hass)
    client_living.connected = False
    client_kitchen.connected = False

    call = ServiceCall(domain=DOMAIN, service=SERVICE_SEND_KEY, data={ATTR_KEY: "KEY_HOME", "entity_id": "all"})

    with pytest.raises(ServiceValidationError) as err:
        await handlers[SERVICE_SEND_KEY](call)

    assert err.value.translation_key == "not_connected"
    client_living.send_command.assert_not_called()
    client_kitchen.send_command.assert_not_called()


@pytest.mark.anyio
async def test_call_against_auth_failed_tvs_raises_auth_required():
    """Verify that a service call targeted at an auth_failed TV raises auth_required."""
    hass, client_living, client_kitchen = _two_tv_hass()
    handlers = await _register_handlers(hass)
    client_living.connected = False
    client_living.auth_failed = True
    client_kitchen.connected = False

    call = ServiceCall(domain=DOMAIN, service=SERVICE_SEND_KEY, data={ATTR_KEY: "KEY_HOME", "entity_id": "all"})

    with pytest.raises(ServiceValidationError) as err:
        await handlers[SERVICE_SEND_KEY](call)

    assert err.value.translation_key == "auth_required"


@pytest.mark.anyio
async def test_send_key_sequence_service():
    """Test send_key_sequence service with list and comma-separated string."""
    hass, client_living, _client_kitchen = _two_tv_hass()
    client_living.ip = "10.0.0.1"
    handlers = await _register_handlers(hass)
    client_living.connected = True

    # Test list sequence
    call = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY_SEQUENCE,
        data={
            ATTR_SEQUENCE: ["home", "down", "ok"],
            ATTR_DELAY: 0.01,
            "ip_address": "10.0.0.1",
        },
    )
    result = await handlers[SERVICE_SEND_KEY_SEQUENCE](call)
    assert result["sequence"] == ["home", "down", "ok"]
    assert client_living.send_command.call_count == 3
    client_living.send_command.assert_any_call("home")
    client_living.send_command.assert_any_call("down")
    client_living.send_command.assert_any_call("ok")

    # Test comma-separated string
    client_living.send_command.reset_mock()
    call_str = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY_SEQUENCE,
        data={
            ATTR_SEQUENCE: "back, menu",
            ATTR_DELAY: 0.01,
            "ip_address": "10.0.0.1",
        },
    )
    result_str = await handlers[SERVICE_SEND_KEY_SEQUENCE](call_str)
    assert result_str["sequence"] == ["back", "menu"]
    assert client_living.send_command.call_count == 2

    # Test empty sequence validation
    call_empty = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY_SEQUENCE,
        data={
            ATTR_SEQUENCE: [],
            "ip_address": "10.0.0.1",
        },
    )
    with pytest.raises(ServiceValidationError):
        await handlers[SERVICE_SEND_KEY_SEQUENCE](call_empty)


@pytest.mark.anyio
async def test_change_channel_service():
    """Test change_channel service dispatches digits and confirmation key."""
    hass, client_living, _client_kitchen = _two_tv_hass()
    client_living.ip = "10.0.0.1"
    handlers = await _register_handlers(hass)
    client_living.connected = True

    # Tune to channel 701 with confirmation
    call = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_CHANGE_CHANNEL,
        data={
            ATTR_CHANNEL: 701,
            ATTR_CONFIRM: True,
            ATTR_DELAY: 0.01,
            "ip_address": "10.0.0.1",
        },
    )
    result = await handlers[SERVICE_CHANGE_CHANNEL](call)
    assert result["digits"] == ["7", "0", "1"]
    assert result["confirmed"] is True
    # Digits KEY_7, KEY_0, KEY_1 and confirmation KEY_OK
    assert client_living.send_command.call_count == 4
    calls = [c[0][0] for c in client_living.send_command.call_args_list]
    assert calls == ["KEY_7", "KEY_0", "KEY_1", "KEY_OK"]

    # Tune without confirmation
    client_living.send_command.reset_mock()
    call_no_confirm = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_CHANGE_CHANNEL,
        data={
            ATTR_CHANNEL: "12",
            ATTR_CONFIRM: False,
            ATTR_DELAY: 0.01,
            "ip_address": "10.0.0.1",
        },
    )
    result_no_confirm = await handlers[SERVICE_CHANGE_CHANNEL](call_no_confirm)
    assert result_no_confirm["confirmed"] is False
    assert client_living.send_command.call_count == 2
    calls_no_confirm = [c[0][0] for c in client_living.send_command.call_args_list]
    assert calls_no_confirm == ["KEY_1", "KEY_2"]

    # Invalid channel with no digits
    call_invalid = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_CHANGE_CHANNEL,
        data={
            ATTR_CHANNEL: "invalid",
            "ip_address": "10.0.0.1",
        },
    )
    with pytest.raises(ServiceValidationError):
        await handlers[SERVICE_CHANGE_CHANNEL](call_invalid)


def test_services_helpers() -> None:
    """Test service helper functions."""
    from custom_components.vidaa.services import (
        _as_id_set,
        parse_key_sequence,
    )

    assert _as_id_set(None) == set()
    assert _as_id_set("living_room") == {"living_room"}
    assert _as_id_set(["room_1", "room_2"]) == {"room_1", "room_2"}

    assert parse_key_sequence("KEY_HOME, KEY_UP, KEY_OK") == ["KEY_HOME", "KEY_UP", "KEY_OK"]
    assert parse_key_sequence(["KEY_1", "KEY_2"]) == ["KEY_1", "KEY_2"]
    assert parse_key_sequence(None) == []
    assert parse_key_sequence("") == []
