"""Tests for Hisense VIDAA config flow and auto-discovery."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import (
    CONF_IP_ADDRESS,
)


@pytest.mark.anyio
async def test_manual_setup_explicit_brand_preserved_across_discovery():
    """Explicitly chosen brand in manual setup sets brand_profile and is not overwritten by UPnP."""
    import asyncio
    from unittest.mock import patch

    hass = MagicMock(spec=HomeAssistant)
    hass.loop = asyncio.get_running_loop()

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:dd:ee:ff")),
        patch.object(flow, "async_set_unique_id", AsyncMock()),
        patch.object(flow, "_abort_if_unique_id_configured"),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=True)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(return_value={"type": "form", "step_id": "auth"})),
    ):
        await flow.async_step_user(
            user_input={
                "ip_address": "192.168.1.100",
                "advanced_options": {"brand": "loe", "auth_profile": "modern"},
            }
        )

    assert flow.brand == "loe"
    assert flow.brand_profile == "loe"

    with patch(
        "custom_components.vidaa.flow.user.async_discover_device_details",
        AsyncMock(
            return_value={
                "title": "Loewe TV",
                "model": "bild i",
                "manufacturer": "Loewe",
                "brand": "tos",
                "sw_version": None,
                "mac_address": None,
                "secondary_mac_address": None,
            }
        ),
    ):
        await flow._async_discover_device_name()

    assert flow.brand == "loe"
    auth_data = flow._get_client_auth_data()
    assert auth_data["brand"] == "loe"
    assert auth_data["brand_profile"] == "loe"


@pytest.mark.parametrize(
    "bad_ip", ["hisense-tv.lan", "http://192.168.1.100", "192.168.1.999", "192.168.1.100:36669", " "]
)
@pytest.mark.anyio
async def test_user_step_rejects_hostname_and_invalid_ip(bad_ip: str) -> None:
    """User step rejects DNS hostnames and malformed IP addresses with invalid_ip."""
    flow = VidaaConfigFlow()
    flow.hass = MagicMock(spec=HomeAssistant)
    flow.context = {}

    with patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock()) as mock_resolve_mac:
        result = await flow.async_step_user(user_input={CONF_IP_ADDRESS: bad_ip})

    assert result["type"] == "form"
    assert result["step_id"] == "user"
    assert result["errors"] == {CONF_IP_ADDRESS: "invalid_ip"}
    mock_resolve_mac.assert_not_awaited()


@pytest.mark.anyio
async def test_user_step_strips_whitespace_around_valid_ip() -> None:
    """User step normalizes whitespace around a valid literal IP address."""
    flow = VidaaConfigFlow()
    flow.hass = MagicMock(spec=HomeAssistant)
    flow.context = {}

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:dd:ee:ff")),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=True)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(return_value={"type": "form", "step_id": "auth"})),
    ):
        result = await flow.async_step_user(user_input={CONF_IP_ADDRESS: "  192.168.1.100  "})

    assert result["type"] == "form"
    assert result["step_id"] == "auth"
    assert flow.ip_address == "192.168.1.100"
