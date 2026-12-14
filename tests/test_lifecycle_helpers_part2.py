"""Silver coverage tests for tv/tokens.py, flow/helpers.py, and lifecycle.py."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import (
    CONF_MAC_ADDRESS,
    CONF_SECONDARY_MAC_ADDRESS,
)
from custom_components.vidaa.lifecycle import (
    async_ensure_entry_mac,
    register_clock_sync_hooks,
    register_device_info_enrichment,
)


@pytest.mark.anyio
async def test_lifecycle_coverage() -> None:
    """Cover lifecycle.py remaining duplicate-MAC, clock-sync error, and device enrichment branches."""
    # async_ensure_entry_mac keeps existing unique_id if resolved MAC belongs to another entry
    other_entry = SimpleNamespace(entry_id="e_other", title="Other TV", unique_id="e8:51:77:aa:bb:cc")
    target_entry = SimpleNamespace(
        entry_id="e_target", title="TV", unique_id=None, data={"ip_address": "192.168.1.100"}
    )
    hass_mac = SimpleNamespace(
        async_add_executor_job=AsyncMock(return_value="e8:51:77:aa:bb:cc"),
        config_entries=SimpleNamespace(
            async_entries=lambda _d: [other_entry, target_entry],
            async_update_entry=MagicMock(),
        ),
    )
    res_mac = await async_ensure_entry_mac(hass_mac, target_entry)  # type: ignore[arg-type]
    assert res_mac == "e8:51:77:aa:bb:cc"
    assert hass_mac.config_entries.async_update_entry.call_args.kwargs["unique_id"] is None

    # register_clock_sync_hooks error handling inside _async_sync_tv_clock
    client = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    client.connected = True
    client.state = "on"
    client.async_sync_clock = AsyncMock(side_effect=RuntimeError("clock fail"))
    entry_clk = SimpleNamespace(entry_id="e1", async_on_unload=MagicMock())
    scheduled_cb = None

    def _track(_hass, cb, _interval):
        nonlocal scheduled_cb
        scheduled_cb = cb
        return lambda: None

    register_clock_sync_hooks(MagicMock(), entry_clk, client, track_time_interval=_track)  # type: ignore[arg-type]
    assert scheduled_cb is not None
    await scheduled_cb(None)

    # register_device_info_enrichment branches
    dev_cbs: list = []
    client.register_device_info_callback(lambda d: dev_cbs.append(d))
    enrich_entry = SimpleNamespace(
        entry_id="e_enr",
        data={},
        options={},
        async_on_unload=MagicMock(),
    )
    register_device_info_enrichment(MagicMock(), enrich_entry, client)  # type: ignore[arg-type]
    cb = client._callbacks["device_info"][-1]

    # 1. dev_reg without async_get_device_by_identifier -> fallback to async_get_device returning None
    hass_enr = SimpleNamespace(config_entries=SimpleNamespace(async_update_entry=MagicMock()))
    enrich_entry2 = SimpleNamespace(entry_id="e_enr2", data={}, options={}, async_on_unload=MagicMock())
    register_device_info_enrichment(hass_enr, enrich_entry2, client)  # type: ignore[arg-type]
    cb2 = client._callbacks["device_info"][-1]

    dev_reg_no_by_id = SimpleNamespace(async_get_device=MagicMock(return_value=None))
    with patch("custom_components.vidaa.lifecycle.dr.async_get", return_value=dev_reg_no_by_id):
        cb2({})
    dev_reg_no_by_id.async_get_device.assert_called_once()

    # 2. device.connections as set + dual-MAC enrichment + single-MAC variants + exception
    device = SimpleNamespace(
        id="dev1",
        model="Old",
        manufacturer="Hisense",
        sw_version="1.0",
        connections=set(),
    )
    dev_reg_full = SimpleNamespace(
        async_get_device_by_identifier=MagicMock(return_value=device),
        async_update_device=MagicMock(),
    )
    client.model_name = "NewModel"
    client.firmware_version = "2.0"
    client.mac_wifi = "e8:51:77:aa:bb:cc"
    client.mac_ethernet = "e8:51:77:aa:bb:dd"

    with patch("custom_components.vidaa.lifecycle.dr.async_get", return_value=dev_reg_full):
        cb2({})
    dev_reg_full.async_update_device.assert_called_once()
    assert CONF_MAC_ADDRESS in hass_enr.config_entries.async_update_entry.call_args.kwargs["data"]

    # primary == mac_ethernet -> secondary == mac_wifi
    enrich_entry2.data = {CONF_MAC_ADDRESS: "e8:51:77:aa:bb:dd"}
    with patch("custom_components.vidaa.lifecycle.dr.async_get", return_value=dev_reg_full):
        cb2({})
    assert (
        hass_enr.config_entries.async_update_entry.call_args.kwargs["data"][CONF_SECONDARY_MAC_ADDRESS]
        == "e8:51:77:aa:bb:cc"
    )

    # single mac_ethernet differing from primary
    client.mac_wifi = None
    client.mac_ethernet = "e8:51:77:aa:bb:ee"
    with patch("custom_components.vidaa.lifecycle.dr.async_get", return_value=dev_reg_full):
        cb2({})
    assert (
        hass_enr.config_entries.async_update_entry.call_args.kwargs["data"][CONF_SECONDARY_MAC_ADDRESS]
        == "e8:51:77:aa:bb:ee"
    )

    # single mac_wifi differing from primary
    client.mac_ethernet = None
    client.mac_wifi = "e8:51:77:aa:bb:ff"
    with patch("custom_components.vidaa.lifecycle.dr.async_get", return_value=dev_reg_full):
        cb2({})
    assert (
        hass_enr.config_entries.async_update_entry.call_args.kwargs["data"][CONF_SECONDARY_MAC_ADDRESS]
        == "e8:51:77:aa:bb:ff"
    )

    # Exception caught cleanly
    with patch("custom_components.vidaa.lifecycle.dr.async_get", side_effect=RuntimeError("dr boom")):
        cb({})


@pytest.mark.anyio
async def test_wake_clock_sync_task_cancelled_on_unload() -> None:
    """Wake clock-sync background tasks spawned by lifecycle_hooks are cancelled on entry unload."""
    client = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    client.connected = True
    client.state = "off"
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def _slow_sync(_timeout: float = 2.0) -> int | None:
        started.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise
        return None

    client.async_sync_clock = _slow_sync  # type: ignore[method-assign]
    unload_cbs: list = []
    entry = SimpleNamespace(entry_id="e_wake", async_on_unload=lambda cb: unload_cbs.append(cb))
    hass = SimpleNamespace(async_create_background_task=lambda coro, _name=None: asyncio.create_task(coro))

    register_clock_sync_hooks(hass, entry, client, track_time_interval=lambda *_a: lambda: None)  # type: ignore[arg-type]
    client.state = "on"
    client._dispatch("state", {"state": "on"})
    await started.wait()

    for cb in unload_cbs:
        cb()
    await asyncio.sleep(0)
    assert cancelled.is_set()
    await client.async_disconnect()


@pytest.mark.anyio
async def test_media_player_initial_state_task_cancelled_on_removal() -> None:
    """Media player initial-state background tasks are cancelled when entity is removed."""
    from custom_components.vidaa.media_player import VidaaMediaPlayer

    client = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    started = asyncio.Event()
    cancelled = asyncio.Event()

    async def _slow_query() -> None:
        started.set()
        try:
            await asyncio.sleep(10)
        except asyncio.CancelledError:
            cancelled.set()
            raise

    client.async_query_initial_state = _slow_query  # type: ignore[method-assign]
    entry = SimpleNamespace(
        entry_id="e_mp",
        title="TV",
        data={"ip_address": "192.168.1.100"},
        options={},
        runtime_data=SimpleNamespace(artwork_tracker=None, turn_on=None),
    )
    player = VidaaMediaPlayer(client=client, entry=entry)  # type: ignore[arg-type]
    player.hass = SimpleNamespace(
        async_create_background_task=lambda coro, _name=None: asyncio.create_task(coro),
    )  # type: ignore[assignment]
    player.schedule_update_ha_state = MagicMock()  # type: ignore[method-assign]

    player._apply_state_payload(
        {
            "statetype": "sourceswitch",
            "is_on": True,
            "source": "HDMI 1",
            "app_id": None,
            "connected_device": None,
            "channel_name": None,
            "channel_num": None,
        }
    )
    await started.wait()
    await player.async_will_remove_from_hass()
    assert cancelled.is_set()
    await client.async_disconnect()
