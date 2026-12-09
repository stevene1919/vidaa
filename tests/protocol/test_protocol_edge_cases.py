"""Silver coverage tests for tv/fingerprint.py, protocol/pairing.py, protocol/upnp.py, and protocol/discovery.py."""

from __future__ import annotations

import io
import urllib.error
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.protocol.pairing import (
    _async_execute_pairing_attempt,
    async_probe_pairing_challenge,
    async_start_pairing_handshake,
    async_submit_pin_code,
)
from custom_components.vidaa.tv.fingerprint import (
    probe_upnp_services,
    query_mdns_fingerprint,
)


def test_tv_fingerprint_upnp_and_mdns_coverage() -> None:
    """Cover probe_upnp_services (verbose, HTTP 200/404/500/error) and query_mdns_fingerprint."""
    with patch("urllib.request.urlopen", side_effect=OSError("unreachable")):
        empty_res = probe_upnp_services("192.168.1.100", verbose=True)
    assert empty_res["active_port"] is None

    def _make_resp(body: str, status: int = 200):
        cm = MagicMock()
        resp = MagicMock()
        resp.status = status
        resp.read.return_value = body.encode("utf-8")
        cm.__enter__.return_value = resp
        cm.__exit__.return_value = False
        return cm

    # Success on port 38400 + all 4 SOAP actions 200 OK
    ok_responses = [
        _make_resp("<root><device><friendlyName>Bedroom TV</friendlyName></device></root>"),
        _make_resp("<CurrentVolume>25</CurrentVolume>"),
        _make_resp("<CurrentMute>1</CurrentMute>"),
        _make_resp(
            "<CurrentTransportState>PLAYING</CurrentTransportState><CurrentTransportStatus>OK</CurrentTransportStatus>"
        ),
        _make_resp("<Response>OK</Response>"),
    ]
    with patch("urllib.request.urlopen", side_effect=ok_responses):
        ok_res = probe_upnp_services("192.168.1.100", verbose=True)
    assert ok_res["active_port"] == 38400
    assert ok_res["lan_control_status"] == 200

    # SOAP failures: HTTPError 404, HTTPError 500, and generic RuntimeError
    http_404 = urllib.error.HTTPError("http://192.168.1.100:38400", 404, "Not Found", {}, io.BytesIO(b"nope"))
    http_500 = urllib.error.HTTPError("http://192.168.1.100:38400", 500, "Server Err", {}, io.BytesIO(b"err"))
    err_responses = [
        _make_resp("<root><device><friendlyName>Bedroom TV</friendlyName></device></root>"),
        http_500,
        RuntimeError("net reset"),
        http_404,
        urllib.error.HTTPError("http://192.168.1.100:38400", 404, "Not Found", {}, io.BytesIO(b"lan404")),
    ]
    with patch("urllib.request.urlopen", side_effect=err_responses):
        err_res = probe_upnp_services("192.168.1.100", verbose=True)
    assert err_res["lan_control_status"] == 404

    # query_mdns_fingerprint update_service / remove_service & exception path
    def _fake_browser(_zc, _types, listener):
        listener.update_service(_zc, "_airplay._tcp.local.", "TV")
        listener.remove_service(_zc, "_airplay._tcp.local.", "TV")
        return MagicMock()

    with (
        patch("zeroconf.ServiceBrowser", side_effect=_fake_browser),
        patch("custom_components.vidaa.tv.fingerprint.time.sleep"),
    ):
        mdns_ok = query_mdns_fingerprint("192.168.1.100", zc=MagicMock())
    assert mdns_ok["model_code"] is None

    with patch("zeroconf.ServiceBrowser", side_effect=RuntimeError("zc fail")):
        mdns_err = query_mdns_fingerprint("192.168.1.100", zc=MagicMock())
    assert mdns_err["manufacturer"] is None


