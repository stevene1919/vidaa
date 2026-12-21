"""Failure, token-recovery, reauth, and repairs user journey tests."""

from __future__ import annotations

import asyncio
import stat
import time
from pathlib import Path
from types import MappingProxyType
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.exceptions import HomeAssistantError

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import CONF_CERT_FILE, CONF_CERTFILE, CONF_KEYFILE, CONF_USE_SSL
from custom_components.vidaa.lifecycle import async_sync_certificate_repair_issue
from custom_components.vidaa.repairs import CertificateMissingRepairFlow, _entry_placeholders
from tests.journeys.fake_tv import (
    FakeVidaaTV,
    bind_tv_entities,
    create_synthetic_xapk,
    make_journey_entry,
    make_journey_hass,
)


@pytest.mark.anyio
async def test_expired_access_token_silent_recovery_and_reconnect_journey() -> None:
    """Expired access token (rc=5) refreshes silently, persists tokens, and reconnects without reauth."""
    tv = FakeVidaaTV(
        valid_access_tokens={"fresh_only"},
        valid_refresh_tokens={"valid_refresh"},
    )
    hass = make_journey_hass()
    entry = make_journey_entry()
    persisted: list[dict] = []

    client = VidaaClient(
        ip=tv.ip,
        mac=tv.mac,
        client_id="cid",
        username="paired_user",
        access_token="expired_access",
        refresh_token="valid_refresh",
        refresh_token_time=1700000000,
        refresh_token_duration=30_000,
        use_ssl=False,
    )
    client._loop = hass.loop
    client.async_sync_clock = AsyncMock(return_value=0)
    client.register_token_refreshed_callback(
        lambda c: persisted.append({"access": c.access_token, "refresh": c.refresh_token})
    )
    entities = await bind_tv_entities(client, entry, hass)

    with (
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.auth.Client", tv.client_factory, create=True),
        patch("aiomqtt.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.auth.build_mqtt_ssl_context", return_value=None),
    ):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected and client.access_token == "issued_access_1")

            assert client.auth_failed is False
            assert entry.async_start_reauth.call_count == 0
            assert persisted == [{"access": "issued_access_1", "refresh": "issued_refresh_1"}]
            assert entities.mqtt_connected.is_on is True
            assert entities.session_status.native_value in ("active", "standby")
        finally:
            await entities.cleanup()
            await client.async_disconnect()


@pytest.mark.anyio
async def test_invalidated_tokens_trigger_reauth_and_recover_journey(tmp_path: Path) -> None:
    """Broker rejecting refresh 3x marks entities unavailable, triggers reauth, and user re-pairs cleanly."""
    tv = FakeVidaaTV(reject_all_tokens=True, expected_pin="4321")
    hass = make_journey_hass()
    entry = make_journey_entry()
    entry.async_start_reauth = MagicMock()

    client = VidaaClient(
        ip=tv.ip,
        mac=tv.mac,
        client_id="cid",
        username="his$u",
        access_token="revoked_access",
        refresh_token="revoked_refresh",
        refresh_token_time=1700000000,
        refresh_token_duration=30_000,
        use_ssl=False,
    )
    client._loop = hass.loop
    client.async_sync_clock = AsyncMock(return_value=0)
    client._token_manager.BROKER_REJECTION_DELAYS = (0.01, 0.01, 0.01)
    client.register_auth_failed_callback(lambda _c: entry.async_start_reauth(hass))
    entities = await bind_tv_entities(client, entry, hass)

    with (
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("aiomqtt.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.auth.build_mqtt_ssl_context", return_value=None),
    ):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.auth_failed is True and entry.async_start_reauth.called)

            assert entities.media_player.available is False
            assert entities.session_status.native_value == "reauth_required"
            with pytest.raises(HomeAssistantError) as exc_info:
                await entities.media_player.async_turn_on()
            assert exc_info.value.translation_key == "auth_required"

            # TV accepts new pairing after user resets/re-pairs
            tv.reject_all_tokens = False
            flow = VidaaConfigFlow()
            flow.hass = hass
            flow.context = {"entry_id": entry.entry_id}
            flow._get_reauth_entry = MagicMock(return_value=entry)
            flow.async_update_reload_and_abort = MagicMock(
                return_value={"type": "abort", "reason": "reauth_successful"}
            )

            with (
                patch("custom_components.vidaa.flow.reauth.wol.send_wake_on_lan", return_value=True),
                patch(
                    "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_tv_timestamp",
                    AsyncMock(return_value=1700000000),
                ),
            ):
                confirm = await flow.async_step_reauth(entry.data)
                assert confirm["step_id"] == "reauth_confirm"
                pin_form = await flow.async_step_reauth_confirm(user_input={})
                assert pin_form["step_id"] == "auth"
                done = await flow.async_step_auth(user_input={"pin_code": "4321"})

            assert done["type"] == "abort"
            assert done["reason"] == "reauth_successful"
            if flow.client is not None:
                await flow.client.async_disconnect()
        finally:
            await entities.cleanup()
            await client.async_disconnect()


