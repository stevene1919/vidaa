"""Tests for static-session PIN pairing and challenge probing."""

from __future__ import annotations

import json
from unittest.mock import AsyncMock, MagicMock

import pytest
from homeassistant.core import HomeAssistant

from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.protocol.pairing import (
    PairingStatusError,
    async_submit_pin_code,
)

PROBE_PATH = "custom_components.vidaa.config_flow.async_probe_pairing_challenge"


# ---------------------------------------------------------------------------
def _static_client() -> VidaaClient:
    """A static-session (legacy) client with its topic paths defined."""
    client = VidaaClient(ip="192.168.1.100", auth_profile="legacy")
    client.client_id = "hisenseservice"
    client.username = "hisenseservice"
    client.password = "multimqttservice"
    client.update_topic_paths()
    return client


def _hass() -> MagicMock:
    hass = MagicMock(spec=HomeAssistant)
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.data = {}
    return hass


def _flow(hass: MagicMock, *, profile: str = "legacy") -> VidaaConfigFlow:
    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {}
    flow.ip_address = "192.168.1.100"
    flow.mac_address = "e8:51:77:aa:bb:cc"
    flow.auth_profile = profile
    flow.async_set_unique_id = AsyncMock(return_value=None)
    flow._abort_if_unique_id_configured = MagicMock()
    return flow


@pytest.fixture
def no_network_start_auth(monkeypatch):
    """Keep the flow's client construction offline."""
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_start_auth",
        AsyncMock(return_value=None),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.get_device_fingerprint",
        MagicMock(return_value={}),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_get_device_fingerprint",
        AsyncMock(return_value={}),
    )
    monkeypatch.setattr(
        "custom_components.vidaa.protocol.upnp.VidaaUpnpClient.async_get_device_fingerprint",
        AsyncMock(return_value={}),
    )


# ---------------------------------------------------------------------------
def _probe_client() -> tuple[VidaaClient, MagicMock]:
    """A static client whose MQTT layer is faked for the pairing probe."""
    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", auth_profile="legacy")
    client.client_id = "hisenseservice"
    client.username = "hisenseservice"
    client.password = "multimqttservice"
    client.update_topic_paths()
    client.mqtt_client = None
    client.connected = True  # skip the ~10s connect-wait loop
    mqtt = MagicMock()
    mqtt.async_publish = AsyncMock()
    mqtt.async_subscribe = AsyncMock(return_value=True)
    client.create_mqtt_client = MagicMock(return_value=mqtt)

    async def fake_open_session(*args, **kwargs):
        client.mqtt_client = mqtt

    client.async_open_pairing_session = AsyncMock(side_effect=fake_open_session)
    return client, mqtt


# ---------------------------------------------------------------------------
@pytest.mark.anyio
async def test_static_pin_submit_publishes_authnum_without_token_wait():
    client = _static_client()
    published: list[tuple[str, object]] = []
    mqtt = MagicMock()

    def fake_publish(topic, payload="", *args, **kwargs):
        published.append((topic, payload))
        if topic.endswith("actions/authenticationcode"):
            client._loop.call_soon_threadsafe(
                client._safe_set_future_result, client._auth_code_future, '{"result":1,"info":""}'
            )
        return (0, 1)

    mqtt.publish.side_effect = fake_publish
    mqtt.async_publish = AsyncMock(side_effect=fake_publish)
    client.mqtt_client = mqtt

    result = await async_submit_pin_code(client, "0656")

    assert result == {}
    assert (f"{client.topics.ui}actions/authenticationcode", '{"authNum": 656}') in published
    assert not any("gettoken" in topic for topic, _ in published)


@pytest.mark.anyio
async def test_dynamic_pin_submit_still_requests_token():
    client = VidaaClient(ip="192.168.1.100", auth_profile="modern")
    client.client_id = "aa$his$BB_vidaacommon_001"
    client.update_topic_paths()
    published: list[tuple[str, object]] = []
    mqtt = MagicMock()

    def fake_publish(topic, payload="", *args, **kwargs):
        published.append((topic, payload))
        if topic.endswith("actions/authenticationcode"):
            client._loop.call_soon_threadsafe(
                client._safe_set_future_result, client._auth_code_future, '{"result":1,"info":""}'
            )
        if topic.endswith("data/gettoken"):
            client._loop.call_soon_threadsafe(
                client._safe_set_future_result,
                client._token_future,
                json.dumps(
                    {
                        "accesstoken": "AT",
                        "accesstoken_time": 1700000000,
                        "accesstoken_duration_day": 7,
                        "refreshtoken": "RT",
                        "refreshtoken_time": 1700000000,
                        "refreshtoken_duration_day": 30,
                    }
                ),
            )
        return (0, 1)

    mqtt.publish.side_effect = fake_publish
    mqtt.async_publish = AsyncMock(side_effect=fake_publish)
    client.mqtt_client = mqtt

    data = await async_submit_pin_code(client, "1234")

    assert data["accesstoken"] == "AT"
    assert client.access_token == "AT"
    assert any("data/gettoken" in topic for topic, _ in published)


