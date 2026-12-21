"""End-to-end onboarding user journey tests using FakeVidaaTV."""

from __future__ import annotations

import stat
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import CONF_BRAND, CONF_CERTFILE, CONF_IP_ADDRESS, CONF_KEYFILE
from tests.journeys.fake_tv import FakeVidaaTV, create_synthetic_xapk, make_journey_hass


@pytest.mark.anyio
async def test_beginner_xapk_upload_partner_brand_early_tokenissuance_journey(tmp_path: Path) -> None:
    """User uploads a vendor .xapk with brand='auto', enters spaced PIN, and captures early tokenissuance."""
    tv = FakeVidaaTV(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", brand="tos", expected_pin="1234")
    tv.early_tokenissuance = True
    xapk_path = create_synthetic_xapk(tmp_path, "toshiba_remote.xapk")

    hass = make_journey_hass()
    hass.config.config_dir = str(tmp_path)
    hass.config.path = MagicMock(side_effect=lambda *parts: str(tmp_path.joinpath(*parts)))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()
    flow.async_create_entry = MagicMock(side_effect=lambda **kw: {"type": "create_entry", **kw})

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value=tv.mac)),
        patch(
            "custom_components.vidaa.protocol.cert_profiles._get_default_search_dirs",
            return_value=[
                str(Path(flow.certfile).parent) if flow.certfile else str(tmp_path / ".storage" / "vidaa" / "certs")
            ],
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
            AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_tv_timestamp",
            AsyncMock(return_value=1700000000),
        ),
        patch(
            "custom_components.vidaa.client.VidaaClient.async_probe_auth_methods",
            AsyncMock(return_value={"modern_dynamic": {"supported": True}}),
        ),
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.connection.build_mqtt_ssl_context", return_value=None),
    ):
        step1 = await flow.async_step_user(
            user_input={
                CONF_IP_ADDRESS: tv.ip,
                "advanced_options": {"brand": "auto", "auth_profile": "auto"},
            }
        )
        assert step1["step_id"] == "upload"

        step2 = await flow.async_step_upload(user_input={"cert_file": str(xapk_path)})
        assert step2["step_id"] == "auth"
        assert flow.brand == "tos"
        assert flow.manufacturer == "Toshiba"

        # User enters PIN with spaces and dashes while TV pushes tokenissuance immediately on PIN accept
        result = await flow.async_step_auth(user_input={"pin_code": " 12-34 "})

    assert result["type"] == "create_entry"
    assert result["options"]["enable_wol"] is True
    assert result["options"]["enable_picture_controls"] is False
    assert result["options"]["enable_sound_controls"] is False
    data = result["data"]
    assert data[CONF_BRAND] == "tos"
    assert data["access_token"] == "issued_access_1"
    assert data["refresh_token"] == "issued_refresh_1"
    assert stat.S_IMODE(Path(data[CONF_KEYFILE]).stat().st_mode) == 0o600
    assert Path(data[CONF_CERTFILE]).exists()
    assert not any(topic.endswith("/platform_service/data/gettoken") for topic, _ in tv.published)