@pytest.mark.anyio
async def test_protocol_pairing_coverage() -> None:
    """Cover protocol/pairing.py remaining cascade, timeout, and PIN submission branches."""
    client = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    client.async_disconnect = AsyncMock()
    client.async_subscribe = AsyncMock()
    client.async_publish = AsyncMock(return_value=True)

    # async_probe_pairing_challenge resets pre-resolved _auth_future
    async def _open_pre_resolved(*_args, **_kwargs):
        if client._auth_future and not client._auth_future.done():
            client._auth_future.set_result("stale")

    client.async_open_pairing_session = AsyncMock(side_effect=_open_pre_resolved)
    with patch("custom_components.vidaa.protocol.pairing.asyncio.sleep", AsyncMock()):
        assert await async_probe_pairing_challenge(client, timeout=0.05) is False

    # async_start_pairing_handshake explicit middle & remotenow profiles
    client._async_start_auth_internal = AsyncMock()
    client.auth_profile = "middle"
    await async_start_pairing_handshake(client)
    client._async_start_auth_internal.assert_awaited_with(profile="middle")

    client.auth_profile = "remotenow"
    await async_start_pairing_handshake(client)
    client._async_start_auth_internal.assert_awaited_with(profile="remotenow")

    # auto profile fingerprint brand + transport_protocol branches (3290, 3100, 2500, exception)
    for proto, expected_first in (("3290", "modern"), ("3100", "middle"), ("2500", "remotenow")):
        c = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc", auth_profile="auto", brand="his")
        c.async_get_device_fingerprint = AsyncMock(return_value={"brand": "toshiba", "transport_protocol": proto})
        c._async_start_auth_internal = AsyncMock()
        await async_start_pairing_handshake(c)
        assert c.brand == "tos"
        assert c.auth_profile == expected_first

    c_fp_err = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc", auth_profile="auto", brand="his")
    c_fp_err.async_get_device_fingerprint = AsyncMock(side_effect=RuntimeError("fp fail"))
    c_fp_err._async_start_auth_internal = AsyncMock(side_effect=OSError("network down"))
    with pytest.raises(OSError, match="network down"):
        await async_start_pairing_handshake(c_fp_err)

    # OEM brand probe breaks inner loop on non-auth error
    c_oem = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc", auth_profile="auto", brand="his")
    c_oem.async_get_device_fingerprint = AsyncMock(return_value={})
    c_oem._async_start_auth_internal = AsyncMock(
        side_effect=[
            Exception("code 5"),
            Exception("code 5"),
            Exception("code 5"),
            ConnectionResetError("socket drop"),
            ConnectionResetError("socket drop"),
            ConnectionResetError("socket drop"),
            ConnectionResetError("socket drop"),
            ConnectionResetError("socket drop"),
            ConnectionResetError("socket drop"),
        ]
    )
    with pytest.raises(Exception, match="pairing brand=his"):
        await async_start_pairing_handshake(c_oem)

    # _async_execute_pairing_attempt: immediate success & 3-timeout failure
    c_exec = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    c_exec.async_disconnect = AsyncMock()
    c_exec.upnp.async_get_tv_timestamp = AsyncMock(return_value=1700000000)
    c_exec.derive_pairing_credentials = MagicMock()
    c_exec.async_open_pairing_session = AsyncMock()
    c_exec.async_subscribe = AsyncMock()
    c_exec.async_publish = AsyncMock()

    async def _fast_wait_ok(coro, timeout=None):
        if hasattr(coro, "close"):
            coro.close()
        return ""

    with (
        patch("custom_components.vidaa.protocol.pairing.asyncio.sleep", AsyncMock()),
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait_for", side_effect=_fast_wait_ok),
    ):
        await _async_execute_pairing_attempt(c_exec, profile="modern")

    async def _fast_wait_timeout(coro, timeout=None):
        if hasattr(coro, "close"):
            coro.close()
        raise TimeoutError()

    with (
        patch("custom_components.vidaa.protocol.pairing.asyncio.sleep", AsyncMock()),
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait_for", side_effect=_fast_wait_timeout),
        pytest.raises(Exception, match="TV did not show PIN"),
    ):
        await _async_execute_pairing_attempt(c_exec, profile="modern")

    # async_submit_pin_code error paths
    c_pin = VidaaClient("192.168.1.100", "e8:51:77:aa:bb:cc")
    c_pin.mqtt_client = None
    with pytest.raises(Exception, match="MQTT client not initialized"):
        await async_submit_pin_code(c_pin, "1234")

    c_pin.mqtt_client = MagicMock()
    c_pin.async_publish = AsyncMock(return_value=True)
    with (
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait", AsyncMock(return_value=(set(), set()))),
        pytest.raises(Exception, match="Timeout waiting for PIN validation"),
    ):
        await async_submit_pin_code(c_pin, "1234")

    async def _pin_ok_wait(fs, **_kw):
        for f in fs:
            if f is c_pin._auth_code_future:
                f.set_result('{"result": 1}')
                return ({f}, set())
        return (set(), set())

    async def _token_empty_wait_for(fut, timeout=None):
        return '{"accesstoken": ""}'

    with (
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait", side_effect=_pin_ok_wait),
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait_for", side_effect=_token_empty_wait_for),
        pytest.raises(Exception, match="empty access token"),
    ):
        await async_submit_pin_code(c_pin, "1234")

    with (
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait", side_effect=_pin_ok_wait),
        patch("custom_components.vidaa.protocol.pairing.asyncio.wait_for", AsyncMock(side_effect=TimeoutError())),
        pytest.raises(Exception, match="Timeout waiting for token issuance"),
    ):
        await async_submit_pin_code(c_pin, "1234")
