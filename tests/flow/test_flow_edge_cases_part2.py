"""Targeted unit tests closing config-flow, options-flow, and isolation branch coverage."""

from __future__ import annotations

import ssl
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.data_entry_flow import AbortFlow

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import (
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_IP_ADDRESS,
    CONF_KEY_REPEAT,
    CONF_MAC_ADDRESS,
    CONF_SECONDARY_MAC_ADDRESS,
    CONF_USE_SSL,
    DEFAULT_KEY_REPEAT,
)
from custom_components.vidaa.flow.helpers import (
    UploadedCertProcessingError,
    async_discover_device_details,
    async_process_uploaded_cert_file,
)
from custom_components.vidaa.flow.isolation import (
    cert_path_in_use_by_other_entries,
    normalize_mac_str,
    sanitize_cert_scope,
)
from custom_components.vidaa.flow.options import VidaaOptionsFlowHandler
from custom_components.vidaa.protocol.discovery import DiscoveredTvInfo
from tests.flow.test_flow_edge_cases import (
    _make_hass,
)


@pytest.mark.anyio
async def test_discovery_user_and_reauth_flow_branches() -> None:
    """Cover discovery confirm errors, user legacy/remove paths, and reauth/reconfigure edge cases."""
    hass = _make_hass()
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"
    flow.discovered_title = "Bedroom TV"

    with (
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=True)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=ssl.SSLError("handshake"))),
    ):
        res_ssl = await flow.async_step_discovery_confirm(user_input={})
    assert res_ssl["step_id"] == "upload"
    assert res_ssl["errors"]["base"] == "invalid_ssl_cert"

    with (
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=True)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=RuntimeError("err"))),
    ):
        res_err = await flow.async_step_discovery_confirm(user_input={})
    assert res_err["errors"]["base"] == "cannot_connect"

    with (
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=True)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=AbortFlow("already_configured"))),
        pytest.raises(AbortFlow),
    ):
        await flow.async_step_discovery_confirm(user_input={})

    # User flow: legacy connect error + modern missing certs -> upload + async_remove without hass
    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:11:22:33")),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=False)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=OSError("offline"))),
    ):
        res_leg = await flow.async_step_user(user_input={CONF_IP_ADDRESS: "192.168.1.100", CONF_AUTH_PROFILE: "legacy"})
    assert res_leg["errors"]["base"] == "cannot_connect"

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:11:22:33")),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=False)),
    ):
        res_up = await flow.async_step_user(user_input={CONF_IP_ADDRESS: "192.168.1.100", CONF_AUTH_PROFILE: "modern"})
    assert res_up["step_id"] == "upload"

    # _async_discover_device_name populates all metadata fields
    flow.client = MagicMock(brand="his")
    with patch(
        "custom_components.vidaa.flow.user.async_discover_device_details",
        AsyncMock(
            return_value={
                "title": "Living Room TV",
                "model": "65U7",
                "manufacturer": "Hisense",
                "brand": "his",
                "sw_version": "V1.0",
                "secondary_mac_address": "11:22:33:44:55:66",
                "mac_address": "aa:bb:cc:11:22:33",
            }
        ),
    ):
        await flow._async_discover_device_name()
    assert flow.model == "65U7"
    assert flow.sw_version == "V1.0"

    # async_remove with hass=None falls back to sync client.disconnect()
    sync_client = MagicMock()
    flow.hass = None
    flow.client = sync_client
    with patch("asyncio.get_running_loop", side_effect=RuntimeError("no loop")):
        flow.async_remove()
    sync_client.disconnect.assert_called_once()

    # Reauth helpers: async_step_reauth_confirm error + reconfigure missing certs
    flow.hass = hass
    entry = SimpleNamespace(
        entry_id="e1",
        data={CONF_IP_ADDRESS: "192.168.1.100", CONF_MAC_ADDRESS: "aa:bb:cc:11:22:33"},
        options={CONF_BRAND: "his", CONF_USE_SSL: True},
    )
    flow._reauth_entry = entry
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)

    reauth_client = MagicMock()
    reauth_client.brand = "his"
    reauth_client.async_start_auth = AsyncMock(side_effect=OSError("unreachable"))
    with patch("custom_components.vidaa.flow.reauth.VidaaClient", return_value=reauth_client):
        res_reauth_err = await flow.async_step_reauth_confirm(user_input={})
    assert res_reauth_err["errors"]["base"] == "cannot_connect"

    flow.context = {"entry_id": "e1"}
    with (
        patch("custom_components.vidaa.flow.reauth.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:11:22:33")),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=False)),
    ):
        res_reconf_up = await flow.async_step_reconfigure(
            user_input={CONF_IP_ADDRESS: "192.168.1.100", CONF_AUTH_PROFILE: "modern"}
        )
    assert res_reconf_up["step_id"] == "upload"

    with (
        patch("custom_components.vidaa.flow.reauth.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:11:22:33")),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=False)),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(side_effect=OSError("fail"))),
    ):
        res_reconf_err = await flow.async_step_reconfigure(
            user_input={CONF_IP_ADDRESS: "192.168.1.100", CONF_AUTH_PROFILE: "legacy"}
        )
    assert res_reconf_err["errors"]["base"] == "cannot_connect"