@pytest.mark.anyio
async def test_pin_submit_rejects_wrong_code():
    client = _static_client()
    mqtt = MagicMock()

    def fake_publish(topic, payload="", *args, **kwargs):
        if topic.endswith("actions/authenticationcode"):
            client._loop.call_soon_threadsafe(
                client._safe_set_future_result,
                client._auth_code_future,
                '{"result":100,"info":"Wrong authNum!!"}',
            )
        return (0, 1)

    mqtt.publish.side_effect = fake_publish
    mqtt.async_publish = AsyncMock(side_effect=fake_publish)
    client.mqtt_client = mqtt

    with pytest.raises(Exception, match="Incorrect PIN"):
        await async_submit_pin_code(client, "0000")


@pytest.mark.anyio
async def test_pin_submit_raises_pairing_status_on_busy():
    client = _static_client()
    mqtt = MagicMock()

    def fake_publish(topic, payload="", *args, **kwargs):
        if topic.endswith("actions/authenticationcode"):
            client._loop.call_soon_threadsafe(client._safe_set_future_result, client._pairing_event_future, "busy")
        return (0, 1)

    mqtt.publish.side_effect = fake_publish
    mqtt.async_publish = AsyncMock(side_effect=fake_publish)
    client.mqtt_client = mqtt

    with pytest.raises(PairingStatusError) as exc:
        await async_submit_pin_code(client, "1234")
    assert exc.value.status == "busy"


# ---------------------------------------------------------------------------
@pytest.mark.anyio
async def test_static_session_challenge_shows_pin_form(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(return_value=True))

    result = await flow._async_init_client_and_auth()

    assert result["type"] == "form"
    assert result["step_id"] == "auth"


@pytest.mark.anyio
async def test_static_session_without_challenge_skips_pin_form(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(return_value=False))

    result = await flow._async_init_client_and_auth()

    assert result["type"] == "create_entry"


@pytest.mark.anyio
async def test_static_probe_busy_shows_retryable_error(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(side_effect=PairingStatusError("busy")))

    result = await flow._async_init_client_and_auth()

    assert result["type"] == "form"
    assert result["step_id"] == "auth"
    assert result["errors"]["base"] == "invalid_auth"


@pytest.mark.anyio
async def test_static_pin_submit_completes_flow(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(return_value=True))
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_submit_pin",
        AsyncMock(return_value={}),
    )

    shown = await flow._async_init_client_and_auth()
    assert shown["step_id"] == "auth"

    entry = await flow.async_step_auth(user_input={"pin_code": "0656"})
    assert entry["type"] == "create_entry"


@pytest.mark.anyio
async def test_static_pin_submit_close_shows_retryable_error(monkeypatch, no_network_start_auth):
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(return_value=True))
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_submit_pin",
        AsyncMock(side_effect=PairingStatusError("closed")),
    )

    await flow._async_init_client_and_auth()
    result = await flow.async_step_auth(user_input={"pin_code": "0656"})

    assert result["type"] == "form"
    assert result["step_id"] == "auth"
    assert result["errors"]["base"] == "invalid_auth"


@pytest.mark.anyio
async def test_static_pin_submit_failure_after_pin_is_not_invalid_auth(monkeypatch, no_network_start_auth):
    """F9-leg6: an error AFTER a successful PIN must not surface as invalid_auth."""
    hass = _hass()
    flow = _flow(hass)
    monkeypatch.setattr(PROBE_PATH, AsyncMock(return_value=True))
    monkeypatch.setattr(
        "custom_components.vidaa.client.VidaaClient.async_submit_pin",
        AsyncMock(return_value={}),
    )

    async def boom():
        raise RuntimeError("discovery exploded")

    monkeypatch.setattr(flow, "_async_discover_device_name", boom)

    await flow._async_init_client_and_auth()
    with pytest.raises(RuntimeError, match="discovery exploded"):
        await flow.async_step_auth(user_input={"pin_code": "0656"})
