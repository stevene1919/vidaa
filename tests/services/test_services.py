"""Tests for Hisense VIDAA custom integration services."""

from unittest.mock import AsyncMock, MagicMock

import pytest
import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall

from custom_components.vidaa import async_setup
from custom_components.vidaa.const import (
    ATTR_APP,
    ATTR_DELAY,
    ATTR_KEY,
    ATTR_REPEAT,
    DOMAIN,
    SERVICE_CHANGE_CHANNEL,
    SERVICE_LAUNCH_APP,
    SERVICE_SEND_KEY,
    SERVICE_SEND_KEY_SEQUENCE,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SET_PICTURE_SETTING,
    SERVICE_SET_SOUND_SETTING,
)

ALL_SERVICE_NAMES = [
    SERVICE_SEND_KEY,
    SERVICE_LAUNCH_APP,
    SERVICE_SET_PICTURE_SETTING,
    SERVICE_SET_SOUND_SETTING,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SEND_KEY_SEQUENCE,
    SERVICE_CHANGE_CHANNEL,
]


def _two_tv_hass():
    """Build a hass double with one TV per area/floor and one labelled device."""
    hass = MagicMock(spec=HomeAssistant)
    client_living = MagicMock()
    client_living.ip = "192.168.1.100"
    client_living.mac = "e8:51:77:aa:bb:cc"
    client_living.async_send_command = AsyncMock(side_effect=client_living.send_command)
    client_living.async_launch_app = AsyncMock(side_effect=client_living.launch_app)
    client_living.async_set_picture_setting = AsyncMock(side_effect=client_living.set_picture_setting)
    client_living.async_set_sound_setting = AsyncMock(side_effect=client_living.set_sound_setting)
    client_living.async_send_text_input = AsyncMock(side_effect=client_living.send_text_input)

    client_kitchen = MagicMock()
    client_kitchen.ip = "192.168.1.105"
    client_kitchen.mac = "e8:51:77:aa:bb:ee"
    client_kitchen.async_send_command = AsyncMock(side_effect=client_kitchen.send_command)
    client_kitchen.async_launch_app = AsyncMock(side_effect=client_kitchen.launch_app)
    client_kitchen.async_set_picture_setting = AsyncMock(side_effect=client_kitchen.set_picture_setting)
    client_kitchen.async_set_sound_setting = AsyncMock(side_effect=client_kitchen.set_sound_setting)
    client_kitchen.async_send_text_input = AsyncMock(side_effect=client_kitchen.send_text_input)

    hass.data = {
        DOMAIN: {
            "entry_living": {"client": client_living},
            "entry_kitchen": {"client": client_kitchen},
        }
    }
    return hass, client_living, client_kitchen


async def _register_handlers(hass):
    """Register the integration services on `hass` and return {service: handler}."""
    handlers = {}

    def _record(domain, service, handler, schema=None, **kwargs):
        handlers[service] = handler

    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.services.async_register = MagicMock(side_effect=_record)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    await async_setup(hass, {})
    return handlers


def _field(schema, name):
    """Return the validator `name` is declared with (works with real vol markers)."""
    for key, value in schema.items():
        if key == name or getattr(key, "schema", None) == name:
            return value
    raise AssertionError(f"{name} is not declared in {schema}")


@pytest.mark.anyio
async def test_services_registration_and_send_key():
    """Test registering services and calling send_key service."""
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

    success = await async_setup(hass, {})
    assert success is True

    # Ensure all services registered
    assert f"{DOMAIN}.{SERVICE_SEND_KEY}" in registered_services
    assert f"{DOMAIN}.{SERVICE_LAUNCH_APP}" in registered_services
    assert f"{DOMAIN}.{SERVICE_SET_PICTURE_SETTING}" in registered_services
    assert f"{DOMAIN}.{SERVICE_SET_SOUND_SETTING}" in registered_services
    assert f"{DOMAIN}.{SERVICE_SEND_TEXT_INPUT}" in registered_services

    # Call send_key with repeat and delay
    call_send_key = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY,
        data={ATTR_KEY: "KEY_POWER", ATTR_REPEAT: 2, ATTR_DELAY: 0.01},
    )
    result = await registered_services[f"{DOMAIN}.{SERVICE_SEND_KEY}"](call_send_key)
    assert mock_client.send_command.call_count == 2
    mock_client.send_command.assert_called_with("KEY_POWER")
    assert result == {
        "key": "KEY_POWER",
        "repeat": 2,
        "targets": ["192.168.1.100"],
        "count": 1,
    }


