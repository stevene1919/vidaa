"""Unit tests for multi-TV isolation, service dispatch, deduplication, and UX placeholders."""

from __future__ import annotations

import glob
import json
import logging
import socket
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import (
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    CONF_SECONDARY_MAC_ADDRESS,
)
from custom_components.vidaa.lifecycle import async_ensure_entry_mac, async_sync_certificate_repair_issue
from custom_components.vidaa.repairs import AuthTokenInvalidatedRepairFlow, CertificateMissingRepairFlow
from custom_components.vidaa.switch import VidaaDebugLoggingSwitch
from custom_components.vidaa.tv.fingerprint import query_mdns_fingerprint
from tests.test_multi_tv_handling import (
    _create_p12_bytes,  # noqa: F401
)


@pytest.mark.anyio
async def test_duplicate_tv_guards_for_secondary_mac_no_arp_ip_and_reconfigure() -> None:
    """Duplicate guards block dual-MAC re-discovery, VLAN no-ARP IP duplicates, and reconfigure collisions."""
    entry1 = SimpleNamespace(
        entry_id="e1",
        title="Living Room TV",
        unique_id="aa:bb:cc:11:22:33",
        data={
            CONF_IP_ADDRESS: "192.168.1.101",
            CONF_MAC_ADDRESS: "aa:bb:cc:11:22:33",
            CONF_SECONDARY_MAC_ADDRESS: "aa:bb:cc:11:22:34",
        },
        options={},
    )
    entry2 = SimpleNamespace(
        entry_id="e2",
        title="Bedroom TV",
        unique_id="dd:ee:ff:44:55:66",
        data={CONF_IP_ADDRESS: "192.168.1.100", CONF_MAC_ADDRESS: "dd:ee:ff:44:55:66"},
        options={},
    )
    hass = MagicMock(spec=HomeAssistant)
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[entry1, entry2])
    hass.config_entries.async_get_entry = MagicMock(side_effect=lambda eid: entry2 if eid == "e2" else entry1)

    # 1. Discovery with TV1's secondary MAC on a new IP aborts and updates IP
    disc_flow = VidaaConfigFlow()
    disc_flow.hass = hass
    disc_flow.context = {}
    disc_flow._async_current_entries = MagicMock(return_value=[entry1, entry2])
    disc_flow.async_set_unique_id = AsyncMock()
    disc_flow._abort_if_unique_id_configured = MagicMock()

    parsed = SimpleNamespace(
        host="192.168.1.199",
        title="Living Room TV",
        manufacturer="Hisense",
        model="65U7",
        brand="his",
        mac_address="aa:bb:cc:11:22:34",
        secondary_mac_address=None,
        unique_id="aa:bb:cc:11:22:34",
    )
    res_disc = await disc_flow._async_handle_discovery(parsed)
    assert res_disc["type"] == "abort"
    assert res_disc["reason"] == "already_configured"
    hass.config_entries.async_update_entry.assert_called_once()

    # 2. Manual setup with ARP returning None and existing IP aborts already_configured
    user_flow = VidaaConfigFlow()
    user_flow.hass = hass
    user_flow.context = {}
    user_flow.ip_address = "192.168.1.101"
    user_flow.mac_address = None
    user_flow._async_current_entries = MagicMock(return_value=[entry1, entry2])
    with patch("custom_components.vidaa.flow.user.async_resolve_mac", AsyncMock(return_value=None)):
        res_user = await user_flow._async_init_client_and_auth()
    assert res_user["type"] == "abort"
    assert res_user["reason"] == "already_configured"

    # 3. Reconfigure TV2 to TV1's IP when ARP fails aborts already_configured
    reconf_flow = VidaaConfigFlow()
    reconf_flow.hass = hass
    reconf_flow.context = {"entry_id": "e2"}
    with patch("custom_components.vidaa.flow.reauth.async_resolve_mac", AsyncMock(return_value=None)):
        res_reconf = await reconf_flow.async_step_reconfigure(user_input={CONF_IP_ADDRESS: "192.168.1.101"})
    assert res_reconf["type"] == "abort"
    assert res_reconf["reason"] == "already_configured"

    # 4. Startup MAC enrichment does not steal another entry's unique_id
    hass.config_entries.async_update_entry.reset_mock()
    hass.async_add_executor_job = AsyncMock(return_value="aa:bb:cc:11:22:33")
    entry_no_mac = SimpleNamespace(
        entry_id="e3",
        title="Third TV",
        unique_id="third_uid",
        data={CONF_IP_ADDRESS: "192.168.1.102"},
        options={},
    )
    hass.config_entries.async_entries = MagicMock(return_value=[entry1, entry_no_mac])
    await async_ensure_entry_mac(hass, entry_no_mac)
    assert hass.config_entries.async_update_entry.call_args.kwargs["unique_id"] == "third_uid"


