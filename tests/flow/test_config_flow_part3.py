"""Tests for Hisense VIDAA config flow and auto-discovery."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.service_info.ssdp import SsdpServiceInfo

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import (
    CONF_IP_ADDRESS,
)


@pytest.mark.anyio
async def test_ssdp_discovery_dhcp_renewal_updates_ip_and_aborts():
    """Verify SSDP discovery of an existing TV that renewed DHCP IP updates the IP and aborts."""
    from homeassistant.data_entry_flow import AbortFlow

    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    flow.async_set_unique_id = AsyncMock(return_value=None)
    # When unique ID is already configured, HA's _abort_if_unique_id_configured raises AbortFlow("already_configured")
    flow._abort_if_unique_id_configured = MagicMock(side_effect=AbortFlow("already_configured"))

    discovery_info = SsdpServiceInfo(
        ssdp_usn="uuid:12345678-1234-5678-1234-567812345678::urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_st="urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_location="http://192.168.1.199:38400/MediaServer/rendererdevicedesc.xml",
        ssdp_headers={"_host": "192.168.1.199"},
        upnp={
            "friendlyName": "Living Room TV",
            "manufacturer": "Hisense",
            "modelName": "65U7G",
            "modelDescription": "vidaa_support=1\nbrand=his\nmacWifi=e8:51:77:aa:bb:cc\n",
        },
    )

    with pytest.raises(AbortFlow) as exc_info:
        await flow.async_step_ssdp(discovery_info)

    assert exc_info.value.reason == "already_configured"
    flow._abort_if_unique_id_configured.assert_called_once_with(updates={CONF_IP_ADDRESS: "192.168.1.199"})


@pytest.mark.anyio
async def test_ssdp_discovery_duplicate_ip_aborts_without_mac():
    """Verify SSDP discovery aborts when IP matches an existing entry even if MAC is not yet resolved."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    existing_entry = MagicMock()
    existing_entry.data = {CONF_IP_ADDRESS: "192.168.1.100"}
    flow._async_current_entries = MagicMock(return_value=[existing_entry])
    flow.async_set_unique_id = AsyncMock()

    discovery_info = SsdpServiceInfo(
        ssdp_usn="uuid:dummy::urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_st="urn:schemas-upnp-org:device:MediaRenderer:1",
        ssdp_location="http://192.168.1.100:38400/MediaServer/rendererdevicedesc.xml",
        ssdp_headers={"_host": "192.168.1.100"},
        upnp={
            "friendlyName": "Living Room TV",
            "manufacturer": "Hisense",
            "modelName": "65U7G",
            "modelDescription": "vidaa_support=1\n",
        },
    )

    result = await flow.async_step_ssdp(discovery_info)
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


@pytest.mark.anyio
async def test_user_step_legacy_profile_without_certs_proceeds(monkeypatch):
    """Test user flow with legacy profile proceeds without certs (Issue #71)."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    monkeypatch.setattr(
        "custom_components.vidaa.flow.user.async_resolve_mac",
        AsyncMock(return_value="e8:51:77:aa:bb:cc"),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.config_flow.VidaaConfigFlow._async_init_client_and_auth",
        AsyncMock(return_value={"type": "create_entry", "title": "Hisense TV", "data": {}, "options": {}}),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.config_flow.VidaaConfigFlow._async_resolve_ssl_certs",
        AsyncMock(return_value=False),
    )

    result = await flow.async_step_user(user_input={"ip_address": "192.168.1.46", "auth_profile": "legacy"})
    assert result["type"] == "create_entry"
    assert flow.certfile is None
    assert flow.keyfile is None
    assert flow.use_ssl is True


@pytest.mark.anyio
async def test_upload_step_success(tmp_path, monkeypatch):
    """Test successful upload step extracting certificates and progressing to auth."""
    import zipfile

    from tests.protocol.test_crypto import _create_test_p12_bytes

    p12_bytes = _create_test_p12_bytes()
    apk_path = tmp_path / "app.apk"
    with zipfile.ZipFile(apk_path, "w") as z:
        z.writestr("res/raw/client_mobile_android.p12", p12_bytes)

    target_certs_dir = tmp_path / "certs"

    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.config = MagicMock()
    hass.config.path = MagicMock(return_value=str(target_certs_dir))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"

    monkeypatch.setattr(
        "custom_components.vidaa.config_flow.VidaaConfigFlow._async_init_client_and_auth",
        AsyncMock(return_value={"type": "form", "step_id": "auth"}),
    )

    result = await flow.async_step_upload(user_input={"cert_file": str(apk_path)})
    assert result["type"] == "form"
    assert result["step_id"] == "auth"
    assert flow.certfile == str(target_certs_dir / "192_168_1_100" / "hisense.crt")
    assert flow.keyfile == str(target_certs_dir / "192_168_1_100" / "hisense.key")
    assert flow.use_ssl is True


@pytest.mark.anyio
async def test_upload_step_manual_paths_without_file():
    """Test checking 'manual_paths' without providing cert_file routes directly to certs step."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"

    result = await flow.async_step_upload(user_input={"manual_paths": True})
    assert result["type"] == "form"
    assert result["step_id"] == "certs"


