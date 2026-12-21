"""Discovery, TLS diagnostics, pairing, and credential helpers for VidaaClient."""

from __future__ import annotations

import inspect
import logging
import sys
import time
from typing import Any, cast

from .protocol import generate_initial_credentials, resolve_ca_certificate, resolve_certificates
from .protocol._types import _ClientAttrBase
from .protocol.auth import async_probe_tv_auth_methods, async_test_tv_ssl_connection
from .protocol.pairing import (
    _async_execute_pairing_attempt,
    async_start_pairing_handshake,
    async_submit_pin_code,
)
from .protocol.ping import async_ping_tv
from .protocol.topics import build_topic_paths
from .protocol.wol import send_wake_on_lan
from .tv.fingerprint import get_device_fingerprint as discover_device_fingerprint
from .tv.tokens import _run_sync

_LOGGER = logging.getLogger(__name__)


class ClientDiagnosticsAuthMixin(_ClientAttrBase):
    """Mixin providing diagnostics, certificate validation, and pairing methods for VidaaClient."""

    def validate_certificates(self) -> None:
        """Validates that local client certificates exist on disk."""
        if not self.use_ssl or self.auth_profile in ("legacy", "static"):
            return
        cl = sys.modules.get("custom_components.vidaa.client") or sys.modules.get(
            "custom_components.hisense_vidaa.client"
        )
        fn_resolve: Any = getattr(cl, "resolve_certificates", resolve_certificates)
        self.certfile, self.keyfile = fn_resolve(
            auth_profile=self.auth_profile, certfile=self.certfile, keyfile=self.keyfile
        )
        self.ca_cert = resolve_ca_certificate(self.ca_cert)
        if not self.certfile or not self.keyfile:
            raise FileNotFoundError(
                f"Client certificate ({self.certfile}) or private key ({self.keyfile}) could not be resolved."
            )

    async def async_test_ssl_connection(self, timeout: float = 5.0) -> dict[str, Any]:
        """Performs a raw TLS handshake to test SSL reachability and cipher negotiation."""
        return await async_test_tv_ssl_connection(
            self.ip,
            certfile=self.certfile,
            keyfile=self.keyfile,
            ca_cert=self.ca_cert,
            verify_ssl=self.verify_ssl,
            timeout=timeout,
        )

    def test_ssl_connection(self, timeout: float = 5.0) -> dict[str, Any]:
        """Synchronous (CLI) wrapper for async_test_ssl_connection."""
        return _run_sync(self.async_test_ssl_connection(timeout))

    async def async_get_device_fingerprint(self, timeout: float = 2.0) -> dict[str, Any]:
        """Fetches the UPnP renderer description via the shared aiohttp session."""
        sync_fn = self.__dict__.get("get_device_fingerprint")
        if sync_fn is not None and callable(sync_fn):
            res = sync_fn(timeout=timeout)
            if inspect.isawaitable(res):
                return cast(dict[str, Any], await res)
            return dict(res) if isinstance(res, dict) else {}
        return await self.upnp.async_get_device_fingerprint(timeout=timeout)

    def get_device_fingerprint(self, timeout: float = 2.0) -> dict[str, Any]:
        """Synchronous (CLI) fingerprint including mDNS/UPnP service probing."""
        return discover_device_fingerprint(self.ip, timeout=timeout)

    async def async_probe_auth_methods(self, timeout: float = 2.0) -> dict[str, Any]:
        """Probes which authentication handshake profiles are accepted by the TV broker."""
        cl = sys.modules.get("custom_components.vidaa.client") or sys.modules.get(
            "custom_components.hisense_vidaa.client"
        )
        probe_fn: Any = getattr(cl, "async_probe_tv_auth_methods", async_probe_tv_auth_methods)
        return cast(
            dict[str, Any],
            await probe_fn(
                self.ip,
                certfile=self.certfile,
                keyfile=self.keyfile,
                ca_cert=self.ca_cert,
                verify_ssl=self.verify_ssl,
                mac=self.mac,
                timeout=timeout,
                brand=self.brand,
                timestamp=int(time.time()) + self.clock_offset,
            ),
        )

    def probe_auth_methods(self, timeout: float = 2.0) -> dict[str, Any]:
        """Synchronous (CLI) wrapper for async_probe_auth_methods."""
        return _run_sync(self.async_probe_auth_methods(timeout))

    async def async_ping(self, timeout: float = 3.0) -> dict[str, Any]:
        """Quickly tests if TV broker is listening, accepting TLS, and responding to MQTT packets."""
        return await async_ping_tv(
            ip=self.ip,
            certfile=self.certfile,
            keyfile=self.keyfile,
            ca_cert=self.ca_cert,
            verify_ssl=self.verify_ssl,
            client_id=self.client_id,
            username=self.username,
            password=self.access_token,
            mac=self.mac,
            timeout=timeout,
            upnp=self.upnp,
            brand=self.brand,
        )

    def ping(self, timeout: float = 3.0) -> dict[str, Any]:
        """Synchronous (CLI) wrapper for async_ping."""
        return _run_sync(self.async_ping(timeout))

    def update_topic_paths(self) -> None:
        """Sets up topic paths for the specific client ID."""
        self.topics = build_topic_paths(self.client_id)

    def derive_pairing_credentials(
        self,
        use_new_auth: bool | None = None,
        auth_profile: str | None = None,
        timestamp: int | None = None,
    ) -> None:
        """Derives initial dynamic credentials for challenge-response pairing."""
        profile = auth_profile or self.auth_profile
        self.client_id, self.username, self.password = generate_initial_credentials(
            mac=self.mac,
            timestamp=timestamp,
            auth_profile=profile,
            use_new_auth=use_new_auth,
            brand=self.brand,
        )
        self.update_topic_paths()
        _LOGGER.debug(
            "Derived pairing credentials (profile=%s, use_new_auth=%s, ts=%s) - Client ID: %s, Username: %s",
            profile,
            use_new_auth,
            timestamp,
            self.client_id,
            self.username,
        )

    async def async_start_auth(self) -> None:
        """Starts the authentication handshake and triggers the TV to show PIN."""
        await async_start_pairing_handshake(cast(Any, self))

    async def _async_start_auth_internal(self, profile: str = "modern", use_new_auth: bool | None = None) -> None:
        """Internal helper attempting a single auth handshake attempt."""
        await _async_execute_pairing_attempt(cast(Any, self), profile=profile, use_new_auth=use_new_auth)

    async def async_submit_pin(self, pin_code: str) -> dict[str, Any]:
        """Submits the PIN code entered by the user and retrieves token pair."""
        return await async_submit_pin_code(cast(Any, self), pin_code)

    @staticmethod
    def send_wake_on_lan(
        mac: str | list[str] | tuple[str, ...],
        broadcast_ip: str | None = None,
        port: int = 9,
        ip: str | None = None,
    ) -> bool:
        """Sends standard Wake-on-LAN magic packet UDP broadcasts for one or multiple MACs."""
        return send_wake_on_lan(mac=mac, broadcast_ip=broadcast_ip, port=port, ip=ip)
