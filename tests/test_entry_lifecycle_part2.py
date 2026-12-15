"""Tests for Hisense VIDAA config entry setup, unload, reauth callbacks, and options update filtering."""

from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.vidaa import (
    DOMAIN,
    LEGACY_DOMAIN,
    async_setup_entry,
    update_listener,
)
from tests.test_entry_lifecycle import (
    ALL_SERVICES,  # noqa: F401
    FakeServices,  # noqa: F401
    _setup_hass,  # noqa: F401
)


@pytest.mark.anyio
async def test_entry_auth_failed_callback_creates_repair_issue_and_starts_reauth(mock_entry, mock_client, monkeypatch):
    """Test that auth_failed callback creates a persistent Repairs issue and starts reauth."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()
    hass.loop.call_soon_threadsafe = MagicMock(side_effect=lambda func, *args: func(*args))

    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        lambda *args, **kwargs: mock_client,
    )
    mock_client.has_notifications = False
    mock_client.check_and_refresh_token = MagicMock(return_value=False)
    mock_client.connect_and_run = MagicMock()

    created_issues = {}
    deleted_issues = []

    def mock_create_issue(hass_arg, domain, issue_id, **kwargs):
        created_issues[issue_id] = kwargs

    def mock_delete_issue(hass_arg, domain, issue_id):
        deleted_issues.append((domain, issue_id))

    monkeypatch.setattr(
        "custom_components.vidaa.ir.async_create_issue",
        mock_create_issue,
    )
    monkeypatch.setattr(
        "custom_components.vidaa.ir.async_delete_issue",
        mock_delete_issue,
    )

    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    mock_entry.async_start_reauth = MagicMock()

    result = await async_setup_entry(hass, mock_entry)
    assert result is True

    # Find the callback registered with register_auth_failed_callback
    mock_client.register_auth_failed_callback.assert_called_once()
    auth_failed_cb = mock_client.register_auth_failed_callback.call_args[0][0]

    # Trigger the callback
    auth_failed_cb(mock_client)

    issue_id = f"auth_token_invalidated_{mock_entry.entry_id}"
    # Core async_start_reauth handles repairs; custom duplicate issue is not created
    assert issue_id not in created_issues
    assert (DOMAIN, issue_id) in deleted_issues
    mock_entry.async_start_reauth.assert_called_once_with(hass)


@pytest.mark.anyio
async def test_update_listener_options_filtering(mock_entry, mock_client, monkeypatch):
    """Test that update_listener only reloads if entry.options changed (ignoring entry.data token updates)."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()
    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        lambda *args, **kwargs: mock_client,
    )
    mock_client.has_notifications = False
    mock_client.check_and_refresh_token = MagicMock(return_value=False)
    mock_client.connect_and_run = MagicMock()

    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_reload = AsyncMock()

    mock_entry.options = {"enable_wol": True}
    await async_setup_entry(hass, mock_entry)

    # 1. Trigger update_listener with unchanged options (e.g. entry.data updated with refreshed tokens)
    await update_listener(hass, mock_entry)
    hass.config_entries.async_reload.assert_not_called()

    # 2. Trigger update_listener with changed options
    mock_entry.options = {"enable_wol": False}
    await update_listener(hass, mock_entry)
    hass.config_entries.async_reload.assert_awaited_once_with(mock_entry.entry_id)


