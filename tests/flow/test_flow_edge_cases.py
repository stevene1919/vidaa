"""Targeted unit tests closing config-flow, options-flow, and isolation branch coverage."""

from __future__ import annotations

import asyncio
import ssl
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import (
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_CERTFILE,
    CONF_IP_ADDRESS,
    CONF_KEYFILE,
    CONF_MAC_ADDRESS,
    CONF_USE_SSL,
)
from custom_components.vidaa.flow.options import VidaaOptionsFlowHandler


def _make_hass() -> MagicMock:
    hass = MagicMock(spec=HomeAssistant)
    hass.loop = asyncio.get_running_loop()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.async_create_background_task = MagicMock(side_effect=lambda coro, *a, **kw: hass.loop.create_task(coro))
    hass.config = MagicMock()
    hass.config.config_dir = "/config"
    hass.config.path = MagicMock(side_effect=lambda *parts: "/config/" + "/".join(parts))
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[])
    hass.config_entries.async_update_entry = MagicMock()
    hass.config_entries.async_reload = AsyncMock()
    return hass


@pytest.mark.anyio
async def test_config_flow_options_factory_and_auth_rehydrate(mock_entry) -> None:
    """Test async_get_options_flow and async_step_auth lazy client hydration & error branches."""
    opt_flow = VidaaConfigFlow.async_get_options_flow(mock_entry)
    assert isinstance(opt_flow, VidaaOptionsFlowHandler)

    hass = _make_hass()
    mock_entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_MAC_ADDRESS: "aa:bb:cc:11:22:33",
        CONF_AUTH_PROFILE: "modern",
        CONF_BRAND: "his",
        CONF_USE_SSL: True,
    }
    mock_entry.options = {}

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow._reauth_entry = mock_entry

    fake_client = MagicMock()
    fake_client.brand = "tos"
    fake_client.async_start_auth = AsyncMock()
    fake_client.async_submit_pin = AsyncMock(side_effect=RuntimeError("bad pin"))
    fake_client.async_disconnect = AsyncMock()

    with patch("custom_components.vidaa.config_flow.VidaaClient", return_value=fake_client):
        res_err = await flow.async_step_auth(user_input={"pin_code": "1234"})
    assert res_err["type"] == "form"
    assert res_err["errors"]["base"] == "invalid_auth"
    assert flow.brand == "tos"
    assert flow.manufacturer == "Toshiba"

    # When async_start_auth fails during lazy hydration -> cannot_connect
    flow2 = VidaaConfigFlow()
    flow2.hass = hass
    flow2.context = {}
    flow2._reauth_entry = mock_entry
    failing_client = MagicMock()
    failing_client.async_start_auth = AsyncMock(side_effect=OSError("offline"))
    with patch("custom_components.vidaa.config_flow.VidaaClient", return_value=failing_client):
        res_conn = await flow2.async_step_auth()
    assert res_conn["errors"]["base"] == "cannot_connect"

    # Initial setup updates default brand from client.brand and finishes setup directly
    flow3 = VidaaConfigFlow()
    flow3.hass = hass
    flow3.context = {}
    flow3.ip_address = "192.168.1.100"
    flow3.client = MagicMock()
    flow3.client.brand = "loe"
    flow3.client.async_submit_pin = AsyncMock(return_value={"accesstoken": "ok"})
    flow3.client.async_disconnect = AsyncMock()
    with patch.object(flow3, "_async_discover_device_name", AsyncMock()):
        res_opts = await flow3.async_step_auth(user_input={"pin_code": "4321"})
    assert res_opts["type"] == "create_entry"
    assert res_opts["data"][CONF_BRAND] == "loe"
    assert flow3.brand == "loe"


