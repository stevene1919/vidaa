"""TLS context, certificate application, and token expiration helpers for VIDAA MQTT."""

from __future__ import annotations

import asyncio
import contextlib
import os
import ssl
import sys
import time
from typing import Any


def extract_connect_rc(err: Any) -> int:
    """Normalize CONNACK return code or ReasonCode from an MQTT exception to an integer."""
    rc = getattr(err, "rc", None)
    if rc is None:
        rc = getattr(err, "reason_code", None)
    val = getattr(rc, "value", rc)
    if val is None:
        return -1
    try:
        return int(val)
    except (TypeError, ValueError):
        return -1


def build_mqtt_ssl_context(
    certfile: str | None = None,
    keyfile: str | None = None,
    ca_cert: str | None = None,
    verify_ssl: bool = False,
    use_ssl: bool = True,
) -> ssl.SSLContext | None:
    """Constructs an SSLContext for MQTT connection without blocking network calls."""
    if not use_ssl:
        return None
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.check_hostname = False
    with contextlib.suppress(ssl.SSLError, AttributeError):
        context.set_ciphers("DEFAULT:@SECLEVEL=1")
    if verify_ssl:
        if not ca_cert or not os.path.isfile(ca_cert):
            raise FileNotFoundError(f"SSL CA Certificate file not found: '{ca_cert}'")
        context.verify_mode = ssl.CERT_REQUIRED
        context.load_verify_locations(cafile=ca_cert)
    else:
        context.verify_mode = ssl.CERT_NONE

    if certfile or keyfile:
        if not certfile or not os.path.isfile(certfile):
            raise FileNotFoundError(f"SSL Certificate file not found: '{certfile}'")
        if not keyfile or not os.path.isfile(keyfile):
            raise FileNotFoundError(f"SSL Private Key file not found: '{keyfile}'")
        context.load_cert_chain(certfile=certfile, keyfile=keyfile)
    return context


def apply_mqtt_tls(
    client: Any,
    certfile: str | None,
    keyfile: str | None,
    ca_cert: str | None = None,
    verify_ssl: bool = False,
    use_ssl: bool = True,
) -> None:
    """Applies TLS certificate configuration to an MQTT client instance."""
    if not use_ssl or not certfile or not keyfile:
        return

    if hasattr(client, "tls_set"):
        if verify_ssl and ca_cert and os.path.isfile(ca_cert):
            client.tls_set(
                ca_certs=ca_cert,
                certfile=certfile,
                keyfile=keyfile,
                cert_reqs=ssl.CERT_REQUIRED,
                tls_version=ssl.PROTOCOL_TLS,
            )
            client.tls_insecure_set(True)
        else:
            client.tls_set(
                ca_certs=None,
                certfile=certfile,
                keyfile=keyfile,
                cert_reqs=ssl.CERT_NONE,
                tls_version=ssl.PROTOCOL_TLS,
            )
            client.tls_insecure_set(True)


def is_token_expired(
    access_token_time: int | None,
    access_token_duration_day: int | None,
    margin_seconds: int = 0,
    clock_offset: int = 0,
) -> bool:
    """Checks if access token is expired or within margin of expiration."""
    if not access_token_time or not access_token_duration_day:
        return False
    now = int(time.time()) + clock_offset
    token_expiration = access_token_time + (access_token_duration_day * 86400)
    return (token_expiration - now) <= margin_seconds


async def async_test_tv_ssl_connection(
    ip: str,
    certfile: str | None = None,
    keyfile: str | None = None,
    ca_cert: str | None = None,
    verify_ssl: bool = False,
    timeout: float = 3.0,
) -> dict[str, Any]:
    """Tests the TLS handshake against the TV MQTT broker on port 36669 asynchronously."""
    auth_mod = sys.modules.get("custom_components.vidaa.protocol.auth")
    ctx_builder = getattr(auth_mod, "build_mqtt_ssl_context", build_mqtt_ssl_context)
    loop = asyncio.get_running_loop()
    context = await loop.run_in_executor(
        None,
        ctx_builder,
        certfile,
        keyfile,
        ca_cert,
        verify_ssl,
        True,
    )
    has_client_cert = bool(certfile and keyfile)

    _reader, writer = await asyncio.wait_for(
        asyncio.open_connection(ip, 36669, ssl=context),
        timeout=timeout,
    )
    try:
        ssl_obj = writer.get_extra_info("ssl_object")
        cipher = ssl_obj.cipher() if ssl_obj else None
        cipher_name = cipher[0] if cipher else "Unknown"
        bits = cipher[2] if cipher and len(cipher) > 2 else 0
        tls_version = ssl_obj.version() if ssl_obj else "Unknown"
        return {
            "connected": True,
            "tls_version": tls_version,
            "cipher": cipher_name,
            "bits": bits,
            "client_cert_presented": has_client_cert,
            "certfile": certfile if has_client_cert else None,
            "keyfile": keyfile if has_client_cert else None,
            "ca_cert": ca_cert if verify_ssl else None,
        }
    finally:
        writer.close()
        with contextlib.suppress(Exception):
            await writer.wait_closed()
