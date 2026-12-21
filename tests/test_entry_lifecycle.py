"""Tests for Hisense VIDAA config entry setup, unload, reauth callbacks, and options update filtering."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.exceptions import ConfigEntryNotReady

from custom_components.vidaa import (
    DOMAIN,
    async_remove_entry,
    async_setup,
    async_setup_entry,
    async_unload_entry,
)
from custom_components.vidaa.const import (
    CONF_ACCESS_TOKEN,
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    CONF_USE_SSL,
    SERVICE_CHANGE_CHANNEL,
    SERVICE_LAUNCH_APP,
    SERVICE_SEND_KEY,
    SERVICE_SEND_KEY_SEQUENCE,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SET_PICTURE_SETTING,
    SERVICE_SET_SOUND_SETTING,
)

ALL_SERVICES = [
    SERVICE_SEND_KEY,
    SERVICE_LAUNCH_APP,
    SERVICE_SET_PICTURE_SETTING,
    SERVICE_SET_SOUND_SETTING,
    SERVICE_SEND_TEXT_INPUT,
    SERVICE_SEND_KEY_SEQUENCE,
    SERVICE_CHANGE_CHANNEL,
]


class FakeServices:
    """Minimal stand-in for hass.services that records register/unregister calls."""

    def __init__(self):
        self.registered = {}

    def has_service(self, domain, service):
        return (domain, service) in self.registered

    def async_register(self, domain, service, handler, **kwargs):
        self.registered[(domain, service)] = (handler, kwargs)

    def async_remove(self, domain, service):
        self.registered.pop((domain, service), None)


def _setup_hass(mock_entry, mock_client, monkeypatch):
    """Build a hass double that can run a full entry setup/unload cycle."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()

    def _mock_bg_task(coro, *a, **kw):
        if hasattr(coro, "close"):
            coro.close()
        return MagicMock()

    hass.async_create_background_task = MagicMock(side_effect=_mock_bg_task)
    hass.services = FakeServices()
    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        lambda *args, **kwargs: mock_client,
    )
    mock_client.has_notifications = False
    mock_client.check_and_refresh_token = MagicMock(return_value=False)
    mock_client.connect_and_run = MagicMock()
    mock_client.disconnect = MagicMock()

    loaded_entries = set()

    def fake_forward(entry, platforms):
        loaded_entries.add(entry)
        return True

    def fake_unload(entry, platforms):
        loaded_entries.discard(entry)
        return True

    hass.config_entries.async_forward_entry_setups = AsyncMock(side_effect=fake_forward)
    hass.config_entries.async_unload_platforms = AsyncMock(side_effect=fake_unload)
    hass.config_entries.async_loaded_entries = MagicMock(side_effect=lambda domain: list(loaded_entries))
    hass.config_entries.async_entries = MagicMock(side_effect=lambda domain: list(loaded_entries))
    mock_entry.options = {"enable_remote": True}
    return hass


@pytest.mark.anyio
async def test_services_are_registered_again_after_last_entry_is_reloaded(mock_entry, mock_client, monkeypatch):
    """Per HA action-setup, services are registered in async_setup and persist across entry unloads/reloads."""
    hass = _setup_hass(mock_entry, mock_client, monkeypatch)

    await async_setup(hass, {})
    await async_setup_entry(hass, mock_entry)
    assert {service for _, service in hass.services.registered} == set(ALL_SERVICES)

    # Unloading the last entry preserves domain services
    assert await async_unload_entry(hass, mock_entry) is True
    assert {service for _, service in hass.services.registered} == set(ALL_SERVICES)

    # Reloading entry keeps services intact
    await async_setup_entry(hass, mock_entry)
    assert {service for _, service in hass.services.registered} == set(ALL_SERVICES)


@pytest.mark.anyio
async def test_multi_tv_services_persist_until_last_entry_unloaded(mock_entry, mock_client, monkeypatch):
    """When multiple TV entries are configured, domain services persist across entry unloads."""
    hass = _setup_hass(mock_entry, mock_client, monkeypatch)

    # Create second entry double
    entry_2 = MagicMock(spec=ConfigEntry)
    entry_2.entry_id = "test_entry_2"
    entry_2.unique_id = "e4:3b:c9:aa:bb:cc"
    entry_2.data = {
        CONF_IP_ADDRESS: "192.168.1.105",
        CONF_MAC_ADDRESS: "e4:3b:c9:aa:bb:cc",
        CONF_CLIENT_ID: "client_2",
        CONF_ACCESS_TOKEN: "valid_token",
        CONF_BRAND: "his",
        CONF_USE_SSL: True,
    }
    entry_2.options = {"enable_remote": True}
    entry_2.runtime_data = None

    await async_setup(hass, {})
    await async_setup_entry(hass, mock_entry)
    await async_setup_entry(hass, entry_2)
    assert {service for _, service in hass.services.registered} == set(ALL_SERVICES)

    assert await async_unload_entry(hass, mock_entry) is True
    assert {service for _, service in hass.services.registered} == set(ALL_SERVICES)

    assert await async_unload_entry(hass, entry_2) is True
    assert {service for _, service in hass.services.registered} == set(ALL_SERVICES)