@pytest.mark.anyio
async def test_certs_flow_branches_upload_and_manual_certs(tmp_path: Path) -> None:
    """Cover _resolve_ssl_certs, upload empty/error rollback, and async_step_certs validation paths."""
    hass = _make_hass()
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"

    # Sync _resolve_ssl_certs with brand hint
    with patch(
        "custom_components.vidaa.flow.certs.resolve_ssl_certs",
        return_value=(True, "/ssl/toshiba.crt", "/ssl/toshiba.key", True),
    ):
        assert flow._resolve_ssl_certs() is True
    assert flow.brand == "tos"
    assert flow.manufacturer == "Toshiba"

    with patch("custom_components.vidaa.flow.certs.resolve_ssl_certs", return_value=(False, None, None, True)):
        assert flow._resolve_ssl_certs() is False

    # Empty upload submission -> invalid_cert_archive
    res_empty = await flow.async_step_upload(user_input={})
    assert res_empty["errors"]["base"] == "invalid_cert_archive"

    # Generic connect failure after upload preserves valid certs and reports cannot_connect
    tmp_crt = tmp_path / ".storage" / "vidaa" / "certs" / "hisense.crt"
    tmp_key = tmp_path / ".storage" / "vidaa" / "certs" / "hisense.key"
    tmp_crt.parent.mkdir(parents=True, exist_ok=True)
    tmp_crt.write_text("c")
    tmp_key.write_text("k")
    with (
        patch(
            "custom_components.vidaa.flow.certs.async_process_uploaded_cert_file",
            AsyncMock(return_value=(str(tmp_crt), str(tmp_key), "his")),
        ),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=OSError("refused"))),
    ):
        res_fail = await flow.async_step_upload(user_input={"cert_file": "id1"})
    assert res_fail["errors"]["base"] == "cannot_connect"
    assert tmp_crt.exists()

    # async_step_certs: p12 failure, missing certfile, missing keyfile, invalid_ssl_cert, SSLError, Exception
    with (
        patch(
            "custom_components.vidaa.flow.certs.get_profile_default_cert_paths",
            return_value=("/c", "/k", "/d", "c", "k"),
        ),
        patch("custom_components.vidaa.flow.certs.extract_pkcs12_to_pem", return_value=None),
    ):
        res_p12 = await flow.async_step_certs(
            user_input={CONF_USE_SSL: True, CONF_CERTFILE: "/a.p12", CONF_KEYFILE: "/k"}
        )
    assert res_p12["errors"]["base"] == "invalid_ssl_cert"

    with (
        patch(
            "custom_components.vidaa.flow.certs.get_profile_default_cert_paths",
            return_value=("/c", "/k", "/d", "c", "k"),
        ),
        patch("custom_components.vidaa.flow.certs.check_certs_exist", side_effect=[False, False, True]),
    ):
        res_nocert = await flow.async_step_certs(
            user_input={CONF_USE_SSL: True, CONF_CERTFILE: "/c", CONF_KEYFILE: "/k"}
        )
    assert res_nocert["errors"][CONF_CERTFILE] == "certs_not_found"

    with (
        patch(
            "custom_components.vidaa.flow.certs.get_profile_default_cert_paths",
            return_value=("/c", "/k", "/d", "c", "k"),
        ),
        patch("custom_components.vidaa.flow.certs.check_certs_exist", side_effect=[False, True, False]),
    ):
        res_nokey = await flow.async_step_certs(
            user_input={CONF_USE_SSL: True, CONF_CERTFILE: "/c", CONF_KEYFILE: "/k"}
        )
    assert res_nokey["errors"][CONF_KEYFILE] == "certs_not_found"

    with (
        patch(
            "custom_components.vidaa.flow.certs.get_profile_default_cert_paths",
            return_value=("/c", "/k", "/d", "c", "k"),
        ),
        patch("custom_components.vidaa.flow.certs.check_certs_exist", return_value=True),
        patch("custom_components.vidaa.flow.certs.validate_ssl_certs", return_value=(False, "bad")),
    ):
        res_inv = await flow.async_step_certs(user_input={CONF_USE_SSL: True, CONF_CERTFILE: "/c", CONF_KEYFILE: "/k"})
    assert res_inv["errors"]["base"] == "invalid_ssl_cert"

    with (
        patch(
            "custom_components.vidaa.flow.certs.get_profile_default_cert_paths",
            return_value=("/c", "/k", "/d", "c", "k"),
        ),
        patch("custom_components.vidaa.flow.certs.check_certs_exist", return_value=True),
        patch("custom_components.vidaa.flow.certs.validate_ssl_certs", return_value=(True, None)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=ssl.SSLError("tls"))),
    ):
        res_ssl = await flow.async_step_certs(user_input={CONF_USE_SSL: True, CONF_CERTFILE: "/c", CONF_KEYFILE: "/k"})
    assert res_ssl["errors"]["base"] == "invalid_ssl_cert"

    with (
        patch(
            "custom_components.vidaa.flow.certs.get_profile_default_cert_paths",
            return_value=("/c", "/k", "/d", "c", "k"),
        ),
        patch("custom_components.vidaa.flow.certs.check_certs_exist", return_value=True),
        patch("custom_components.vidaa.flow.certs.validate_ssl_certs", return_value=(True, None)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=OSError("down"))),
    ):
        res_down = await flow.async_step_certs(user_input={CONF_USE_SSL: True, CONF_CERTFILE: "/c", CONF_KEYFILE: "/k"})
    assert res_down["errors"]["base"] == "cannot_connect"
