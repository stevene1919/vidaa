"""Tests for Hisense VIDAA config entry setup, unload, reauth callbacks, and options update filtering."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed

from custom_components.vidaa import (
    DOMAIN,
    async_setup_entry,
)
from custom_components.vidaa.const import (
    CONF_ACCESS_TOKEN,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_ENABLE_PICTURE_CONTROLS,
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    CONF_USE_SSL,
)
from tests.test_entry_lifecycle import (
    ALL_SERVICES,  # noqa: F401
    FakeServices,
    _setup_hass,
)


@pytest.mark.anyio
async def test_async_setup_entry_passes_brand_to_client(mock_entry, monkeypatch):
    """Test that async_setup_entry reads CONF_BRAND from entry.data and initializes VidaaClient with it."""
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
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)

    mock_entry.data = {
        "ip_address": "192.168.1.125",
        "mac_address": "00:11:22:33:44:55",
        "brand": "tos",
        "use_ssl": False,
    }
    mock_entry.options = {}

    captured_kwargs = {}

    def mock_client_factory(*args, **kwargs):
        captured_kwargs.update(kwargs)
        client = MagicMock()
        client.has_notifications = False
        client.async_check_and_refresh_token = AsyncMock(return_value=False)
        client.async_connect_and_run = AsyncMock()
        return client

    monkeypatch.setattr(
        "custom_components.vidaa.VidaaClient",
        mock_client_factory,
    )

    result = await async_setup_entry(hass, mock_entry)
    assert result is True
    assert captured_kwargs.get("brand") == "tos"


@pytest.mark.anyio
async def test_setup_entry_cleans_up_disabled_platforms():
    """Test async_setup_entry removes disabled platform entities from Entity Registry."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_update_entry = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    def _mock_bg_task(coro, *a, **kw):
        if hasattr(coro, "close"):
            coro.close()
        return MagicMock()

    hass.async_create_background_task = MagicMock(side_effect=_mock_bg_task)
    hass.services = FakeServices()
    hass.loop = MagicMock()

    entry = MagicMock(spec=ConfigEntry)
    entry.entry_id = "test_cleanup_entry"
    entry.async_on_unload = MagicMock()
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc",
        CONF_CLIENT_ID: "E85177AABBCC$his$123456_vidaacommon_001",
        CONF_ACCESS_TOKEN: "valid_token",
        CONF_BRAND: "his",
    }
    # User disabled picture controls
    entry.options = {
        CONF_ENABLE_PICTURE_CONTROLS: False,
    }

    mock_client = MagicMock()
    mock_client.has_notifications = False
    mock_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    mock_client.async_connect_and_run = AsyncMock()

    mock_reg = MagicMock()
    removed_entities = []
    mock_reg.async_get_entity_id = MagicMock(side_effect=lambda domain, platform, uid: f"{domain}.{uid}")
    mock_reg.async_remove = MagicMock(side_effect=lambda eid: removed_entities.append(eid))

    with (
        patch("custom_components.vidaa.VidaaClient", return_value=mock_client),
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_reg),
        patch("homeassistant.helpers.issue_registry.async_create_issue"),
        patch("homeassistant.helpers.issue_registry.async_delete_issue"),
    ):
        res = await async_setup_entry(hass, entry)
        assert res is True

    # Notify and 3 picture controls must be removed
    assert "notify.test_cleanup_entry_notify" in removed_entities
    assert "number.test_cleanup_entry_backlight" in removed_entities
    assert "number.test_cleanup_entry_brightness" in removed_entities
    assert "number.test_cleanup_entry_contrast" in removed_entities