@pytest.mark.anyio
async def test_connect_failure_raises_config_entry_not_ready(mock_entry, mock_client, monkeypatch):
    """[F10-leg2] a missing/invalid cert must fail setup cleanly, not leak a FileNotFoundError."""
    mock_entry.runtime_data = None
    hass = _setup_hass(mock_entry, mock_client, monkeypatch)
    mock_client.connect_and_run = MagicMock(side_effect=FileNotFoundError(2, "No such file or directory"))
    mock_client.async_connect_and_run = AsyncMock(side_effect=FileNotFoundError(2, "No such file or directory"))

    with pytest.raises(ConfigEntryNotReady) as exc_info:
        await async_setup_entry(hass, mock_entry)

    assert exc_info.value.translation_domain == DOMAIN
    assert exc_info.value.translation_key == "cannot_connect"
    assert getattr(mock_entry, "runtime_data", None) is None


@pytest.mark.anyio
async def test_entry_setup_legacy_auth_suppresses_certificate_missing_issue(mock_entry, mock_client, monkeypatch):
    """Legacy static auth uses TLS on port 36669 without client certs and must NOT trigger certificate_missing issue (#71)."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.loop = MagicMock()

    mock_entry.data = {
        "ip_address": "192.168.1.100",
        "auth_profile": "legacy",
        "use_ssl": False,
        "access_token": "legacy_token",
        "client_id": "hisenseservice",
        "username": "hisenseservice",
    }
    mock_entry.options = {}
    mock_entry.version = 2
    mock_entry.minor_version = 3

    created_issues = {}
    deleted_issues = []

    monkeypatch.setattr(
        "custom_components.vidaa.ir.async_create_issue",
        lambda hass_arg, domain, issue_id, **kw: created_issues.update({issue_id: kw}),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.ir.async_delete_issue",
        lambda hass_arg, domain, issue_id: deleted_issues.append(issue_id),
    )
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)

    result = await async_setup_entry(hass, mock_entry)
    assert result is True

    # certificate_missing issue must NOT be created
    issue_key = f"certificate_missing_{mock_entry.entry_id}"
    assert issue_key not in created_issues
    # Stale issue is deleted
    assert issue_key in deleted_issues
    # Client initialized with use_ssl=True
    assert mock_entry.runtime_data.client.use_ssl is True


@pytest.mark.anyio
async def test_remove_entry_deletes_persistent_issues(mock_entry, monkeypatch):
    """[F4-leg2/F5-leg6] removing an entry must clear both persistent Repairs issues."""
    hass = MagicMock()
    deleted = []
    monkeypatch.setattr(
        "custom_components.vidaa.ir.async_delete_issue",
        lambda hass_arg, domain, issue_id: deleted.append((domain, issue_id)),
    )

    await async_remove_entry(hass, mock_entry)

    assert deleted == [
        (DOMAIN, f"certificate_missing_{mock_entry.entry_id}"),
        (DOMAIN, f"auth_token_invalidated_{mock_entry.entry_id}"),
    ]


@pytest.mark.anyio
async def test_entry_lifecycle_setup_and_unload(mock_entry, mock_client, monkeypatch):
    """Test that setting up and unloading an entry only unloads enabled platforms."""
    hass = MagicMock()
    hass.data = {}
    hass.services = FakeServices()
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
    mock_client.disconnect = MagicMock()

    loaded_entries = set()

    def fake_forward(entry, platforms):
        loaded_entries.add(entry)
        return True

    def fake_unload(entry, platforms):
        loaded_entries.discard(entry)
        return True

    hass.config_entries.async_forward_entry_setups = AsyncMock(side_effect=fake_forward)
    hass.config_entries.async_unload_platforms = AsyncMock(side_effect=fake_unload)
    hass.config_entries.async_loaded_entries = MagicMock(side_effect=lambda domain: list(loaded_entries))
    hass.config_entries.async_entries = MagicMock(side_effect=lambda domain: list(loaded_entries))

    # 1. Setup entry with remote enabled and picture_controls disabled
    mock_entry.options = {"enable_remote": True}
    result = await async_setup_entry(hass, mock_entry)
    assert result is True

    # Forward entry setups should have received 7 platforms (excluding number)
    expected_platforms = ["media_player", "remote", "sensor", "binary_sensor", "button", "switch", "select"]
    hass.config_entries.async_forward_entry_setups.assert_awaited_once_with(mock_entry, expected_platforms)
    assert mock_entry.runtime_data.platforms == expected_platforms

    # 2. Unload entry
    unload_result = await async_unload_entry(hass, mock_entry)
    assert unload_result is True
    # Unload platforms must ONLY be called with the 7 loaded platforms, never all PLATFORMS
    hass.config_entries.async_unload_platforms.assert_awaited_once_with(mock_entry, expected_platforms)
    assert mock_client.disconnect.called or mock_client.async_disconnect.called