@pytest.mark.anyio
async def test_wrong_pin_retry_and_flow_abort_cleanup_journey(tmp_path: Path) -> None:
    """Wrong PIN surfaces invalid_auth without leaking _token_future; retry succeeds; abort disconnects."""
    tv = FakeVidaaTV(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", expected_pin="1234")
    xapk_path = create_synthetic_xapk(tmp_path, "vidaa_remote.xapk")

    hass = make_journey_hass()
    hass.config.config_dir = str(tmp_path)
    hass.config.path = MagicMock(side_effect=lambda *parts: str(tmp_path.joinpath(*parts)))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()
    flow.async_create_entry = MagicMock(side_effect=lambda **kw: {"type": "create_entry", **kw})

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value=tv.mac)),
        patch(
            "custom_components.vidaa.protocol.cert_profiles._get_default_search_dirs",
            return_value=[
                str(Path(flow.certfile).parent) if flow.certfile else str(tmp_path / ".storage" / "vidaa" / "certs")
            ],
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
            AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_tv_timestamp",
            AsyncMock(return_value=1700000000),
        ),
        patch(
            "custom_components.vidaa.client.VidaaClient.async_probe_auth_methods",
            AsyncMock(return_value={"modern_dynamic": {"supported": True}}),
        ),
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.connection.build_mqtt_ssl_context", return_value=None),
    ):
        await flow.async_step_user(user_input={CONF_IP_ADDRESS: tv.ip})
        auth_form = await flow.async_step_upload(user_input={"cert_file": str(xapk_path)})
        assert auth_form["step_id"] == "auth"

        wrong_pin_res = await flow.async_step_auth(user_input={"pin_code": "9999"})
        assert wrong_pin_res["type"] == "form"
        assert wrong_pin_res["step_id"] == "auth"
        assert wrong_pin_res["errors"]["base"] == "invalid_auth"
        assert flow.client is not None
        assert flow.client._token_future is None

        right_pin_res = await flow.async_step_auth(user_input={"pin_code": "1234"})
        assert right_pin_res["type"] == "create_entry"

        # Aborting a separate in-progress flow cleans up its client cleanly
        import asyncio

        flow2 = VidaaConfigFlow()
        flow2.hass = hass
        mock_flow2_client = MagicMock()
        mock_flow2_client.async_disconnect = AsyncMock()
        flow2.client = mock_flow2_client
        flow2.async_remove()
        await asyncio.sleep(0)
        mock_flow2_client.async_disconnect.assert_awaited_once()

    if flow.client is not None:
        await flow.client.async_disconnect()


@pytest.mark.anyio
async def test_transient_tv_sleep_during_upload_preserves_certs_for_retry_journey(tmp_path: Path) -> None:
    """If TV is asleep during upload (cannot_connect), extracted certs stay on disk for immediate retry."""
    tv = FakeVidaaTV(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", expected_pin="1234")
    xapk_path = create_synthetic_xapk(tmp_path, "hisense.xapk")

    hass = make_journey_hass()
    hass.config.config_dir = str(tmp_path)
    hass.config.path = MagicMock(side_effect=lambda *parts: str(tmp_path.joinpath(*parts)))

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = tv.ip
    flow.mac_address = tv.mac
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()

    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value=tv.mac)),
        patch(
            "custom_components.vidaa.protocol.cert_profiles._get_default_search_dirs",
            return_value=[
                str(Path(flow.certfile).parent) if flow.certfile else str(tmp_path / ".storage" / "vidaa" / "certs")
            ],
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
            AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.vidaa.client.VidaaClient.async_probe_auth_methods",
            AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.vidaa.client.VidaaClient.async_start_auth",
            AsyncMock(side_effect=OSError("Host unreachable")),
        ),
    ):
        err_res = await flow.async_step_upload(user_input={"cert_file": str(xapk_path)})

    assert err_res["type"] == "form"
    assert err_res["step_id"] == "upload"
    assert err_res["errors"]["base"] == "cannot_connect"
    assert flow.certfile is not None and Path(flow.certfile).exists()
    assert flow.keyfile is not None and Path(flow.keyfile).exists()

    # TV wakes up: user submits IP again and skips upload because valid certs were preserved
    with (
        patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value=tv.mac)),
        patch(
            "custom_components.vidaa.protocol.cert_profiles._get_default_search_dirs",
            return_value=[
                str(Path(flow.certfile).parent) if flow.certfile else str(tmp_path / ".storage" / "vidaa" / "certs")
            ],
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
            AsyncMock(return_value={}),
        ),
        patch(
            "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_tv_timestamp",
            AsyncMock(return_value=1700000000),
        ),
        patch(
            "custom_components.vidaa.client.VidaaClient.async_probe_auth_methods",
            AsyncMock(return_value={"modern_dynamic": {"supported": True}}),
        ),
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.connection.build_mqtt_ssl_context", return_value=None),
    ):
        retry_res = await flow.async_step_user(user_input={CONF_IP_ADDRESS: tv.ip})

    assert retry_res["step_id"] == "auth"
    if flow.client is not None:
        await flow.client.async_disconnect()
