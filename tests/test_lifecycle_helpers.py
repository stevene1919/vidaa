"""Silver coverage tests for tv/tokens.py, flow/helpers.py, and lifecycle.py."""

from __future__ import annotations

import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import (
    CONF_SECONDARY_MAC_ADDRESS,
)
from custom_components.vidaa.flow.helpers import (
    UploadedCertProcessingError,
    async_disconnect_existing_client,
    async_discover_device_details,
    async_process_uploaded_cert_file,
    async_resolve_mac,
    collect_client_auth_data,
    unwrap_section_data,
)
from custom_components.vidaa.tv.tokens import (
    _get_is_token_expired_fn,
    _get_perform_token_refresh_fn,
    _get_tv_timestamp_fn,
    _run_sync,
)


@pytest.mark.anyio
async def test_tv_tokens_coverage() -> None:
    """Cover tv/tokens.py helper fallbacks, delegator properties, and shims."""
    with patch.dict(
        sys.modules, {"custom_components.vidaa.client": None, "custom_components.hisense_vidaa.client": None}
    ):
        assert callable(_get_perform_token_refresh_fn())
        assert callable(_get_is_token_expired_fn())
        assert callable(_get_tv_timestamp_fn())

    async def _noop() -> None:
        return None

    with pytest.raises(RuntimeError, match="running event loop"):
        _run_sync(_noop())

    client = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc", refresh_token="ref")
    assert client._refresh_lock is client._token_manager.refresh_lock
    client._last_refresh_attempt = 10.0
    assert client._last_refresh_attempt == 10.0
    client._last_awake_refresh_attempt = 20.0
    assert client._last_awake_refresh_attempt == 20.0
    client._last_refresh_connect_rc = 5
    assert client._last_refresh_connect_rc == 5
    client._token_watch_closed = True
    assert client._token_watch_closed is True

    with (
        patch.object(client._token_manager, "_token_watch_tick") as mock_tick,
        patch.object(client._token_manager, "_rejected_retry_fire") as mock_fire,
        patch.object(client._token_manager, "cancel_rejected_retry") as mock_cancel,
    ):
        client._token_watch_tick()
        client._rejected_retry_fire()
        client._cancel_rejected_retry()
    mock_tick.assert_called_once()
    mock_fire.assert_called_once()
    mock_cancel.assert_called_once()

    # async_sync_clock sync & async shims + monkeypatched client.get_tv_timestamp
    client.sync_clock = lambda timeout=2.0: 5
    assert await client.async_sync_clock() == 5

    async def _async_sc(timeout=2.0):
        return -5

    client.sync_clock = _async_sc
    assert await client.async_sync_clock() == -5
    del client.__dict__["sync_clock"]

    client.upnp.async_get_tv_timestamp = AsyncMock(return_value=None)
    import custom_components.vidaa.client as client_mod

    with patch.object(client_mod, "get_tv_timestamp", AsyncMock(return_value=1700000100)):
        offset = await client.async_sync_clock(force=True)
    assert isinstance(offset, int)

    with patch.object(client_mod, "get_tv_timestamp", AsyncMock(side_effect=RuntimeError("boom"))):
        assert await client.async_sync_clock(force=True) is None

    # async_check_and_refresh_token async shim + no refresh_token
    async def _async_chk(**_kw):
        return True

    client.check_and_refresh_token = _async_chk
    assert await client.async_check_and_refresh_token() is True
    del client.__dict__["check_and_refresh_token"]

    client.refresh_token = ""
    assert await client.async_check_and_refresh_token() is False

    # async_refresh_tokens async shim + sync wrapper
    async def _async_ref():
        return True

    client.refresh_tokens = _async_ref
    assert await client.async_refresh_tokens() is True
    del client.__dict__["refresh_tokens"]

    with patch(
        "custom_components.vidaa.tv.tokens._run_sync", side_effect=lambda coro: coro.close() or False
    ) as mock_rs:
        assert client.refresh_tokens() is False
    mock_rs.assert_called_once()