@pytest.mark.anyio
async def test_async_setup_entry_resolves_certs_in_executor():
    """Test that async_setup_entry offloads certificate resolution to executor job (Issue #49)."""
    hass = MagicMock()
    hass.data = {}
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.config_entries.async_update_entry = MagicMock()
    executor_calls = []

    def fake_executor_job(func, *args):
        executor_calls.append(func)
        return func(*args)

    hass.async_add_executor_job = AsyncMock(side_effect=fake_executor_job)
    hass.loop = MagicMock()
    hass.async_create_background_task = MagicMock(
        side_effect=lambda coro, *a, **kw: coro.close() if hasattr(coro, "close") else MagicMock()
    )
    hass.services = FakeServices()

    entry = MagicMock()
    entry.entry_id = "test_executor_certs"
    entry.unique_id = "e8:51:77:aa:bb:cc"
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc",
        CONF_CLIENT_ID: "E85177AABBCC$his$123456_vidaacommon_001",
        CONF_ACCESS_TOKEN: "valid_token",
        CONF_BRAND: "his",
        CONF_USE_SSL: True,
    }
    entry.options = {
        CONF_USE_SSL: True,
        CONF_AUTH_PROFILE: "auto",
    }

    mock_client = MagicMock()
    mock_client.has_notifications = False
    mock_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    mock_client.async_connect_and_run = AsyncMock()
    mock_client.certfile = "/ssl/hisense.crt"
    mock_client.keyfile = "/ssl/hisense.key"

    with (
        patch("custom_components.vidaa.VidaaClient", return_value=mock_client),
        patch(
            "custom_components.vidaa.resolve_certificates", return_value=("/ssl/hisense.crt", "/ssl/hisense.key")
        ) as mock_resolve,
        patch("custom_components.vidaa.resolve_ca_certificate", return_value=None),
        patch("homeassistant.helpers.issue_registry.async_create_issue"),
        patch("homeassistant.helpers.issue_registry.async_delete_issue"),
    ):
        res = await async_setup_entry(hass, entry)
        assert res is True
        # Verify resolve_certificates was passed to executor
        assert any(
            call is mock_resolve or getattr(call, "__name__", "") == "resolve_certificates" for call in executor_calls
        )


@pytest.mark.anyio
async def test_setup_entry_prunes_retired_diagnostic_sensors():
    """Verify setup entry automatically removes orphaned brand_profile and auth_profile entities."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    hass.loop = MagicMock()
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.async_create_background_task = MagicMock(
        side_effect=lambda coro, *a, **kw: coro.close() if hasattr(coro, "close") else MagicMock()
    )
    hass.services = FakeServices()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    entry = MagicMock()
    entry.entry_id = "test_prune_entry"
    entry.unique_id = "e8:51:77:aa:bb:cc"
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc",
        CONF_CLIENT_ID: "client_1",
        CONF_ACCESS_TOKEN: "token_1",
        CONF_BRAND: "his",
        CONF_USE_SSL: False,
    }
    entry.options = {}

    mock_ent_reg = MagicMock()

    def _mock_get_entity_id(domain, platform, unique_id):
        if unique_id in ("test_prune_entry_brand_profile", "test_prune_entry_auth_profile"):
            return f"sensor.{unique_id}"
        return None

    mock_ent_reg.async_get_entity_id.side_effect = _mock_get_entity_id

    mock_client = MagicMock()
    mock_client.has_notifications = False
    mock_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    mock_client.async_connect_and_run = AsyncMock()

    with (
        patch("custom_components.vidaa.VidaaClient", return_value=mock_client),
        patch("homeassistant.helpers.entity_registry.async_get", return_value=mock_ent_reg),
        patch("homeassistant.helpers.issue_registry.async_delete_issue"),
    ):
        res = await async_setup_entry(hass, entry)
        assert res is True
        mock_ent_reg.async_remove.assert_any_call("sensor.test_prune_entry_brand_profile")
        mock_ent_reg.async_remove.assert_any_call("sensor.test_prune_entry_auth_profile")


@pytest.mark.anyio
async def test_setup_entry_missing_credentials_sets_auth_failed(mock_entry, mock_client, monkeypatch):
    """Test that missing credentials during setup marks client.auth_failed = True and raises ConfigEntryAuthFailed."""
    mock_entry.data = {**mock_entry.data, "access_token": "", "client_id": ""}
    hass = _setup_hass(mock_entry, mock_client, monkeypatch)
    mock_client.access_token = ""
    mock_client.client_id = ""
    mock_client.auth_failed = False

    with pytest.raises(ConfigEntryAuthFailed) as exc_info:
        await async_setup_entry(hass, mock_entry)
    assert exc_info.value.translation_domain == DOMAIN
    assert exc_info.value.translation_key == "missing_credentials"
    assert mock_client.auth_failed is True
