"""Tests for Hisense VIDAA custom integration services."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.const import (
    ATTR_APP,
    ATTR_CHANNEL,
    ATTR_KEY,
    ATTR_MENU_ID,
    ATTR_MENU_VALUE,
    ATTR_SEQUENCE,
    ATTR_TEXT,
    DOMAIN,
    SERVICE_CHANGE_CHANNEL,
    SERVICE_LAUNCH_APP,
    SERVICE_SEND_KEY,
    SERVICE_SEND_KEY_SEQUENCE,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SET_PICTURE_SETTING,
    SERVICE_SET_SOUND_SETTING,
)
from tests.services.test_services import (
    ALL_SERVICE_NAMES,  # noqa: F401
    _field,  # noqa: F401
    _register_handlers,
    _two_tv_hass,
)


@pytest.mark.anyio
async def test_legacy_service_descriptions_registered_without_integration_not_found(caplog):
    """Test legacy hisense_vidaa service aliases register explicit schemas to prevent IntegrationNotFound (Issue #66)."""
    from custom_components.vidaa.const import LEGACY_DOMAIN
    from custom_components.vidaa.services import async_setup_services

    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    registered_services = {}

    def mock_async_register(domain, service, handler, *args, **kwargs):
        registered_services[f"{domain}.{service}"] = handler

    hass.services = MagicMock()
    hass.services.has_service = MagicMock(return_value=False)
    hass.services.async_register = MagicMock(side_effect=mock_async_register)

    with patch("custom_components.vidaa.services.async_set_service_schema") as mock_set_schema:
        await async_setup_services(hass)

        # Check all 7 services registered under both DOMAIN and LEGACY_DOMAIN
        assert hass.services.async_register.call_count == 14
        legacy_calls = [c for c in hass.services.async_register.call_args_list if c[0][0] == LEGACY_DOMAIN]
        assert len(legacy_calls) == 7

        # Check async_set_service_schema was called for all 7 legacy services
        assert mock_set_schema.call_count == 7
        schema_domains = [c[0][1] for c in mock_set_schema.call_args_list]
        schema_names = [c[0][2] for c in mock_set_schema.call_args_list]
        schema_descs = [c[0][3] for c in mock_set_schema.call_args_list]

        assert all(d == LEGACY_DOMAIN for d in schema_domains)
        assert set(schema_names) == {
            "send_key",
            "send_key_sequence",
            "change_channel",
            "launch_app",
            "set_picture_setting",
            "set_sound_setting",
            "send_text_input",
        }
        for desc in schema_descs:
            assert desc["name"].startswith("[Deprecated]")
            assert f"[Deprecated alias for {DOMAIN}." in desc["description"]
            assert "fields" in desc


@pytest.mark.anyio
async def test_service_action_exceptions_on_command_failure():
    """Verify HA Quality Scale action-exceptions: service handlers raise HomeAssistantError on command delivery failure."""
    hass, client_living, _client_kitchen = _two_tv_hass()
    client_living.ip = "10.0.0.1"
    handlers = await _register_handlers(hass)
    client_living.connected = True

    # 1. send_key fails
    client_living.async_send_command = AsyncMock(return_value=False)
    call_key = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY,
        data={ATTR_KEY: "KEY_POWER", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_KEY](call_key)
    assert exc_info.value.translation_key == "send_key_failed"

    # 2. send_key_sequence fails
    call_seq = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY_SEQUENCE,
        data={ATTR_SEQUENCE: ["home"], "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_KEY_SEQUENCE](call_seq)
    assert exc_info.value.translation_key == "send_key_sequence_failed"

    # 3. change_channel fails
    call_ch = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_CHANGE_CHANNEL,
        data={ATTR_CHANNEL: "1", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_CHANGE_CHANNEL](call_ch)
    assert exc_info.value.translation_key == "change_channel_digit_failed"

    # 4. launch_app fails
    client_living.async_launch_app = AsyncMock(return_value=False)
    call_app = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={ATTR_APP: "YouTube", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_LAUNCH_APP](call_app)
    assert exc_info.value.translation_key == "launch_app_failed"

    # 5. set_picture_setting fails
    client_living.async_set_picture_setting = AsyncMock(return_value=False)
    call_pic = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SET_PICTURE_SETTING,
        data={ATTR_MENU_ID: 91, ATTR_MENU_VALUE: "Standard", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SET_PICTURE_SETTING](call_pic)
    assert exc_info.value.translation_key == "set_picture_setting_failed"

    # 6. set_sound_setting fails
    client_living.async_set_sound_setting = AsyncMock(return_value=False)
    call_snd = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SET_SOUND_SETTING,
        data={ATTR_MENU_ID: 1, ATTR_MENU_VALUE: "Standard", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SET_SOUND_SETTING](call_snd)
    assert exc_info.value.translation_key == "set_sound_setting_failed"

    # 7. send_text_input fails
    client_living.async_send_text_input = AsyncMock(return_value=False)
    call_txt = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_TEXT_INPUT,
        data={ATTR_TEXT: "test", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_TEXT_INPUT](call_txt)
    assert exc_info.value.translation_key == "send_text_input_failed"


@pytest.mark.anyio
async def test_service_action_exceptions_on_disconnected_target():
    """Verify multi-TV calls succeed on connected TVs, report partial failures, and raise if all targets fail."""
    hass, client_living, client_kitchen = _two_tv_hass()
    client_living.connected = True
    client_living.is_on = True
    client_living.auth_failed = False
    client_living.async_send_command = AsyncMock(return_value=True)
    client_kitchen.connected = False  # Kitchen is disconnected
    handlers = await _register_handlers(hass)

    # Calling 'all' targets both clients; living room succeeds while kitchen reports partial failure
    call_key = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY,
        data={ATTR_KEY: "KEY_POWER", "entity_id": "all"},
    )
    res = await handlers[SERVICE_SEND_KEY](call_key)
    assert res["targets"] == ["192.168.1.100"]
    assert res["count"] == 1
    assert len(res["failed"]) == 1
    assert res["failed"][0]["ip"] == "192.168.1.105"
    assert "TV is disconnected" in res["failed"][0]["error"]
    client_living.async_send_command.assert_awaited_once_with("KEY_POWER")

    # If all targeted TVs fail (living room off + kitchen disconnected), raise HomeAssistantError
    client_living.is_on = False
    call_vol = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY,
        data={ATTR_KEY: "KEY_VOLUMEUP", "entity_id": "all"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_KEY](call_vol)
    assert exc_info.value.translation_key in ("device_off", "send_key_failed")
