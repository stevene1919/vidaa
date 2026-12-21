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
async def test_service_action_exceptions_when_tv_off():
    """Verify services raise device_off when targeted TV is off, allow power key, and launch_app auto-wakes."""
    hass, client_living, _client_kitchen = _two_tv_hass()
    client_living.ip = "10.0.0.1"
    client_living.connected = True
    client_living.is_on = False
    client_living.async_send_command = AsyncMock(return_value=True)
    client_living.async_turn_on = AsyncMock(return_value=True)
    client_living.async_launch_app = AsyncMock(return_value=True)
    handlers = await _register_handlers(hass)

    # 1. Non-power key raises device_off
    call_key = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY,
        data={ATTR_KEY: "KEY_VOLUMEUP", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_KEY](call_key)
    assert exc_info.value.translation_key == "device_off"

    # 2. Power key is permitted when off
    call_power = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY,
        data={ATTR_KEY: "KEY_POWER", "ip_address": "10.0.0.1"},
    )
    res_power = await handlers[SERVICE_SEND_KEY](call_power)
    assert res_power["key"] == "KEY_POWER"

    # 3. Key sequence raises device_off
    call_seq = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_KEY_SEQUENCE,
        data={ATTR_SEQUENCE: ["up", "ok"], "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_KEY_SEQUENCE](call_seq)
    assert exc_info.value.translation_key == "device_off"

    # 4. Change channel raises device_off
    call_ch = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_CHANGE_CHANNEL,
        data={ATTR_CHANNEL: "123", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_CHANGE_CHANNEL](call_ch)
    assert exc_info.value.translation_key == "device_off"

    # 5. Picture setting raises device_off
    call_pic = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SET_PICTURE_SETTING,
        data={ATTR_MENU_ID: 1, ATTR_MENU_VALUE: "Standard", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SET_PICTURE_SETTING](call_pic)
    assert exc_info.value.translation_key == "device_off"

    # 6. Sound setting raises device_off
    call_snd = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SET_SOUND_SETTING,
        data={ATTR_MENU_ID: 1, ATTR_MENU_VALUE: "Standard", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SET_SOUND_SETTING](call_snd)
    assert exc_info.value.translation_key == "device_off"

    # 7. Text input raises device_off
    call_txt = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_SEND_TEXT_INPUT,
        data={ATTR_TEXT: "hello", "ip_address": "10.0.0.1"},
    )
    with pytest.raises(HomeAssistantError) as exc_info:
        await handlers[SERVICE_SEND_TEXT_INPUT](call_txt)
    assert exc_info.value.translation_key == "device_off"

    # 8. Launch app wakes TV first
    async def _wake_tv(*args, **kwargs):
        client_living.is_on = True
        return True

    client_living.async_turn_on = AsyncMock(side_effect=_wake_tv)
    call_app = ServiceCall(
        domain=DOMAIN,
        service=SERVICE_LAUNCH_APP,
        data={ATTR_APP: "YouTube", "ip_address": "10.0.0.1"},
    )
    client_living.is_on = False
    res_app = await handlers[SERVICE_LAUNCH_APP](call_app)
    assert res_app["app"] == "YouTube"
    client_living.async_turn_on.assert_called_once()
    client_living.async_launch_app.assert_called_once()


@pytest.mark.anyio
async def test_launch_app_wakes_with_wol_option_and_pluggable_action():
    """Verify launch_app respects enable_wol=False and attached Turn On PluggableAction triggers."""
    from types import SimpleNamespace

    from homeassistant.helpers.trigger import PluggableAction

    from custom_components.vidaa import VidaaData
    from custom_components.vidaa.const import CONF_ENABLE_WOL
    from custom_components.vidaa.triggers.turn_on import async_get_turn_on_trigger

    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    client = MagicMock()
    client.ip = "192.168.1.200"
    client.mac = "e8:51:77:aa:bb:cc"
    client.connected = True
    client.auth_failed = False
    client.is_on = False
    client.apps = [{"name": "YouTube", "appId": "3", "url": "https://youtube.com"}]
    client.async_launch_app = AsyncMock(return_value=True)

    async def _wake_client(*args, **kwargs):
        client.is_on = True
        return True

    client.async_turn_on = AsyncMock(side_effect=_wake_client)

    pluggable = PluggableAction()
    entry = SimpleNamespace(
        entry_id="entry_1",
        data={"mac_address": "e8:51:77:aa:bb:cc"},
        options={CONF_ENABLE_WOL: False},
        runtime_data=VidaaData(
            client=client,
            platforms=["media_player"],
            options={CONF_ENABLE_WOL: False},
            turn_on=pluggable,
        ),
    )
    hass.config_entries = MagicMock()
    hass.config_entries.async_loaded_entries = MagicMock(return_value=[entry])
    handlers = await _register_handlers(hass)

    # 1. No custom trigger + enable_wol=False -> async_turn_on receives []
    with patch("custom_components.vidaa.helpers.asyncio.sleep", AsyncMock()):
        await handlers[SERVICE_LAUNCH_APP](
            ServiceCall(domain=DOMAIN, service=SERVICE_LAUNCH_APP, data={ATTR_APP: "YouTube"})
        )
    client.async_turn_on.assert_awaited_once_with([])

    # 2. Attached PluggableAction intercepts client.async_turn_on
    client.async_turn_on.reset_mock()
    client.is_on = False
    client.async_wait_until_awake = AsyncMock(side_effect=_wake_client)
    action_ran: list[bool] = []

    def _custom_action(variables, description, context=None):
        action_ran.append(True)

    PluggableAction.async_attach_trigger(hass, async_get_turn_on_trigger("dev_1"), _custom_action, {})
    pluggable.async_register(hass, async_get_turn_on_trigger("dev_1"))

    with patch("custom_components.vidaa.helpers.asyncio.sleep", AsyncMock()):
        await handlers[SERVICE_LAUNCH_APP](
            ServiceCall(domain=DOMAIN, service=SERVICE_LAUNCH_APP, data={ATTR_APP: "YouTube"})
        )

    assert action_ran == [True]
    client.async_turn_on.assert_not_awaited()
    client.async_wait_until_awake.assert_awaited_once()