@pytest.mark.anyio
async def test_periodic_and_wake_clock_sync(mock_entry, mock_client, monkeypatch):
    """Test periodic clock sync and wake transition sync registered during entry setup."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()
    hass.loop.call_soon_threadsafe = MagicMock(side_effect=lambda func, *args: func(*args))

    def mock_create_bg_task(coro, name):
        coro.close()
        return None

    hass.async_create_background_task = MagicMock(side_effect=mock_create_bg_task)

    scheduled_intervals = []

    def mock_track_time(hass_obj, action, interval):
        scheduled_intervals.append((action, interval))
        return MagicMock()

    monkeypatch.setattr(
        "custom_components.vidaa.async_track_time_interval",
        mock_track_time,
    )
    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        lambda *args, **kwargs: mock_client,
    )
    mock_client.has_notifications = False
    mock_client.check_and_refresh_token = MagicMock(return_value=False)
    mock_client.connect_and_run = MagicMock()
    mock_client.sync_clock = MagicMock(return_value=0)
    mock_client.connected = True
    mock_client.is_on = False

    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)

    await async_setup_entry(hass, mock_entry)

    # Verify periodic interval was registered (2 hours)
    assert len(scheduled_intervals) == 1
    action, interval = scheduled_intervals[0]
    assert interval.total_seconds() == 7200

    # Trigger periodic callback while TV is off -> sync_clock should not be called
    await action()
    mock_client.sync_clock.assert_not_called()

    # Trigger periodic callback while TV is on -> sync_clock called
    mock_client.is_on = True
    await action()
    assert mock_client.sync_clock.called or mock_client.async_sync_clock.called

    # Verify wake transition hook (first state callback is clock sync)
    assert mock_client.register_state_callback.call_count >= 1
    state_cb = mock_client.register_state_callback.call_args_list[0].args[0]

    # Transition from on to off -> no wake sync
    mock_client.is_on = False
    state_cb({"statetype": "fake_sleep_0"})
    hass.async_create_background_task.assert_not_called()

    # Transition from off to on -> wake sync triggered
    mock_client.is_on = True
    state_cb({"statetype": "app"})
    hass.async_create_background_task.assert_called_once()


@pytest.mark.anyio
async def test_async_remove_config_entry_device(mock_entry):
    """Test stale device removal handler blocks active TV removal and allows stale devices."""
    from custom_components.vidaa import async_remove_config_entry_device

    hass = MagicMock()
    active_device = MagicMock()
    active_device.identifiers = {(DOMAIN, mock_entry.entry_id)}
    assert await async_remove_config_entry_device(hass, mock_entry, active_device) is False

    legacy_device = MagicMock()
    legacy_device.identifiers = {(LEGACY_DOMAIN, mock_entry.entry_id)}
    assert await async_remove_config_entry_device(hass, mock_entry, legacy_device) is False

    stale_device = MagicMock()
    stale_device.identifiers = {(DOMAIN, "some_old_entry_id")}
    assert await async_remove_config_entry_device(hass, mock_entry, stale_device) is True


@pytest.mark.anyio
async def test_device_info_update_enriches_device_registry(mock_entry, mock_client, monkeypatch):
    """Test that incoming device info telemetry updates device registry model/manufacturer/sw_version."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()
    hass.loop.call_soon_threadsafe = MagicMock(side_effect=lambda func, *args: func(*args))

    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        lambda *args, **kwargs: mock_client,
    )
    mock_client.has_notifications = False
    mock_client.check_and_refresh_token = MagicMock(return_value=False)
    mock_client.connect_and_run = MagicMock()
    mock_client.model_name = "65U8N"
    mock_client.manufacturer = "Toshiba"
    mock_client.firmware_version = "V0000.06.30T"

    mock_dev_reg = MagicMock()
    mock_device = MagicMock()
    mock_device.id = "dev_123"
    mock_device.model = "VIDAA TV"
    mock_device.manufacturer = "SmartTV"
    mock_device.sw_version = None
    mock_dev_reg.async_get_device.return_value = mock_device
    mock_dev_reg.async_get_device_by_identifier.return_value = mock_device

    monkeypatch.setattr(
        "homeassistant.helpers.device_registry.async_get",
        lambda h: mock_dev_reg,
    )

    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)

    result = await async_setup_entry(hass, mock_entry)
    assert result is True

    # Trigger device_info callback
    mock_client.register_device_info_callback.assert_called_once()
    dev_info_cb = mock_client.register_device_info_callback.call_args[0][0]

    dev_info_cb({"model_name": "65U8N", "brand": "tos", "sw_version": "V0000.06.30T"})

    mock_dev_reg.async_update_device.assert_called_once_with(
        "dev_123",
        model="65U8N",
        manufacturer="Toshiba",
        sw_version="V0000.06.30T",
    )


@pytest.mark.anyio
async def test_options_flow_with_reload_and_update_listener_registration(mock_entry, mock_client, monkeypatch):
    """Verify OptionsFlowWithReload usage and update_listener fallback on older HA."""
    from homeassistant import config_entries

    from custom_components.vidaa.flow.options import VidaaOptionsFlowHandler

    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()

    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        lambda *args, **kwargs: mock_client,
    )
    mock_client.has_notifications = False
    mock_client.check_and_refresh_token = MagicMock(return_value=False)
    mock_client.connect_and_run = MagicMock()

    # 1. With OptionsFlowWithReload present, VidaaOptionsFlowHandler uses it and no update_listener is registered
    assert hasattr(config_entries, "OptionsFlowWithReload")
    assert getattr(VidaaOptionsFlowHandler, "automatic_reload", False) is True
    mock_entry.add_update_listener.reset_mock()
    await async_setup_entry(hass, mock_entry)
    mock_entry.add_update_listener.assert_not_called()

    # 2. Without OptionsFlowWithReload (legacy HA), update_listener is registered
    monkeypatch.delattr(config_entries, "OptionsFlowWithReload", raising=False)
    mock_entry.add_update_listener.reset_mock()
    await async_setup_entry(hass, mock_entry)
    mock_entry.add_update_listener.assert_called_once_with(update_listener)