@pytest.mark.anyio
async def test_deleted_cert_repair_flow_recovery_journey(tmp_path: Path) -> None:
    """Missing cert creates repair issue with MappingProxyType ip_address and recovers via file upload."""
    hass = make_journey_hass()
    hass.config.config_dir = str(tmp_path)
    hass.config.path = MagicMock(side_effect=lambda *parts: str(tmp_path.joinpath(*parts)))

    entry = make_journey_entry()
    entry.data = MappingProxyType({**entry.data, CONF_USE_SSL: True})
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)

    client = MagicMock()
    client.certfile = str(tmp_path / "missing.crt")
    client.keyfile = str(tmp_path / "missing.key")

    with patch("custom_components.vidaa.lifecycle.ir.async_create_issue") as mock_create_issue:
        await async_sync_certificate_repair_issue(hass, entry, client, use_ssl=True, auth_profile="modern")

    mock_create_issue.assert_called_once()
    assert _entry_placeholders(hass, entry.entry_id) == {
        "name": "Living Room TV",
        "ip_address": "192.168.1.100",
    }

    xapk_path = create_synthetic_xapk(tmp_path, "replacement.xapk")
    repair_flow = CertificateMissingRepairFlow(entry_id=entry.entry_id)
    repair_flow.hass = hass
    repair_flow.async_create_entry = MagicMock(side_effect=lambda **kw: {"type": "create_entry", **kw})

    res = await repair_flow.async_step_init(user_input={CONF_CERT_FILE: str(xapk_path)})
    assert res["type"] == "create_entry"
    assert Path(entry.options[CONF_CERTFILE]).exists()
    assert stat.S_IMODE(Path(entry.options[CONF_KEYFILE]).stat().st_mode) == 0o600
    hass.config_entries.async_reload.assert_awaited_once_with(entry.entry_id)
    await asyncio.sleep(0)


@pytest.mark.anyio
async def test_proactive_near_expiry_renewal_journey_against_fake_tv() -> None:
    """Near-expiry access token triggers awake renewal against FakeVidaaTV and updates persisted tokens."""
    now = int(time.time())
    tv = FakeVidaaTV(
        valid_access_tokens={"expiring_access"},
        valid_refresh_tokens={"valid_refresh"},
    )
    hass = make_journey_hass()
    persisted: list[tuple[str | None, str | None]] = []

    client = VidaaClient(
        ip=tv.ip,
        mac=tv.mac,
        client_id="cid",
        username="paired_user",
        access_token="expiring_access",
        access_token_time=now - (40 * 3600),  # 8h left (<12h margin)
        access_token_duration=2,
        refresh_token="valid_refresh",
        refresh_token_time=now - (40 * 3600),
        refresh_token_duration=30,
        use_ssl=False,
    )
    client._loop = hass.loop
    client.async_sync_clock = AsyncMock(return_value=0)
    client.register_token_refreshed_callback(lambda c: persisted.append((c.access_token, c.refresh_token)))

    with (
        patch("custom_components.vidaa.protocol.connection.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.auth.Client", tv.client_factory, create=True),
        patch("aiomqtt.Client", tv.client_factory),
        patch("custom_components.vidaa.protocol.auth.build_mqtt_ssl_context", return_value=None),
    ):
        try:
            await client.async_connect_and_run()
            await tv.wait_for(lambda: client.connected)
            client.is_on = True

            await client._token_manager.async_maybe_refresh_while_awake()
            await tv.wait_for(lambda: client.connected and client.access_token == "issued_access_1")

            assert persisted == [("issued_access_1", "issued_refresh_1")]
            assert client._token_manager.awake_refresh_failures == 0
        finally:
            await client.async_disconnect()
