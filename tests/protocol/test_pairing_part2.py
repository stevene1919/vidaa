"""Tests for static-session PIN pairing and challenge probing."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import DOMAIN
from custom_components.vidaa.protocol.pairing import (
    PairingStatusError,
    async_probe_pairing_challenge,
    async_submit_pin_code,
)
from tests.protocol.test_pairing import (
    PROBE_PATH,
    _flow,
    _hass,
    _probe_client,
    _static_client,  # noqa: F401
)


@pytest.fixture
def no_network_start_auth(monkeypatch):
    """Stub out network calls in async_start_auth and UPnP fingerprinting."""
    monkeypatch.setattr("custom_components.vidaa.client.VidaaClient.async_start_auth", AsyncMock(return_value=None))
    monkeypatch.setattr("custom_components.vidaa.client.VidaaClient.get_device_fingerprint", MagicMock(return_value={}))
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_get_device_fingerprint", AsyncMock(return_value={})
    )
    monkeypatch.setattr(
        "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint", AsyncMock(return_value={})
    )


@pytest.mark.anyio
async def test_probe_no_challenge_timeout_cleans_up_futures():
    client, _mqtt = _probe_client()

    assert await async_probe_pairing_challenge(client, timeout=0.3) is False
    assert client._auth_future is None, "probe must null _auth_future on timeout"
    assert client._pairing_event_future is None, "probe must null the pairing event future on timeout"


@pytest.mark.anyio
async def test_probe_close_event_cleans_up_futures():
    client, mqtt = _probe_client()

    def fake_publish(topic, payload="", *args, **kwargs):
        if topic.endswith("actions/gettvstate") and client._pairing_event_future is not None:
            client._safe_set_future_result(client._pairing_event_future, "closed")
        return (0, 1)

    mqtt.publish.side_effect = fake_publish
    mqtt.async_publish = AsyncMock(side_effect=fake_publish)

    with pytest.raises(PairingStatusError) as exc:
        await async_probe_pairing_challenge(client, timeout=1.0)
    assert exc.value.status == "closed"
    assert client._auth_future is None, "probe must null _auth_future when the dialog closes"
    assert client._pairing_event_future is None, "probe must null the pairing event future when the dialog closes"


@pytest.mark.anyio
async def test_probe_challenge_returns_true_and_cleans_up_futures():
    client, mqtt = _probe_client()

    def fake_publish(topic, payload="", *args, **kwargs):
        if topic.endswith("actions/gettvstate") and client._auth_future is not None:
            client._safe_set_future_result(client._auth_future, "")
        return (0, 1)

    mqtt.publish.side_effect = fake_publish
    mqtt.async_publish = AsyncMock(side_effect=fake_publish)

    assert await async_probe_pairing_challenge(client, timeout=1.0) is True
    assert client._auth_future is None, "probe must null _auth_future after a challenge"
    assert client._pairing_event_future is None, "probe must null the pairing event future after a challenge"


# ---------------------------------------------------------------------------
@pytest.mark.anyio
async def test_static_no_challenge_disconnects_probe_client(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(return_value=False))

    disconnected: list[object] = []

    async def fake_disconnect(self):
        disconnected.append(self)

    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_disconnect",
        fake_disconnect,
    )
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.disconnect",
        fake_disconnect,
    )

    result = await flow._async_init_client_and_auth()

    assert result["type"] == "create_entry"
    assert disconnected, "the probe connection must be dropped on the no-challenge path"


# ---------------------------------------------------------------------------
@pytest.mark.anyio
async def test_static_reauth_disconnects_own_entry_before_probe(monkeypatch, no_network_start_auth):
    hass = _hass()
    events: list[str] = []

    own = MagicMock()
    own.ip = "192.168.1.100"
    own.mac = "e8:51:77:aa:bb:cc"
    own.disconnect = MagicMock(side_effect=lambda: events.append("disconnect:own"))
    own.async_disconnect = AsyncMock(side_effect=lambda: events.append("disconnect:own"))
    sibling = MagicMock()
    sibling.ip = "192.168.1.100"  # same IP, different entry
    sibling.mac = "e8:51:77:aa:bb:dd"
    sibling.disconnect = MagicMock(side_effect=lambda: events.append("disconnect:sibling"))
    sibling.async_disconnect = AsyncMock(side_effect=lambda: events.append("disconnect:sibling"))
    hass.data = {DOMAIN: {"entry_1": {"client": own}, "entry_2": {"client": sibling}}}

    flow = _flow(hass, profile="legacy")
    flow._reauth_entry = MagicMock()
    flow._reauth_entry.entry_id = "entry_1"

    async def fake_probe(*_args, **_kwargs):
        events.append("probe")
        return True

    monkeypatch.setattr(PROBE_PATH, fake_probe)

    result = await flow.async_step_reauth_confirm(user_input={})

    assert result["step_id"] == "auth"
    assert "probe" in events, "legacy/static reauth must still probe the pairing challenge"
    assert events.index("disconnect:own") < events.index("probe")
    assert "disconnect:sibling" not in events


# ---------------------------------------------------------------------------
@pytest.mark.anyio
async def test_reauth_probe_failure_shows_cannot_connect(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass, profile="legacy")
    flow._reauth_entry = MagicMock()
    flow._reauth_entry.entry_id = "entry_1"

    async def boom(*_args, **_kwargs):
        raise RuntimeError("create_mqtt_client exploded")

    monkeypatch.setattr(PROBE_PATH, boom)

    result = await flow.async_step_reauth_confirm(user_input={})

    assert result["type"] == "form"
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"]["base"] == "cannot_connect"


@pytest.mark.anyio
async def test_dynamic_pin_submit_captures_early_tokenissuance_before_gettoken():
    """TVs that push tokenissuance immediately on PIN acceptance must resolve without gettoken."""
    from custom_components.vidaa.protocol.dispatcher import dispatch_incoming_mqtt_message

    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", auth_profile="modern")
    client.client_id = "e8:51:77:aa:bb:cc$his$test"
    client.update_topic_paths()

    published: list[str] = []
    mqtt = MagicMock()
    mqtt.closed = False

    def _fake_publish(topic, payload=None):
        published.append(topic)
        if topic == f"{client.topics.ui}actions/authenticationcode":
            dispatch_incoming_mqtt_message(
                client,
                f"{client.topics.mobile}ui_service/data/authenticationcode",
                '{"result": 1}',
            )
            dispatch_incoming_mqtt_message(
                client,
                f"{client.topics.mobile}platform_service/data/tokenissuance",
                json.dumps(
                    {
                        "accesstoken": "early_access",
                        "refreshtoken": "early_refresh",
                        "accesstoken_duration_day": 2,
                        "refreshtoken_duration_day": 30,
                    }
                ),
            )
        return (0, 1)

    mqtt.async_publish = AsyncMock(side_effect=_fake_publish)
    client.mqtt_client = mqtt

    token_data = await async_submit_pin_code(client, "1234")

    assert token_data["accesstoken"] == "early_access"
    assert client.access_token == "early_access"
    assert client.refresh_token == "early_refresh"
    assert f"{client.topics.ui}actions/authenticationcodeclose" in published
    assert f"{client.topics.platform}data/gettoken" not in published
    assert client._token_future is None


@pytest.mark.anyio
async def test_dynamic_pin_submit_clears_token_future_on_pin_rejection():
    """Rejected PIN must clean up _token_future."""
    from custom_components.vidaa.protocol.dispatcher import dispatch_incoming_mqtt_message

    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", auth_profile="modern")
    client.client_id = "e8:51:77:aa:bb:cc$his$test"
    client.update_topic_paths()

    mqtt = MagicMock()
    mqtt.closed = False

    def _fake_publish(topic, payload=None):
        if topic == f"{client.topics.ui}actions/authenticationcode":
            dispatch_incoming_mqtt_message(
                client,
                f"{client.topics.mobile}ui_service/data/authenticationcode",
                '{"result": 0}',
            )
        return (0, 1)

    mqtt.async_publish = AsyncMock(side_effect=_fake_publish)
    client.mqtt_client = mqtt

    with pytest.raises(Exception, match="Incorrect PIN code"):
        await async_submit_pin_code(client, "9999")

    assert client._token_future is None


@pytest.mark.anyio
async def test_execute_pairing_attempt_clears_futures_on_timeout(monkeypatch):
    """_async_execute_pairing_attempt clears _auth_future and _connect_ack_future on timeout."""
    from custom_components.vidaa.protocol.pairing import _async_execute_pairing_attempt

    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", auth_profile="modern")
    client.async_disconnect = AsyncMock()
    client.upnp.async_get_tv_timestamp = AsyncMock(return_value=1700000000)
    client.async_open_pairing_session = AsyncMock()
    client.async_subscribe = AsyncMock(return_value=True)
    client.async_publish = AsyncMock(return_value=True)

    monkeypatch.setattr("custom_components.vidaa.protocol.pairing.asyncio.sleep", AsyncMock())
    monkeypatch.setattr(
        "custom_components.vidaa.protocol.pairing.asyncio.wait_for", AsyncMock(side_effect=TimeoutError)
    )
    with pytest.raises(Exception, match="timed out"):
        await _async_execute_pairing_attempt(client, profile="modern")

    assert client._auth_future is None
    assert client._connect_ack_future is None