@pytest.mark.anyio
async def test_upload_step_crt_only_rejected(tmp_path):
    """Test uploading CRT-only without key is rejected with invalid_pem_bundle error."""
    crt_file = tmp_path / "only.crt"
    crt_file.write_text("-----BEGIN CERTIFICATE-----\nMIIB...\n-----END CERTIFICATE-----\n")

    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.config = MagicMock()
    hass.config.path = MagicMock(return_value=str(tmp_path / "certs"))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"

    result = await flow.async_step_upload(user_input={"cert_file": str(crt_file)})
    assert result["type"] == "form"
    assert result["step_id"] == "upload"
    assert result["errors"]["base"] == "invalid_pem_bundle"


@pytest.mark.anyio
async def test_upload_step_invalid_archive(monkeypatch):
    """Test error handling when uploaded file contains no valid keystore."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(
        side_effect=ValueError("No VIDAA PKCS#12 keystore found in uploaded archive")
    )
    hass.config = MagicMock()
    hass.config.path = MagicMock(return_value="/config/.storage/vidaa/certs")

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"

    result = await flow.async_step_upload(user_input={"cert_file": "bad_file"})
    assert result["type"] == "form"
    assert result["step_id"] == "upload"
    assert result["errors"]["base"] == "no_p12_found"


@pytest.mark.anyio
async def test_upload_step_decrypt_failed(monkeypatch):
    """Test error handling when keystore password decryption fails."""
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(
        side_effect=ValueError("Failed to decrypt PKCS#12 keystore from uploaded file")
    )
    hass.config = MagicMock()
    hass.config.path = MagicMock(return_value="/config/.storage/vidaa/certs")

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"

    result = await flow.async_step_upload(user_input={"cert_file": "bad_p12"})
    assert result["type"] == "form"
    assert result["step_id"] == "upload"
    assert result["errors"]["base"] == "p12_decrypt_failed"


@pytest.mark.anyio
async def test_manual_setup_auto_brand_applies_upload_hint():
    """Leaving brand on 'auto' in manual setup must apply partner brand hints from uploaded certs."""
    import asyncio

    hass = MagicMock(spec=HomeAssistant)
    hass.loop = asyncio.get_running_loop()

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:dd:ee:ff")),
        patch.object(flow, "async_set_unique_id", AsyncMock()),
        patch.object(flow, "_abort_if_unique_id_configured"),
        patch.object(flow, "_async_resolve_ssl_certs", AsyncMock(return_value=False)),
    ):
        res = await flow.async_step_user(
            user_input={
                "ip_address": "192.168.1.100",
                "advanced_options": {"brand": "auto", "auth_profile": "auto"},
            }
        )
    assert res["step_id"] == "upload"
    assert flow.brand == "auto"

    with (
        patch(
            "custom_components.vidaa.flow.certs.async_process_uploaded_cert_file",
            AsyncMock(
                return_value=(
                    "/config/.storage/vidaa/certs/hisense.crt",
                    "/config/.storage/vidaa/certs/hisense.key",
                    "tos",
                )
            ),
        ),
        patch.object(flow, "_async_init_client_and_auth", AsyncMock(return_value={"type": "form", "step_id": "auth"})),
    ):
        res_upload = await flow.async_step_upload(user_input={"cert_file": "toshiba_apk"})

    assert res_upload["step_id"] == "auth"
    assert flow.brand == "tos"
    assert flow.manufacturer == "Toshiba"