@pytest.mark.anyio
async def test_flow_helpers_coverage() -> None:
    """Cover flow/helpers.py remaining branches."""
    tuple_hass = SimpleNamespace(
        config=SimpleNamespace(path=lambda *_p: "/tmp/certs"),
        async_add_executor_job=lambda _fn: ("c", "k", "his"),
    )
    assert await async_process_uploaded_cert_file(tuple_hass, "f1") == ("c", "k", "his")  # type: ignore[arg-type]

    err_hass = SimpleNamespace(
        config=SimpleNamespace(path=lambda *_p: "/tmp/certs"),
        async_add_executor_job=MagicMock(side_effect=RuntimeError("unexpected")),
    )
    with pytest.raises(UploadedCertProcessingError) as exc_info:
        await async_process_uploaded_cert_file(err_hass, "f1")  # type: ignore[arg-type]
    assert exc_info.value.error_key == "invalid_cert_archive"

    assert unwrap_section_data(None) == {}

    # async_discover_device_details branches
    no_client_details = await async_discover_device_details(MagicMock(), None, "192.168.1.100")
    assert no_client_details["title"] == "Hisense TV (192.168.1.100)"

    fp_client = MagicMock(brand="his")
    fp_client.async_get_device_fingerprint = AsyncMock(
        return_value={
            "friendly_name": "Renderer",
            "mac_wifi": "aa:bb:cc:11:22:33",
            "mac_ethernet": "dd:ee:ff:44:55:66",
            "manufacturer": "UnknownVendor",
            "brand": "zz_unknown",
        }
    )
    with patch("custom_components.vidaa.flow.helpers.async_resolve_mac", AsyncMock(return_value="aa:bb:cc:11:22:33")):
        d1 = await async_discover_device_details(MagicMock(), fp_client, "192.168.1.100")
    assert d1["mac_address"] == "aa:bb:cc:11:22:33" and d1["secondary_mac_address"] == "dd:ee:ff:44:55:66"

    with patch("custom_components.vidaa.flow.helpers.async_resolve_mac", AsyncMock(return_value=None)):
        d2 = await async_discover_device_details(MagicMock(), fp_client, "192.168.1.100")
    assert d2["mac_address"] == "aa:bb:cc:11:22:33"

    fp_client.async_get_device_fingerprint = AsyncMock(
        return_value={"mac_wifi": "aa:bb:cc:11:22:33", "manufacturer": "SmartTV", "brand": "xyz"}
    )
    d3 = await async_discover_device_details(MagicMock(), fp_client, "192.168.1.100")
    assert d3["mac_address"] == "aa:bb:cc:11:22:33" and d3["manufacturer"] == "Hisense"

    # async_disconnect_existing_client with entry_id filter
    c_match = MagicMock(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", async_disconnect=AsyncMock())
    c_skip = MagicMock(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", async_disconnect=AsyncMock())
    hass_disc = SimpleNamespace(
        config_entries=SimpleNamespace(
            async_entries=lambda _d: [
                SimpleNamespace(entry_id="e_other", runtime_data=SimpleNamespace(client=c_skip)),
                SimpleNamespace(entry_id="e_target", runtime_data=SimpleNamespace(client=c_match)),
            ]
        )
    )
    await async_disconnect_existing_client(hass_disc, "192.168.1.100", "e8:51:77:aa:bb:cc", entry_id="e_target")  # type: ignore[arg-type]
    c_match.async_disconnect.assert_awaited_once()
    c_skip.async_disconnect.assert_not_awaited()

    assert await async_resolve_mac(MagicMock(), None) is None

    auth_data = collect_client_auth_data("192.168.1.100", "modern", True, secondary_mac_address="e8:51:77:aa:bb:dd")
    assert auth_data[CONF_SECONDARY_MAC_ADDRESS] == "e8:51:77:aa:bb:dd"
