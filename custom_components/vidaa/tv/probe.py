"""Feature probing, diagnostics collection, and report formatting for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import json
import logging
import os
import time
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..client import VidaaClient

from ..protocol.auth import probe_tv_auth_methods
from ..protocol.certs import resolve_ca_certificate, resolve_certificates
from .fingerprint import get_tv_timestamp
from .probe_report import (
    format_probe_results_markdown,
    generate_markdown_report,
    probe_tv_features_and_report,
)
from .settings import SettingMenuItem

_LOGGER = logging.getLogger(__name__)

__all__ = [
    "FeatureProbeResult",
    "create_client_from_creds",
    "format_probe_results_markdown",
    "generate_markdown_report",
    "get_tv_timestamp",
    "load_credentials_file",
    "probe_tv_auth_methods",
    "probe_tv_features",
    "probe_tv_features_and_report",
    "save_credentials_file",
]


@dataclass
class FeatureProbeResult:
    """Dataclass holding all discovered TV feature capabilities and live state."""

    connected: bool = False
    state: dict[str, Any] = field(default_factory=dict)
    volume: dict[str, Any] = field(default_factory=dict)
    sources: list[dict[str, Any]] = field(default_factory=list)
    apps: list[dict[str, Any]] = field(default_factory=list)
    picture_settings: list[SettingMenuItem] = field(default_factory=list)
    sound_settings: list[SettingMenuItem] = field(default_factory=list)
    raw_payloads: dict[str, Any] = field(default_factory=dict)
    udp_discovery: dict[str, Any] | None = None
    hotel_mode: bool = False


def load_credentials_file(file_path: str = "credentials.json") -> dict[str, Any]:
    """Load credentials JSON dictionary from disk."""
    candidate_paths = [file_path]
    if not os.path.isabs(file_path):
        candidate_paths.append(os.path.join(os.getcwd(), file_path))
        cur = os.path.dirname(os.path.abspath(__file__))
        while cur and cur != os.path.dirname(cur):
            candidate_paths.append(os.path.join(cur, file_path))
            candidate_paths.append(os.path.join(cur, "scripts", file_path))
            cur = os.path.dirname(cur)
        candidate_paths.extend(
            [
                os.path.join("/config", file_path),
                os.path.join("/config/custom_components/vidaa", file_path),
                os.path.join("/config/custom_components/hisense_vidaa", file_path),
            ]
        )

    for path in candidate_paths:
        if os.path.isfile(path):
            try:
                with open(path, encoding="utf-8") as f:
                    data = json.load(f)
                    return dict(data) if isinstance(data, dict) else {}
            except Exception as e:
                _LOGGER.warning("Could not read credentials file %s: %s", path, e)
    return {}


def save_credentials_file(file_path: str, creds: dict[str, Any]) -> None:
    """Save credentials dictionary to disk."""
    with open(file_path, "w", encoding="utf-8") as f:
        json.dump(creds, f, indent=4)


def create_client_from_creds(
    creds: dict[str, Any],
    certfile: str | None = None,
    keyfile: str | None = None,
    ca_cert: str | None = None,
    verify_ssl: bool = False,
    auth_profile: str = "auto",
    brand: str | None = None,
) -> Any:
    """Create a configured VidaaClient from credentials."""
    from ..client import VidaaClient

    resolved_cert, resolved_key = resolve_certificates(auth_profile=auth_profile, certfile=certfile, keyfile=keyfile)
    resolved_ca = resolve_ca_certificate(ca_cert)
    tv_brand = brand or creds.get("brand") or "his"

    return VidaaClient(
        ip=str(creds.get("ip_address") or ""),
        mac=creds.get("mac_address"),
        client_id=creds.get("client_id"),
        username=creds.get("username"),
        password=creds.get("password"),
        access_token=creds.get("accesstoken") or creds.get("access_token"),
        access_token_time=int(creds.get("accesstoken_time") or creds.get("access_token_time", 0)),
        access_token_duration=int(creds.get("accesstoken_duration_day") or creds.get("access_token_duration", 2)),
        refresh_token=creds.get("refreshtoken") or creds.get("refresh_token"),
        refresh_token_time=int(creds.get("refreshtoken_time") or creds.get("refresh_token_time", 0)),
        refresh_token_duration=int(creds.get("refreshtoken_duration_day") or creds.get("refresh_token_duration", 30)),
        certfile=resolved_cert,
        keyfile=resolved_key,
        ca_cert=resolved_ca,
        verify_ssl=verify_ssl,
        auth_profile=auth_profile,
        brand=tv_brand,
    )


def probe_tv_features(
    client: VidaaClient,
    wait_time: float = 2.5,
) -> FeatureProbeResult:
    """Connect to TV, query menu trees, sources, apps, and return probe results."""
    result = FeatureProbeResult()

    def on_state(d: dict[str, Any]) -> None:
        result.state = d

    def on_volume(d: dict[str, Any]) -> None:
        result.volume = d

    def on_sources(d: list[dict[str, Any]]) -> None:
        result.sources = d

    def on_apps(d: list[dict[str, Any]]) -> None:
        result.apps = d

    def on_picture(d: dict[str, Any]) -> None:
        result.picture_settings = getattr(client, "picture_settings", [])
        result.raw_payloads["picturesetting"] = d

    def on_sound(d: dict[str, Any]) -> None:
        result.sound_settings = getattr(client, "sound_settings", [])
        result.raw_payloads["soundsetting"] = d

    if hasattr(client, "register_state_callback"):
        client.register_state_callback(on_state)
        client.register_volume_callback(on_volume)
        client.register_sourcelist_callback(on_sources)
        client.register_applist_callback(on_apps)
        client.register_picture_callback(on_picture)
        client.register_sound_callback(on_sound)

    was_connected = getattr(client, "connected", False)
    if not was_connected:
        client.connect_and_run()
        for _ in range(30):
            if client.connected:
                break
            time.sleep(0.1)

    result.connected = bool(getattr(client, "connected", False))
    if not client.connected:
        return result

    def _run_client_coro(coro: Any) -> Any:
        if not inspect.iscoroutine(coro):
            return coro
        loop = getattr(client, "_loop", None)
        if loop is not None and loop.is_running():
            return asyncio.run_coroutine_threadsafe(coro, loop).result(timeout=10)
        return asyncio.run(coro)

    if hasattr(client, "async_query_initial_state"):
        _run_client_coro(client.async_query_initial_state())
    time.sleep(0.5)
    if hasattr(client, "async_get_picture_settings"):
        _run_client_coro(client.async_get_picture_settings())
    if hasattr(client, "async_get_sound_settings"):
        _run_client_coro(client.async_get_sound_settings())
    time.sleep(wait_time)

    result.picture_settings = getattr(client, "picture_settings", [])
    result.sound_settings = getattr(client, "sound_settings", [])
    result.apps = getattr(client, "apps", [])
    result.sources = getattr(client, "sources", [])

    from ..protocol.discovery import probe_udp_port

    with contextlib.suppress(Exception):
        result.udp_discovery = probe_udp_port(client.ip, timeout=1.0)
    result.hotel_mode = bool(getattr(client, "hotel_mode", False))

    if not was_connected:
        client.disconnect()

    return result
