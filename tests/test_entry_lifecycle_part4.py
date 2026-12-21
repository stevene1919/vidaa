"""Tests for Hisense VIDAA config entry setup, unload, reauth callbacks, and options update filtering."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa import (
    DOMAIN,
    async_setup_entry,
)
from custom_components.vidaa.const import (
    CONF_ACCESS_TOKEN,
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CLIENT_ID,
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    CONF_USE_SSL,
    CONF_USERNAME,
)
from tests.test_entry_lifecycle import (
    ALL_SERVICES,  # noqa: F401
    FakeServices,
)


@pytest.mark.anyio
async def test_setup_entry_resolves_certs_and_ca_from_config_dir(tmp_path):
    """Verify async_setup_entry resolves certs and CA from hass.config.config_dir without mocks."""
    certs_dir = tmp_path / ".storage" / "vidaa" / "certs"
    certs_dir.mkdir(parents=True)
    cert_file = certs_dir / "hisense.crt"
    key_file = certs_dir / "hisense.key"
    cert_file.write_text("CERT")
    key_file.write_text("KEY")

    ssl_dir = tmp_path / "ssl"
    ssl_dir.mkdir()
    ca_file = ssl_dir / "remote_ca.pem"
    ca_file.write_text("CA")

    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    hass.loop = MagicMock()
    hass.config = MagicMock()
    hass.config.config_dir = str(tmp_path)
    hass.config.path = MagicMock(side_effect=lambda *parts: str(tmp_path.joinpath(*parts)))
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.async_create_background_task = MagicMock(
        side_effect=lambda coro, *a, **kw: coro.close() if hasattr(coro, "close") else MagicMock()
    )
    hass.services = FakeServices()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    entry = MagicMock()
    entry.entry_id = "test_real_cert_resolve"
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
    captured = {}

    def _capture_client(*args, **kwargs):
        captured.update(kwargs)
        mock_client.certfile = kwargs.get("certfile")
        mock_client.keyfile = kwargs.get("keyfile")
        mock_client.ca_cert = kwargs.get("ca_cert")
        mock_client.brand = kwargs.get("brand", "his")
        mock_client.client_id = kwargs.get("client_id")
        return mock_client

    with (
        patch("custom_components.vidaa.VidaaClient", side_effect=_capture_client),
        patch("homeassistant.helpers.issue_registry.async_create_issue") as mock_create_issue,
        patch("homeassistant.helpers.issue_registry.async_delete_issue") as mock_delete_issue,
    ):
        res = await async_setup_entry(hass, entry)

    assert res is True
    assert captured["certfile"] == str(cert_file)
    assert captured["keyfile"] == str(key_file)
    assert captured["ca_cert"] == str(ca_file)
    mock_create_issue.assert_not_called()
    mock_delete_issue.assert_any_call(hass, DOMAIN, "certificate_missing_test_real_cert_resolve")


def _make_setup_hass() -> MagicMock:
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    hass.loop = MagicMock()
    hass.config = MagicMock()
    hass.config.config_dir = "/tmp"
    hass.config.path = MagicMock(side_effect=lambda *parts: "/tmp/" + "/".join(parts))
    hass.config_entries = MagicMock()
    hass.config_entries.async_forward_entry_setups = AsyncMock(return_value=True)
    hass.async_create_background_task = MagicMock(
        side_effect=lambda coro, *a, **kw: coro.close() if hasattr(coro, "close") else MagicMock()
    )
    hass.services = FakeServices()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    return hass


@pytest.mark.anyio
async def test_setup_entry_disconnects_client_when_platform_setup_fails() -> None:
    """If async_forward_entry_setups fails after connecting, async_setup_entry disconnects client."""
    hass = _make_setup_hass()
    hass.config_entries.async_forward_entry_setups = AsyncMock(side_effect=RuntimeError("platform boom"))
    entry = MagicMock()
    entry.entry_id = "entry_platform_fail"
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc",
        CONF_CLIENT_ID: "cid",
        CONF_USERNAME: "user",
        CONF_ACCESS_TOKEN: "tok",
    }
    entry.options = {}

    mock_client = MagicMock()
    mock_client.ip = "192.168.1.100"
    mock_client.access_token = "tok"
    mock_client.client_id = "cid"
    mock_client.username = "user"
    mock_client.brand = "his"
    mock_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    mock_client.async_connect_and_run = AsyncMock()
    mock_client.async_disconnect = AsyncMock()

    with (
        patch("custom_components.vidaa.VidaaClient", return_value=mock_client),
        patch("homeassistant.helpers.issue_registry.async_delete_issue"),
        pytest.raises(RuntimeError, match="platform boom"),
    ):
        await async_setup_entry(hass, entry)

    mock_client.async_disconnect.assert_awaited_once()


@pytest.mark.anyio
async def test_setup_entry_stops_bridge_and_disconnects_client_when_mqtt_bridge_start_fails() -> None:
    """If mqtt_bridge.async_start fails, async_setup_entry stops the bridge and disconnects client."""
    hass = _make_setup_hass()
    entry = MagicMock()
    entry.entry_id = "entry_bridge_fail"
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc",
        CONF_CLIENT_ID: "cid",
        CONF_USERNAME: "user",
        CONF_ACCESS_TOKEN: "tok",
    }
    entry.options = {"enable_mqtt": True}

    mock_client = MagicMock()
    mock_client.ip = "192.168.1.100"
    mock_client.access_token = "tok"
    mock_client.client_id = "cid"
    mock_client.username = "user"
    mock_client.brand = "his"
    mock_client.is_on = False
    mock_client.async_check_and_refresh_token = AsyncMock(return_value=False)
    mock_client.async_connect_and_run = AsyncMock()
    mock_client.async_disconnect = AsyncMock()

    mock_bridge = MagicMock()
    mock_bridge.async_start = AsyncMock(side_effect=RuntimeError("bridge boom"))
    mock_bridge.async_stop = AsyncMock()

    with (
        patch("custom_components.vidaa.VidaaClient", return_value=mock_client),
        patch("custom_components.vidaa.mqtt.VidaaMqttBridge", return_value=mock_bridge),
        patch("homeassistant.helpers.issue_registry.async_delete_issue"),
        pytest.raises(RuntimeError, match="bridge boom"),
    ):
        await async_setup_entry(hass, entry)

    mock_bridge.async_stop.assert_awaited_once()
    mock_client.async_disconnect.assert_awaited_once()
