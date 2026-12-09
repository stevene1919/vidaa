"""Authentication and PIN-pairing handshake protocol for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import TYPE_CHECKING, Any

from .dispatcher import mask_sensitive_payload
from .pairing_cascade import (
    PairingStatusError,
    async_probe_pairing_challenge,
    async_start_pairing_handshake,
)

if TYPE_CHECKING:
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)

# Profiles served by the pre-dynamic, static-credential session. They never
# issue a token: entering the PIN is the whole pairing and the static
# credentials (hisenseservice / multimqttservice) stay in use.
STATIC_AUTH_PROFILES = ("legacy", "static")

__all__ = [
    "STATIC_AUTH_PROFILES",
    "PairingStatusError",
    "_async_execute_pairing_attempt",
    "async_probe_pairing_challenge",
    "async_start_pairing_handshake",
    "async_submit_pin_code",
]


async def _async_execute_pairing_attempt(
    client: VidaaClient, profile: str = "modern", use_new_auth: bool | None = None
) -> None:
    loop = asyncio.get_running_loop()
    client._loop = loop
    await client.async_disconnect()
    await asyncio.sleep(0.2)
    tv_timestamp = await client.upnp.async_get_tv_timestamp(1.5)
    client.derive_pairing_credentials(use_new_auth=use_new_auth, auth_profile=profile, timestamp=tv_timestamp)

    _LOGGER.debug(
        "[%s] Pairing attempt: brand=%s, profile=%s, clock_source=%s",
        client.ip,
        getattr(client, "brand", "his"),
        profile,
        "device" if tv_timestamp is not None else "local",
    )

    # Raises the CONNACK rejection immediately so the profile cascade can fall back.
    await client.async_open_pairing_session(client.client_id, client.username, client.password, timeout=10.0)
    client._auth_future = loop.create_future()
    client._connect_ack_future = loop.create_future()
    try:
        await client.async_subscribe(
            [
                (f"{client.topics.ui}actions/vidaa_app_connect", 0),
                (f"{client.topics.mobile}#", 0),
                (f"{client.topics.mobile}ui_service/data/authentication", 0),
                (f"{client.topics.mobile}ui_service/data/authenticationcode", 0),
                (f"{client.topics.mobile}ui_service/data/vidaa_app_connect", 0),
                (f"{client.topics.mobile}platform_service/data/tokenissuance", 0),
            ]
        )

        await asyncio.sleep(0.5)

        for attempt in range(3):
            await client.async_publish(
                f"{client.topics.ui}actions/vidaa_app_connect",
                '{"app_version":2,"connect_result":0,"device_type":"Mobile App"}',
            )
            try:
                await asyncio.wait_for(asyncio.shield(client._auth_future), timeout=4.0)
                break
            except TimeoutError:
                if client._connect_ack_future.done():
                    # The TV accepted the request but never announced a PIN dialog.
                    # Some firmware does this even with a PIN on screen; the ACK is
                    # weaker evidence than the authentication push but is all we get.
                    _LOGGER.info("[%s] TV acknowledged vidaa_app_connect but sent no PIN notification", client.ip)
                    break
                if attempt < 2 and not client._auth_future.done():
                    _LOGGER.debug(
                        "[%s] No response to vidaa_app_connect on attempt %d, retrying...", client.ip, attempt + 1
                    )
                    await asyncio.sleep(0.5)
                else:
                    await client.async_disconnect()
                    raise Exception("TV authentication request timed out (TV did not show PIN)")
    finally:
        client._auth_future = None
        client._connect_ack_future = None


async def async_submit_pin_code(client: VidaaClient, pin_code: str) -> dict[str, Any]:
    """Submits the PIN code entered by the user and retrieves token pair from TV."""
    if not client.mqtt_client:
        raise Exception("MQTT client not initialized")

    try:
        auth_num = int(str(pin_code).strip())
    except (ValueError, TypeError) as err:
        raise ValueError("PIN code must be numeric") from err

    loop = asyncio.get_running_loop()
    client._loop = loop
    is_static = getattr(client, "auth_profile", "auto") in STATIC_AUTH_PROFILES
    client._auth_code_future = loop.create_future()
    client._pairing_event_future = loop.create_future()
    # Register token listener before sending PIN so firmwares that push
    # tokenissuance immediately on PIN acceptance are captured.
    client._token_future = None if is_static else loop.create_future()

    try:
        try:
            published = await client.async_publish(
                f"{client.topics.ui}actions/authenticationcode",
                json.dumps({"authNum": auth_num}),
            )
            if not published:
                raise Exception("Failed to send PIN to TV (MQTT connection closed)")

            # Wait for the PIN result, but unblock early if the TV closes the dialog
            # or reports the remote slot busy instead of answering.
            done, _pending = await asyncio.wait(
                {client._auth_code_future, client._pairing_event_future},
                timeout=15,
                return_when=asyncio.FIRST_COMPLETED,
            )
            if client._pairing_event_future in done:
                raise PairingStatusError(client._pairing_event_future.result())
            if client._auth_code_future not in done:
                raise Exception("Timeout waiting for PIN validation")
            payload_str = client._auth_code_future.result()
            _LOGGER.debug("[%s] Received PIN response payload: %s", client.ip, mask_sensitive_payload(payload_str))
            payload = json.loads(payload_str)
            if payload.get("result") != 1:
                _LOGGER.warning(
                    "[%s] PIN validation rejected with payload: %s",
                    client.ip,
                    mask_sensitive_payload(payload_str),
                )
                raise Exception(f"Incorrect PIN code (TV response: {mask_sensitive_payload(payload_str)})")
        finally:
            client._auth_code_future = None
            client._pairing_event_future = None

        if is_static:
            # Pre-dynamic (static) firmware puts no token behind the PIN: accepting
            # the code IS the pairing, and the static credentials stay in use.
            _LOGGER.info("[%s] PIN accepted on static session; no token exchange needed", client.ip)
            return {}

        token_future = client._token_future
        if token_future is None:
            token_future = loop.create_future()
            client._token_future = token_future
        if not token_future.done():
            await client.async_publish(f"{client.topics.platform}data/gettoken", '{"refreshtoken": ""}')
        await client.async_publish(f"{client.topics.ui}actions/authenticationcodeclose")

        try:
            token_payload_str = await asyncio.wait_for(token_future, timeout=15)
            token_data = json.loads(token_payload_str)
            access_token = str(token_data.get("accesstoken") or "")
            if not access_token:
                raise Exception("TV returned empty access token")

            now_tv = int(time.time()) + int(getattr(client, "clock_offset", 0) or 0)
            client.access_token = access_token
            client.access_token_time = int(token_data.get("accesstoken_time") or now_tv)
            client.access_token_duration = int(token_data.get("accesstoken_duration_day") or 30)
            client.refresh_token = str(token_data.get("refreshtoken") or "")
            client.refresh_token_time = int(token_data.get("refreshtoken_time") or now_tv)
            client.refresh_token_duration = int(token_data.get("refreshtoken_duration_day") or 30)

            _LOGGER.info(
                "[%s] Pairing successful! Received access_token (valid %d days) and refresh_token (valid %d days)",
                client.ip,
                client.access_token_duration,
                client.refresh_token_duration,
            )
            return dict(token_data)
        except TimeoutError:
            raise Exception("Timeout waiting for token issuance from TV")
    finally:
        client._token_future = None