@pytest.mark.anyio
async def test_launch_app_service_matching():
    """Test launch_app service with app dictionary matching."""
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
    mock_client.async_launch_app = AsyncMock(side_effect=mock_client.launch_app)
    mock_client.apps = [
        {"name": "YouTube", "appId": "youtube_app_01", "url": "https://youtube.com/tv"},
        {"appName": "Netflix", "appId": "netflix_app_02", "appUrl": "netflix://"},
    ]
    hass.data[DOMAIN] = {"entry_1": {"client": mock_client}}

    await async_setup(hass, {})

    # Match by name
    call_yt = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={ATTR_APP: "youtube"},
    )
    result_yt = await registered_services[f"{DOMAIN}.{SERVICE_LAUNCH_APP}"](call_yt)
    mock_client.launch_app.assert_called_with("youtube_app_01", "YouTube", "https://youtube.com/tv")
    assert result_yt["count"] == 1
    assert result_yt["targets"][0]["app_id"] == "youtube_app_01"

    # Match by appName
    call_netflix = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={ATTR_APP: "NETFLIX"},
    )
    result_nf = await registered_services[f"{DOMAIN}.{SERVICE_LAUNCH_APP}"](call_netflix)
    mock_client.launch_app.assert_called_with("netflix_app_02", "Netflix", "netflix://")
    assert result_nf["count"] == 1
    assert result_nf["targets"][0]["app_id"] == "netflix_app_02"

    # Fallback when app not in cached app list
    call_unknown = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={ATTR_APP: "CustomApp"},
    )
    result_unk = await registered_services[f"{DOMAIN}.{SERVICE_LAUNCH_APP}"](call_unknown)
    mock_client.launch_app.assert_called_with("", "CustomApp", "CustomApp")
    assert result_unk["count"] == 1
    assert result_unk["targets"][0]["app_name"] == "CustomApp"


@pytest.mark.anyio
async def test_launch_app_service_with_app_id_and_url_overrides():
    """Test launch_app with app_id, app_name, and url parameter overrides."""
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
    mock_client.async_launch_app = AsyncMock(side_effect=mock_client.launch_app)
    mock_client.apps = [
        {"name": "YouTube", "appId": "3", "url": "https://youtube.com"},
    ]
    hass.data[DOMAIN] = {"entry_1": {"client": mock_client}}

    await async_setup(hass, {})

    # Launch with explicit app_id, app_name, and url override (e.g. YouTube video URL)
    call_yt_url = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={
            "app": "YouTube",
            "app_id": "3",
            "app_name": "YouTube",
            "url": "https://www.youtube.com/watch?v=REPPgPcw4hk",
        },
    )
    res = await registered_services[f"{DOMAIN}.{SERVICE_LAUNCH_APP}"](call_yt_url)
    mock_client.launch_app.assert_called_with("3", "YouTube", "https://www.youtube.com/watch?v=REPPgPcw4hk")
    assert res["count"] == 1
    assert res["targets"][0]["app_id"] == "3"
    assert res["targets"][0]["app_url"] == "https://www.youtube.com/watch?v=REPPgPcw4hk"

    # Launch providing ONLY app_id (without app parameter)
    call_id_only = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={
            "app_id": "3",
            "url": "https://www.youtube.com/watch?v=REPPgPcw4hk",
        },
    )
    res_id_only = await registered_services[f"{DOMAIN}.{SERVICE_LAUNCH_APP}"](call_id_only)
    mock_client.launch_app.assert_called_with("3", "YouTube", "https://www.youtube.com/watch?v=REPPgPcw4hk")
    assert res_id_only["app"] == "3"
    assert res_id_only["targets"][0]["app_id"] == "3"
    assert res_id_only["targets"][0]["app_name"] == "YouTube"

    # Schema validation: calling with neither app nor app_id should fail validation
    from custom_components.vidaa.services import _validate_launch_app_data

    with pytest.raises(vol.Invalid):
        _validate_launch_app_data({})