@pytest.mark.anyio
async def test_repairs_and_pin_prompt_include_tv_placeholders_and_valid_translations() -> None:
    """Repairs issues/dialogs and PIN prompts identify the target TV across all 14 translation files."""
    entry = SimpleNamespace(
        entry_id="entry_bed",
        title="Bedroom TV",
        data={CONF_IP_ADDRESS: "192.168.1.100"},
        options={},
    )
    hass = MagicMock(spec=HomeAssistant)
    hass.config_entries = MagicMock()
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)
    hass.async_add_executor_job = AsyncMock(return_value=False)
    client = SimpleNamespace(certfile=None, keyfile=None)

    with patch("custom_components.vidaa.lifecycle.ir.async_create_issue") as mock_create_issue:
        await async_sync_certificate_repair_issue(hass, entry, client, use_ssl=True, auth_profile="modern")
        mock_create_issue.assert_called_once()
        assert mock_create_issue.call_args.kwargs["translation_placeholders"] == {
            "name": "Bedroom TV",
            "ip_address": "192.168.1.100",
        }

    cert_flow = CertificateMissingRepairFlow(entry_id="entry_bed")
    cert_flow.hass = hass
    cert_form = await cert_flow.async_step_confirm()
    assert cert_form["description_placeholders"] == {"name": "Bedroom TV", "ip_address": "192.168.1.100"}

    auth_issue_flow = AuthTokenInvalidatedRepairFlow(entry_id="entry_bed")
    auth_issue_flow.hass = hass
    auth_issue_form = await auth_issue_flow.async_step_confirm()
    assert auth_issue_form["description_placeholders"] == {"name": "Bedroom TV", "ip_address": "192.168.1.100"}

    pin_flow = VidaaConfigFlow()
    pin_flow.hass = hass
    pin_flow.ip_address = "192.168.1.100"
    pin_flow.discovered_title = "Bedroom TV"
    pin_flow.client = MagicMock()
    pin_form = await pin_flow.async_step_auth()
    assert pin_form["description_placeholders"] == {"name": "Bedroom TV", "ip_address": "192.168.1.100"}

    base = Path(__file__).resolve().parent.parent / "custom_components" / "vidaa"
    files = [str(base / "strings.json"), *sorted(glob.glob(str(base / "translations" / "*.json")))]
    assert len(files) == 14
    for path in files:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        assert "{name}" in data["config"]["step"]["auth"]["description"]
        assert "{ip_address}" in data["config"]["step"]["auth"]["description"]
        assert "{name}" in data["issues"]["certificate_missing"]["title"]
        assert "{name}" in data["issues"]["certificate_missing"]["fix_flow"]["step"]["confirm"]["description"]
        assert "{ip_address}" in data["issues"]["certificate_missing"]["fix_flow"]["step"]["confirm"]["description"]


@pytest.mark.anyio
async def test_debug_logging_switch_syncs_across_multiple_tvs() -> None:
    """Toggling debug logging on one TV updates the switch state on every configured TV."""
    hass = MagicMock(spec=HomeAssistant)
    hass.data = {}
    client1 = MagicMock(ip="192.168.1.101")
    client2 = MagicMock(ip="192.168.1.100")
    entry1 = SimpleNamespace(entry_id="e1", title="TV 1", data={}, options={})
    entry2 = SimpleNamespace(entry_id="e2", title="TV 2", data={}, options={})

    sw1 = VidaaDebugLoggingSwitch(client1, entry1)
    sw2 = VidaaDebugLoggingSwitch(client2, entry2)
    sw1.hass = hass
    sw2.hass = hass
    sw1.async_write_ha_state = MagicMock()
    sw2.async_write_ha_state = MagicMock()

    await sw1.async_added_to_hass()
    await sw2.async_added_to_hass()

    try:
        await sw1.async_turn_on()
        assert sw1.is_on is True
        assert sw2.is_on is True
        sw1.async_write_ha_state.assert_called_once()
        sw2.async_write_ha_state.assert_called_once()

        sw1.async_write_ha_state.reset_mock()
        sw2.async_write_ha_state.reset_mock()

        await sw2.async_turn_off()
        assert sw1.is_on is False
        assert sw2.is_on is False
        sw1.async_write_ha_state.assert_called_once()
        sw2.async_write_ha_state.assert_called_once()
    finally:
        logging.getLogger("custom_components.vidaa").setLevel(logging.NOTSET)
        await sw1.async_will_remove_from_hass()
        await sw2.async_will_remove_from_hass()


def test_query_mdns_fingerprint_ignores_other_smart_tvs() -> None:
    """mDNS fingerprinting only accepts records whose IP matches target_ip."""
    mock_zc = MagicMock()
    other_tv = MagicMock()
    other_tv.addresses = [socket.inet_aton("192.168.1.199")]
    other_tv.properties = {b"model": b"Wrong_TV", b"fv": b"V9.9", b"serialNumber": b"WRONG"}
    mock_zc.get_service_info.return_value = other_tv

    class MockBrowser:
        def __init__(self, zc, types, listener):
            for t in types:
                listener.add_service(zc, t, "Other Smart TV")

        def cancel(self):
            pass

    with (
        patch("zeroconf.ServiceBrowser", MockBrowser),
        patch("time.sleep"),
    ):
        info = query_mdns_fingerprint("192.168.1.100", zc=mock_zc)

    assert info["model_code"] is None
    assert info["firmware_version"] is None
    assert info["serial_number"] is None