@pytest.mark.anyio
async def test_options_helpers_and_isolation_edge_cases() -> None:
    """Cover options aliases, invalid key_repeat, security upload, and helper error classifications."""
    hass = _make_hass()
    client = MagicMock(mac_wifi="aa:bb:cc:11:22:33", mac_ethernet="dd:ee:ff:44:55:66", source_dict={}, app_dict={})
    entry = SimpleNamespace(
        entry_id="opt_1",
        data={CONF_MAC_ADDRESS: "aa:bb:cc:11:22:33"},
        options={},
        runtime_data=SimpleNamespace(client=client),
    )
    opt = VidaaOptionsFlowHandler(entry)
    opt.hass = hass

    pwr_form = await opt.async_step_general()
    assert pwr_form["step_id"] == "power_network"
    pwr_clear = await opt.async_step_power_network(user_input={CONF_SECONDARY_MAC_ADDRESS: ""})
    assert pwr_clear["data"][CONF_SECONDARY_MAC_ADDRESS] == ""

    src_form = await opt.async_step_sources()
    assert src_form["step_id"] == "playback_sources"
    ps_form = await opt.async_step_picture_sound()
    assert ps_form["step_id"] == "features_remote"
    rk_submit = await opt.async_step_remote_keys(user_input={CONF_KEY_REPEAT: "not_a_num"})
    assert rk_submit["data"][CONF_KEY_REPEAT] == DEFAULT_KEY_REPEAT

    with patch(
        "custom_components.vidaa.flow.options_security.async_process_uploaded_cert_file",
        AsyncMock(side_effect=UploadedCertProcessingError("p12_decrypt_failed")),
    ):
        sec_err = await opt.async_step_certs(user_input={"cert_file": "bad_p12"})
    assert sec_err["errors"]["base"] == "p12_decrypt_failed"

    # Helper error classification branches
    for msg, expected_key in (
        ("exceeds maximum limit", "file_too_large"),
        ("Failed to decrypt PKCS#12", "p12_decrypt_failed"),
        ("Malformed certificate", "invalid_pem_bundle"),
        ("No VIDAA PKCS#12 keystore found", "no_p12_found"),
        ("unknown archive error", "invalid_cert_archive"),
    ):
        with (
            patch("custom_components.vidaa.repairs.extract_and_install_certs", side_effect=ValueError(msg)),
            patch("custom_components.vidaa.flow.helpers.extract_and_install_certs", side_effect=ValueError(msg)),
            pytest.raises(UploadedCertProcessingError) as exc_info,
        ):
            await async_process_uploaded_cert_file(hass, "/tmp/upload.bin", scope="tv1")
        assert exc_info.value.error_key == expected_key

    # async_discover_device_details dual-MAC ARP priority
    fp_client = MagicMock()
    fp_client.brand = "his"
    fp_client.async_get_device_fingerprint = AsyncMock(
        return_value={
            "friendly_name": "Renderer",
            "mac_wifi": "aa:bb:cc:11:22:33",
            "mac_ethernet": "dd:ee:ff:44:55:66",
            "manufacturer": "SmartTV",
            "brand": "his",
            "firmware_version": "V2.0",
        }
    )
    with patch("custom_components.vidaa.flow.helpers.async_resolve_mac", AsyncMock(return_value="dd:ee:ff:44:55:66")):
        details = await async_discover_device_details(hass, fp_client, "192.168.1.100")
    assert details["mac_address"] == "dd:ee:ff:44:55:66"
    assert details["secondary_mac_address"] == "aa:bb:cc:11:22:33"

    # Isolation utilities
    assert normalize_mac_str("invalid") is None
    assert sanitize_cert_scope("!!!") is None
    assert cert_path_in_use_by_other_entries(None, "/x") is False
    bad_hass = SimpleNamespace(config_entries=SimpleNamespace(async_entries=MagicMock(side_effect=RuntimeError)))
    assert cert_path_in_use_by_other_entries(bad_hass, "/x") is False
    assert DiscoveredTvInfo(host="192.168.1.100", title="TV", model="M", manufacturer="Hisense").is_vidaa is True
