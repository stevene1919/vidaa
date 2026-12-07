"""Tests for VIDAA Smart TV button platform."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.button import (
    HisenseVidaaForceReconnectButton,
    HisenseVidaaProbeCapabilitiesButton,
    HisenseVidaaSyncClockButton,
    HisenseVidaaTriggerReauthButton,
    VidaaForceReconnectButton,
    VidaaProbeCapabilitiesButton,
    VidaaSyncClockButton,
    VidaaTriggerReauthButton,
    async_setup_entry as async_setup_buttons,
)


def test_button_backwards_compatibility_aliases():
    """Verify legacy HisenseVidaa* button classes are aliases for Vidaa* button classes."""
    assert HisenseVidaaForceReconnectButton is VidaaForceReconnectButton
    assert HisenseVidaaSyncClockButton is VidaaSyncClockButton
    assert HisenseVidaaProbeCapabilitiesButton is VidaaProbeCapabilitiesButton
    assert HisenseVidaaTriggerReauthButton is VidaaTriggerReauthButton


@pytest.mark.anyio
async def test_button_entities(mock_client, mock_entry):
    """Test button entity execution and setup registration."""
    import threading

    hass = MagicMock(spec=HomeAssistant)
    hass.loop_thread_id = threading.get_ident()
    hass.loop = MagicMock()
    hass.data = {}
    hass.states = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    b_reconnect = VidaaForceReconnectButton(mock_client, mock_entry)
    b_reconnect.hass = hass
    await b_reconnect.async_press()
    mock_client.disconnect.assert_called_once()
    mock_client.connect_and_run.assert_called_once()

    b_sync = VidaaSyncClockButton(mock_client, mock_entry)
    b_sync.hass = hass
    await b_sync.async_press()
    mock_client.sync_clock.assert_called_once()

    b_reauth = VidaaTriggerReauthButton(mock_client, mock_entry)
    b_reauth.hass = hass
    assert b_reauth.unique_id == "test_entry_id_trigger_reauth"
    await b_reauth.async_press()
    mock_client._dispatch_auth_failed.assert_called_once()
    mock_entry.async_start_reauth.assert_not_called()
    assert "vidaa_reauth_test_entry_id" in hass.data.get("persistent_notification", {})

    added_buttons = []
    await async_setup_buttons(hass, mock_entry, lambda entities: added_buttons.extend(entities))
    assert len(added_buttons) == 4
    assert any(isinstance(b, VidaaTriggerReauthButton) for b in added_buttons)


def test_button_disabled_by_default(mock_client, mock_entry):
    """Verify specialized probe capabilities button is disabled by default."""
    b_probe = VidaaProbeCapabilitiesButton(mock_client, mock_entry)
    assert b_probe.entity_registry_enabled_default is False


@pytest.mark.anyio
async def test_button_action_exceptions(mock_client, mock_entry):
    """Test button entities raise HomeAssistantError on disconnected or failed actions."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    b_sync = VidaaSyncClockButton(mock_client, mock_entry)
    b_sync.hass = hass

    b_probe = VidaaProbeCapabilitiesButton(mock_client, mock_entry)
    b_probe.hass = hass

    # 1. Clock sync button raises error when UPnP sync fails (returns None)
    mock_client.async_sync_clock = AsyncMock(return_value=None)
    with pytest.raises(HomeAssistantError) as exc_info:
        await b_sync.async_press()
    assert exc_info.value.translation_key == "send_key_failed"

    # 2. Probe capabilities button raises not_connected when TV disconnected
    mock_client.connected = False
    with pytest.raises(HomeAssistantError) as exc_info:
        await b_probe.async_press()
    assert exc_info.value.translation_key == "not_connected"

    # 3. Auth failed raises auth_required
    mock_client.auth_failed = True
    with pytest.raises(HomeAssistantError) as exc_info:
        await b_probe.async_press()
    assert exc_info.value.translation_key == "auth_required"

    # 4. Probe capabilities button raises device_off when TV is off
    mock_client.auth_failed = False
    mock_client.connected = True
    mock_client.is_on = False
    with pytest.raises(HomeAssistantError) as exc_info:
        await b_probe.async_press()
    assert exc_info.value.translation_key == "device_off"


@pytest.mark.anyio
async def test_probe_capabilities_creates_persistent_notification(mock_client, mock_entry):
    """Verify probing capabilities posts a Home Assistant persistent notification."""
    hass = MagicMock(spec=HomeAssistant)
    hass.config_entries = MagicMock()

    b_probe = VidaaProbeCapabilitiesButton(mock_client, mock_entry)
    b_probe.hass = hass

    mock_client.auth_failed = False
    mock_client.connected = True
    mock_client.is_on = True
    mock_client.name = "Living Room TV"
    mock_client.ip = "192.168.1.50"
    mock_client.picture_settings = {}
    mock_client.sound_settings = {}
    mock_client.async_get_picture_settings = AsyncMock()
    mock_client.async_get_sound_settings = AsyncMock()

    with (
        patch("asyncio.sleep", AsyncMock()),
        patch("custom_components.vidaa.button.persistent_notification.async_create") as mock_notify,
    ):
        await b_probe.async_press()

    mock_notify.assert_called_once()
    kwargs = mock_notify.call_args.kwargs
    assert kwargs["title"] == "Living Room TV: Capability Probe Complete"
    assert kwargs["notification_id"] == f"vidaa_probe_{mock_entry.entry_id}"
    assert "Picture Menu:** Unsupported (0 items)" in kwargs["message"]
    assert "Sound Menu:** Unsupported (0 items)" in kwargs["message"]


@pytest.mark.anyio
async def test_trigger_reauth_single_dispatch_and_probe_auth_callback(mock_entry):
    """TriggerReauthButton fires reauth once via client callback, uses entry.title, and says Re-authenticate."""
    from custom_components.vidaa.client import VidaaClient

    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    client = VidaaClient(ip="192.168.1.50", mac="e8:51:77:aa:bb:cc", client_id="cid")
    client.name = "Hisense TV (192.168.1.50)"
    client.register_auth_failed_callback(lambda _c: mock_entry.async_start_reauth(hass))

    mock_entry.title = "Bedroom Hisense TV"
    mock_entry.async_start_reauth.reset_mock()

    b_reauth = VidaaTriggerReauthButton(client, mock_entry)
    b_reauth.hass = hass
    await b_reauth.async_press()

    mock_entry.async_start_reauth.assert_called_once_with(hass)
    notif = hass.data["persistent_notification"][f"vidaa_reauth_{mock_entry.entry_id}"]
    assert notif["title"] == "Bedroom Hisense TV: Re-authentication Requested"
    assert "**Re-authenticate**" in notif["message"]
    assert "**Reconfigure**" not in notif["message"]

    b_probe = VidaaProbeCapabilitiesButton(client, mock_entry)
    await b_probe.async_added_to_hass()
    assert b_probe._handle_connection_change in client._callbacks["auth_failed"]
    await b_probe.async_will_remove_from_hass()
    assert b_probe._handle_connection_change not in client._callbacks["auth_failed"]
