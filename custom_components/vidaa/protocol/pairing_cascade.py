"""Pairing challenge probe and OEM brand/profile cascade for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ..client import VidaaClient

_LOGGER = logging.getLogger(__name__)


def _pairing_sleep(delay: float) -> object:
    mod = sys.modules.get("custom_components.vidaa.protocol.pairing")
    aio = getattr(mod, "asyncio", asyncio)
    return aio.sleep(delay)


class PairingStatusError(Exception):
    """The TV closed the pairing dialog or reported the remote slot busy.

    Raised while waiting for a pairing reply when the TV pushes
    ``.../ui_service/data/authenticationcodeclose`` (dialog dismissed / code
    expired) or ``.../ui_service/data/authenticationcodetoast`` (the remote
    slot is occupied by another client). ``status`` is ``"closed"`` or
    ``"busy"``.
    """

    def __init__(self, status: str) -> None:
        super().__init__(f"TV pairing dialog {status}")
        self.status = status


async def async_probe_pairing_challenge(client: VidaaClient, timeout: float = 8.0) -> bool:
    """Opens the static session and probes whether the TV demands PIN pairing.

    On the static session ``gettvstate`` is answered by an ``authentication``
    push (empty payload) when the TV does not yet know this client; an
    already-paired client (or pre-dynamic firmware) answers normally instead,
    so this is a harmless no-op for them.

    Returns True when the challenge arrived within ``timeout``, False when the
    TV did not challenge (or could not be reached). Raises
    :class:`PairingStatusError` when the TV reports the dialog closed or the
    remote slot busy.
    """
    loop = asyncio.get_running_loop()
    client._loop = loop
    await client.async_disconnect()
    await _pairing_sleep(0.1)  # type: ignore[misc]

    client._auth_future = loop.create_future()
    client._pairing_event_future = loop.create_future()
    try:
        try:
            await client.async_open_pairing_session(client.client_id, client.username, client.password, timeout=10.0)
        except Exception as err:
            _LOGGER.warning("[%s] Static session could not connect for pairing probe: %s", client.ip, err)
            return False
        if client._auth_future.done():
            client._auth_future = loop.create_future()

        await client.async_subscribe(
            [
                (f"{client.topics.mobile}#", 0),
                (f"{client.topics.mobile}ui_service/data/authentication", 0),
                (f"{client.topics.mobile}ui_service/data/authenticationcode", 0),
                (f"{client.topics.mobile}ui_service/data/authenticationcodeclose", 0),
                (f"{client.topics.mobile}ui_service/data/authenticationcodetoast", 0),
            ]
        )
        await _pairing_sleep(0.3)  # type: ignore[misc]

        deadline = loop.time() + timeout
        next_trigger = 0.0
        while loop.time() < deadline:
            if client._auth_future.done() and not client._auth_future.exception():
                return True
            if client._pairing_event_future.done():
                raise PairingStatusError(client._pairing_event_future.result())
            if loop.time() >= next_trigger:
                await client.async_publish(f"{client.topics.ui}actions/gettvstate", "")
                next_trigger = loop.time() + timeout / 2
            await _pairing_sleep(0.2)  # type: ignore[misc]
        return False
    finally:
        client._auth_future = None
        client._pairing_event_future = None


async def async_start_pairing_handshake(client: VidaaClient) -> None:
    """Initiates pairing handshake cascade across auto/modern/middle/remotenow profiles."""
    if getattr(client, "auth_profile", "auto") in ("legacy", "static"):
        client.client_id = "hisenseservice"
        client.username = "hisenseservice"
        client.password = "multimqttservice"
        client.access_token = "multimqttservice"
        client.update_topic_paths()
        return

    profile = getattr(client, "auth_profile", "auto")
    if profile in ("modern", "vidaa_2024", "vidaa"):
        target_profile = "modern"
    elif profile in ("middle", "vidaa_15", "vidaa_middle"):
        target_profile = "middle"
    elif profile in ("remotenow", "remotenow_2018", "standard"):
        target_profile = "remotenow"
    else:
        target_profile = None

    if target_profile:
        try:
            await client._async_start_auth_internal(profile=target_profile)
            return
        except Exception as error:
            error_message = str(error)
            is_auth_reject = any(
                code in error_message for code in ("code 5", "code 4", "code 134", "code 135", "Not authorized")
            )
            if client.brand == "his" and is_auth_reject:
                _LOGGER.info(
                    "[%s] Default brand 'his' rejected with auth error (%s); probing candidate OEM brands...",
                    client.ip,
                    error,
                )
                for candidate_brand in ("tos", "loe", "tpv", "shp", "jvc", "tpo"):
                    client.brand = candidate_brand
                    try:
                        await client._async_start_auth_internal(profile=target_profile)
                        _LOGGER.info(
                            "[%s] Successfully connected! Confirmed TV brand as '%s' (accepted profile: %s)",
                            client.ip,
                            candidate_brand,
                            target_profile,
                        )
                        return
                    except Exception as err:
                        _LOGGER.debug(
                            "[%s] Candidate brand '%s' connection failed: %s",
                            client.ip,
                            candidate_brand,
                            err,
                        )
                        continue
                client.brand = "his"
            raise
    else:  # auto
        profiles_to_try = ["modern", "middle", "remotenow"]
        if getattr(client, "ip", None):
            try:
                fingerprint = await client.async_get_device_fingerprint(1.5)
                if getattr(client, "brand", "his") == "his":
                    discovered_brand = fingerprint.get("brand")
                    if isinstance(discovered_brand, str) and discovered_brand.strip():
                        from .discovery import normalize_brand_code

                        client.brand = normalize_brand_code(discovered_brand)
                        _LOGGER.debug(
                            "[%s] Updated brand to '%s' from device fingerprint before pairing",
                            client.ip,
                            client.brand,
                        )
                transport_protocol = fingerprint.get("transport_protocol")
                if transport_protocol:
                    with contextlib.suppress(ValueError, TypeError):
                        protocol_version = int(transport_protocol)
                        if protocol_version >= 3290:
                            profiles_to_try = ["modern", "middle", "remotenow"]
                        elif 3000 <= protocol_version < 3290:
                            profiles_to_try = ["middle", "modern", "remotenow"]
                        else:
                            profiles_to_try = ["remotenow", "middle", "modern"]
            except Exception as error:
                _LOGGER.debug("[%s] Could not determine device fingerprint before auth: %s", client.ip, error)

        last_error = None
        for candidate_profile in profiles_to_try:
            try:
                _LOGGER.debug("[%s] Attempting pairing auth with profile: %s", client.ip, candidate_profile)
                await client._async_start_auth_internal(profile=candidate_profile)
                client.auth_profile = candidate_profile
                return
            except Exception as error:
                last_error = error
                error_message = str(error)
                if (
                    "code 5" in error_message
                    or "code 4" in error_message
                    or "code 134" in error_message
                    or "code 135" in error_message
                    or "Not authorized" in error_message
                ):
                    _LOGGER.info(
                        "[%s] Auth profile %s rejected by TV (%s), falling back...",
                        client.ip,
                        candidate_profile,
                        error_message,
                    )
                    continue
                raise
        if last_error:
            error_message = str(last_error)
            is_auth_reject = any(
                code in error_message for code in ("code 5", "code 4", "code 134", "code 135", "Not authorized")
            )
            if client.brand == "his" and is_auth_reject:
                _LOGGER.info(
                    "[%s] Default brand 'his' rejected with auth error (%s); probing candidate OEM brands...",
                    client.ip,
                    last_error,
                )
                candidate_profiles = [p for p in profiles_to_try if p != "remotenow"]
                for candidate_brand in ("tos", "loe", "tpv", "shp", "jvc", "tpo"):
                    client.brand = candidate_brand
                    for candidate_profile in candidate_profiles:
                        try:
                            _LOGGER.debug(
                                "[%s] Probing OEM brand '%s' with profile '%s'...",
                                client.ip,
                                candidate_brand,
                                candidate_profile,
                            )
                            await client._async_start_auth_internal(profile=candidate_profile)
                            client.auth_profile = candidate_profile
                            _LOGGER.info(
                                "[%s] Successfully connected! Confirmed TV brand as '%s' (accepted profile: %s)",
                                client.ip,
                                candidate_brand,
                                candidate_profile,
                            )
                            return
                        except Exception as brand_err:
                            err_msg = str(brand_err)
                            if any(
                                code in err_msg
                                for code in ("code 5", "code 4", "code 134", "code 135", "Not authorized")
                            ):
                                continue
                            break
                client.brand = "his"
            raise Exception(
                f"{last_error}; pairing brand={getattr(client, 'brand', 'his')}, profiles={','.join(profiles_to_try)}"
            ) from last_error
