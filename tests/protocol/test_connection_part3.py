"""Coverage tests for protocol/connection.py, mqtt_session.py, auth_lifecycle.py, and dispatcher.py."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.protocol.dispatcher import (
    dispatch_incoming_mqtt_message,
    mask_sensitive_payload,
)
from tests.protocol.test_connection import (
    _make_client,
)


@pytest.mark.anyio
async def test_auth_lifecycle_and_dispatcher_branches() -> None:
    """Cover TokenLifecycleManager and dispatcher edge branches."""
    client = _make_client("modern")
    mgr = client._token_manager

    # _spawn_task fallback without client._spawn
    bare_client = SimpleNamespace(ip="192.168.1.100")
    bare_mgr = type(mgr)(bare_client)  # type: ignore[arg-type]

    async def _noop():
        return None

    t = bare_mgr._spawn_task(_noop())
    assert t is not None
    await t

    with patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.get_running_loop", side_effect=RuntimeError):
        c = _noop()
        assert bare_mgr._spawn_task(c) is None

    # start_token_watch early return when already active
    mgr.token_watch_task = asyncio.create_task(_noop())
    mgr.start_token_watch()
    await mgr.token_watch_task

    # _token_watch_loop logs and continues on exception
    mgr.token_watch_closed = False
    calls = 0

    async def _raise_then_stop():
        nonlocal calls
        calls += 1
        mgr.token_watch_closed = True
        raise RuntimeError("watch fail")

    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.sleep", AsyncMock()),
        patch.object(mgr, "async_maybe_refresh_while_awake", side_effect=_raise_then_stop),
    ):
        await mgr._token_watch_loop()
    assert calls == 1

    # Sync wrappers inside running loop
    with (
        patch.object(mgr, "async_maybe_refresh_while_awake", AsyncMock()),
        patch.object(mgr, "async_proactive_token_refresh", AsyncMock()),
        patch.object(mgr, "async_handle_auth_rejection", AsyncMock()),
        patch.object(mgr, "async_refresh_token_and_update_creds", AsyncMock()),
    ):
        mgr._token_watch_tick()
        mgr.maybe_refresh_while_awake()
        mgr.proactive_token_refresh()
        mgr.handle_auth_rejection(5)
        mgr.refresh_token_and_update_creds()
        mgr._rejected_retry_fire()
        await asyncio.sleep(0)

    # Sync wrappers outside running loop
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.get_running_loop", side_effect=RuntimeError),
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.run") as mock_run,
        patch.object(mgr, "async_maybe_refresh_while_awake", MagicMock(return_value="C1")),
        patch.object(mgr, "async_proactive_token_refresh", MagicMock(return_value="C2")),
        patch.object(mgr, "async_handle_auth_rejection", MagicMock(return_value="C3")),
        patch.object(client, "async_connect_and_run", MagicMock(return_value="C4")),
    ):
        mgr._token_watch_tick()
        client.refresh_token = None
        mgr._rejected_retry_fire()
    assert mock_run.call_count == 2

    # async_maybe_refresh_while_awake branches
    client.connected = False
    await mgr.async_maybe_refresh_while_awake()

    client.connected = True
    client.is_on = True
    client.refresh_token = "ref_tok"
    client.access_token_time = 100
    client.access_token_duration = 1
    with patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=False):
        await mgr.async_maybe_refresh_while_awake()

    mgr.awake_refresh_failures = 0
    mgr.last_awake_refresh_attempt = 9e9
    with patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=True):
        await mgr.async_maybe_refresh_while_awake()

    mgr.last_awake_refresh_attempt = 0.0
    mgr.last_refresh_attempt = 0.0
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=True),
        patch.object(client, "async_refresh_tokens", AsyncMock(side_effect=RuntimeError("boom"))),
    ):
        await mgr.async_maybe_refresh_while_awake()
    assert mgr.awake_refresh_failures == 1

    # async_proactive_token_refresh exception branch
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=True),
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.sleep", AsyncMock(side_effect=RuntimeError)),
    ):
        await mgr.async_proactive_token_refresh()

    # async_handle_auth_rejection with broker_rejection_failures > 0
    client.async_sync_clock = AsyncMock()
    client.refresh_token = "ref_tok"
    mgr.broker_rejection_failures = 1
    mgr.last_refresh_attempt = 9e9
    client._schedule_rejected_retry = MagicMock()
    with patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=False):
        await mgr.async_handle_auth_rejection(5)
    client._schedule_rejected_retry.assert_called_once()

    # _rejected_retry_runner branches
    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.sleep", AsyncMock()),
        patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=False),
        patch.object(mgr, "async_handle_auth_rejection", AsyncMock()) as mock_rej,
    ):
        await mgr._rejected_retry_runner(0.1)
    mock_rej.assert_awaited_once()

    with (
        patch("custom_components.vidaa.protocol.auth_lifecycle.asyncio.sleep", AsyncMock()),
        patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=True),
        patch.object(client, "async_connect_and_run", AsyncMock(side_effect=RuntimeError("fail"))),
    ):
        await mgr._rejected_retry_runner(0.1)

    # async_refresh_token_and_update_creds fallback to schedule_rejected_retry & exception + expired token
    delattr(client, "_schedule_rejected_retry") if "_schedule_rejected_retry" in client.__dict__ else None
    with (
        patch.object(client, "async_check_and_refresh_token", AsyncMock(return_value=False)),
        patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=False),
        patch.object(mgr, "schedule_rejected_retry") as mock_sched,
    ):
        mgr.last_refresh_connect_rc = None
        mgr.broker_rejection_failures = 0
        await mgr.async_refresh_token_and_update_creds()
    if not hasattr(client, "_schedule_rejected_retry"):
        mock_sched.assert_called_once()

    client._dispatch_auth_failed = MagicMock()
    with (
        patch.object(client, "async_check_and_refresh_token", AsyncMock(side_effect=RuntimeError("crash"))),
        patch("custom_components.vidaa.protocol.auth_lifecycle.is_token_expired", return_value=True),
    ):
        await mgr.async_refresh_token_and_update_creds()
    client._dispatch_auth_failed.assert_called_once()

    # Dispatcher coverage
    assert mask_sensitive_payload("not-json", "/gettoken") == "[payload masked]"
    client._auth_code_future = asyncio.get_running_loop().create_future()
    dispatch_incoming_mqtt_message(client, f"{client.topics.mobile}ui_service/data/authenticationcode", "1234")
    assert client._auth_code_future.result() == "1234"
    client._auth_code_future = None

    client._token_future = asyncio.get_running_loop().create_future()
    dispatch_incoming_mqtt_message(
        client, f"{client.topics.mobile}platform_service/data/tokenissuance", json.dumps({"accesstoken": "x"})
    )
    assert "accesstoken" in client._token_future.result()
    client._token_future = None

    client.state = "off"
    client.current_source = "HDMI 1"
    client._dispatch_state_update = MagicMock()
    client._dispatch_volume_update = MagicMock()
    client._dispatch_hotel_mode_update = MagicMock()
    client._dispatch_picture_update = MagicMock()
    client._dispatch_sound_update = MagicMock()
    dispatch_incoming_mqtt_message(
        client, f"{client.topics.broadcast}platform_service/actions/volumechange", '{"volume_value": 10}'
    )
    dispatch_incoming_mqtt_message(client, f"{client.topics.broadcast}platform_service/actions/tvwake", "")
    dispatch_incoming_mqtt_message(client, f"{client.topics.broadcast}ui_service/data/hotelmodechange", "true")
    dispatch_incoming_mqtt_message(client, f"{client.topics.mobile}platform_service/data/picturesetting", "[]")
    dispatch_incoming_mqtt_message(client, f"{client.topics.mobile}platform_service/data/soundsetting", "[]")
    client._dispatch_hotel_mode_update.assert_called_with(True)
    client._dispatch_picture_update.assert_called_with([])
    client._dispatch_sound_update.assert_called_with([])

    # Invalid JSON paths on all topic handlers
    for suffix in (
        f"{client.topics.broadcast}ui_service/state",
        f"{client.topics.broadcast}ui_service/volume",
        f"{client.topics.broadcast}ui_service/data/hotelmodechange",
        f"{client.topics.mobile}ui_service/data/sourcelist",
        f"{client.topics.mobile}ui_service/data/applist",
        f"{client.topics.mobile}platform_service/data/picturesetting",
        f"{client.topics.mobile}platform_service/data/soundsetting",
        f"{client.topics.mobile}platform_service/data/getdeviceinfo",
    ):
        dispatch_incoming_mqtt_message(client, suffix, "{bad-json")


@pytest.mark.anyio
async def test_publish_subscribe_propagate_cancellation_and_reconnect_cancels_query() -> None:
    """async_publish/async_subscribe propagate CancelledError and _handle_connected cancels stale _query_task."""
    client = _make_client("modern")
    adapter = MagicMock()
    adapter.closed = False

    async def _cancelled(*_args, **_kwargs):
        raise asyncio.CancelledError

    adapter.async_publish = _cancelled
    adapter.async_subscribe = _cancelled
    client.mqtt_client = adapter

    with pytest.raises(asyncio.CancelledError):
        await client.async_publish("t", "p")
    with pytest.raises(asyncio.CancelledError):
        await client.async_subscribe("t")

    client.mqtt_client = None
    old_query = asyncio.create_task(asyncio.sleep(100))
    client._query_task = old_query
    with (
        patch.object(client, "async_sync_clock", AsyncMock(return_value=0)),
        patch.object(client, "async_query_initial_state", AsyncMock()),
        patch.object(client._token_manager, "async_proactive_token_refresh", AsyncMock()),
    ):
        client._handle_connected(MagicMock(), standard=True)
        await asyncio.sleep(0)
        assert old_query.cancelled()
        await client.async_disconnect()
