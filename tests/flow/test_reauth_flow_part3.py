"""Unit tests for the reauthentication and reconfiguration flow handlers."""

from __future__ import annotations

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.const import (
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
)
from tests.flow.test_reauth_flow import (
    _reauth_flow,
)


@pytest.mark.anyio
async def test_reauth_wake_tv_no_mac_returns_tv_not_awake(monkeypatch: pytest.MonkeyPatch) -> None:
    """Test reauth flow surfaces tv_not_awake immediately when no MAC address is configured and port is closed."""
    hass = MagicMock(spec=HomeAssistant)
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_entry_no_mac"
    mock_entry.data = {CONF_IP_ADDRESS: "192.168.1.100"}
    mock_entry.options = {}
    flow = _reauth_flow(hass, mock_entry, "test_entry_no_mac")

    await flow.async_step_reauth(mock_entry.data)

    mock_wol = MagicMock(return_value=True)
    monkeypatch.setattr("custom_components.vidaa.protocol.wol.send_wake_on_lan", mock_wol)
    monkeypatch.setattr(
        "custom_components.vidaa.flow.reauth.ReauthFlowMixin._async_port_open",
        AsyncMock(return_value=False),
    )

    result_confirm = await flow.async_step_reauth_confirm(user_input={})
    assert result_confirm["type"] == "form"
    assert result_confirm["step_id"] == "reauth_confirm"
    assert result_confirm["errors"] == {"base": "tv_not_awake"}
    mock_wol.assert_not_called()


@pytest.mark.parametrize("bad_ip", ["bedroom-tv.local", "http://192.168.1.100", "999.1.1.1", ""])
@pytest.mark.anyio
async def test_reconfigure_rejects_hostname_and_invalid_ip(bad_ip: str) -> None:
    """Reconfigure step rejects DNS hostnames and malformed IP addresses with invalid_ip."""
    hass = MagicMock(spec=HomeAssistant)
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_reconf_invalid_ip"
    mock_entry.data = {CONF_IP_ADDRESS: "192.168.1.100"}
    mock_entry.options = {}
    flow = _reauth_flow(hass, mock_entry, "test_reconf_invalid_ip")
    flow._get_reconfigure_entry = MagicMock(return_value=mock_entry)  # type: ignore[method-assign]

    with patch("custom_components.vidaa.flow.reauth.async_resolve_mac", AsyncMock()) as mock_resolve_mac:
        result = await flow.async_step_reconfigure(user_input={CONF_IP_ADDRESS: bad_ip})

    assert result["type"] == "form"
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {CONF_IP_ADDRESS: "invalid_ip"}
    mock_resolve_mac.assert_not_awaited()


@pytest.mark.anyio
async def test_reauth_preserves_resolved_brand_when_auto_and_cleans_client_on_error(monkeypatch) -> None:
    """Reauth resolves 'resolved_brand' when brand='auto' and disconnects/clears client if start_auth fails."""
    hass = MagicMock(spec=HomeAssistant)
    mock_entry = MagicMock()
    mock_entry.entry_id = "test_reauth_resolved_brand"
    mock_entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "e8:51:77:aa:bb:cc",
        "brand": "auto",
        "resolved_brand": "tos",
        "use_ssl": False,
    }
    mock_entry.options = {}
    flow = _reauth_flow(hass, mock_entry, "test_reauth_resolved_brand")

    await flow.async_step_reauth(mock_entry.data)
    assert flow.brand == "tos"

    monkeypatch.setattr(
        "custom_components.vidaa.flow.reauth.ReauthFlowMixin._async_port_open",
        AsyncMock(return_value=True),
    )
    fake_client = MagicMock()
    fake_client.async_start_auth = AsyncMock(side_effect=RuntimeError("boom"))
    fake_client.async_disconnect = AsyncMock()

    with patch("custom_components.vidaa.flow.reauth.VidaaClient", return_value=fake_client):
        res = await flow.async_step_reauth_confirm(user_input={})

    assert res["type"] == "form"
    assert res["errors"] == {"base": "cannot_connect"}
    fake_client.async_disconnect.assert_awaited_once()
    assert flow.client is None
