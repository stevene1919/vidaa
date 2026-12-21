"""Local disk caching and Home Assistant static hosting for VIDAA app artwork."""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import logging
import os
from typing import Any

import aiohttp

from .const import DOMAIN

try:
    from homeassistant.components.http import StaticPathConfig
except ImportError:
    StaticPathConfig = None  # type: ignore[misc,assignment]

_LOGGER = logging.getLogger(__name__)

ARTWORK_STATIC_URL_PATH = "/vidaa_artwork"
ARTWORK_MAX_BYTES = 512 * 1024
ARTWORK_DOWNLOAD_CONCURRENCY = 4
_CANDIDATE_EXTENSIONS = (".png", ".jpg", ".webp", ".gif", ".svg")
_CONTENT_TYPE_TO_EXT = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/jpg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
    "image/svg+xml": ".svg",
}


def extract_http_icon_url(raw_icon: Any) -> str | None:
    """Extract a clean HTTP(S) URL from a raw VIDAA httpIcon string."""
    if not isinstance(raw_icon, str) or "http" not in raw_icon:
        return None
    cleaned = "http" + raw_icon.split("http", 1)[1].strip()
    if cleaned.startswith(("http://", "https://")):
        return cleaned
    return None


def extract_sample_artwork_url(apps: Any) -> str | None:
    """Return the first valid artwork URL from a TV applist payload."""
    if not isinstance(apps, list):
        return None
    for app in apps:
        if isinstance(app, dict) and (url := extract_http_icon_url(app.get("httpIcon"))):
            return url
    return None


def extract_all_artwork_urls(apps: Any) -> list[str]:
    """Return deduplicated valid artwork URLs from a TV applist payload."""
    if not isinstance(apps, list):
        return []
    urls: list[str] = []
    seen: set[str] = set()
    for app in apps:
        if isinstance(app, dict) and (url := extract_http_icon_url(app.get("httpIcon"))) and url not in seen:
            seen.add(url)
            urls.append(url)
    return urls


def artwork_url_hash(url: str) -> str:
    """Return a stable short hash stem for an app artwork URL."""
    return hashlib.sha256(url.encode("utf-8")).hexdigest()[:16]


def artwork_cache_filename(url: str, content_type: str = "") -> str:
    """Return deterministic cache filename for an artwork URL and MIME type."""
    stem = artwork_url_hash(url)
    ext = _CONTENT_TYPE_TO_EXT.get(content_type.split(";", 1)[0].strip().lower())
    if not ext:
        path = url.split("?", 1)[0].lower()
        for candidate in (".png", ".jpg", ".jpeg", ".webp", ".gif", ".svg"):
            if path.endswith(candidate):
                ext = ".jpg" if candidate == ".jpeg" else candidate
                break
    return f"{stem}{ext or '.png'}"


def resolve_artwork_cache_dir(hass: Any) -> str | None:
    """Resolve the local artwork cache directory under Home Assistant config_dir."""
    config = getattr(hass, "config", None)
    if config is None:
        return None
    path_fn = getattr(config, "path", None)
    if callable(path_fn):
        with contextlib.suppress(Exception):
            resolved = path_fn(".cache", "vidaa_artwork")
            if isinstance(resolved, (str, os.PathLike)):
                return os.fspath(resolved)
    config_dir = getattr(config, "config_dir", None)
    if isinstance(config_dir, (str, os.PathLike)):
        return os.path.join(os.fspath(config_dir), ".cache", "vidaa_artwork")
    return None


def scan_cached_artwork(
    cache_dir: str,
    urls: list[str],
    url_prefix: str = ARTWORK_STATIC_URL_PATH,
) -> dict[str, str]:
    """Return {remote_url: local_static_url} for all URLs already cached on disk."""
    if not os.path.isdir(cache_dir):
        return {}
    found: dict[str, str] = {}
    for url in urls:
        stem = artwork_url_hash(url)
        for ext in _CANDIDATE_EXTENSIONS:
            filename = f"{stem}{ext}"
            full_path = os.path.join(cache_dir, filename)
            if os.path.isfile(full_path) and os.path.getsize(full_path) > 0:
                found[url] = f"{url_prefix}/{filename}"
                break
    return found


def write_cached_artwork(cache_dir: str, filename: str, data: bytes) -> str:
    """Atomically write artwork bytes to cache_dir and return the file path."""
    os.makedirs(cache_dir, exist_ok=True)
    target = os.path.join(cache_dir, filename)
    tmp_path = f"{target}.tmp"
    with open(tmp_path, "wb") as fh:
        fh.write(data)
    os.replace(tmp_path, target)
    return target


async def async_register_artwork_static_path(hass: Any, cache_dir: str) -> None:
    """Register the static HTTP path for cached artwork once per Home Assistant instance."""
    if hass is None or StaticPathConfig is None:
        return
    http = getattr(hass, "http", None)
    register_fn = getattr(http, "async_register_static_paths", None)
    if not callable(register_fn):
        return
    data = getattr(hass, "data", None)
    if not isinstance(data, dict):
        return
    domain_data = data.setdefault(DOMAIN, {})
    if not isinstance(domain_data, dict) or domain_data.get("artwork_static_registered"):
        return
    domain_data["artwork_static_registered"] = True
    with contextlib.suppress(Exception):
        await hass.async_add_executor_job(os.makedirs, cache_dir, 0o755, True)
        await register_fn([StaticPathConfig(ARTWORK_STATIC_URL_PATH, cache_dir, cache_headers=True)])


async def async_cache_artwork_urls(
    hass: Any,
    session: Any,
    cache_dir: str,
    urls: list[str],
    tracker: Any,
    *,
    timeout_seconds: float = 5.0,
) -> None:
    """Scan existing disk cache and download missing app artwork in the background."""
    if not urls or hass is None or not cache_dir:
        return

    await async_register_artwork_static_path(hass, cache_dir)

    if hasattr(hass, "async_add_executor_job"):
        existing = await hass.async_add_executor_job(scan_cached_artwork, cache_dir, urls)
    else:
        existing = scan_cached_artwork(cache_dir, urls)
    if existing:
        tracker.record_cached_urls(existing)

    if not getattr(tracker, "reachable", True) or session is None:
        return

    missing = [url for url in dict.fromkeys(urls) if url not in existing and tracker.get_cached_url(url) is None]
    if not missing:
        return

    sem = asyncio.Semaphore(ARTWORK_DOWNLOAD_CONCURRENCY)
    timeout = aiohttp.ClientTimeout(total=timeout_seconds)

    async def _fetch_one(url: str) -> tuple[str, str] | None:
        async with sem:
            try:
                async with session.get(url, timeout=timeout, allow_redirects=True) as resp:
                    if not (200 <= getattr(resp, "status", 0) < 400):
                        return None
                    headers = getattr(resp, "headers", None)
                    ct = ""
                    if headers and hasattr(headers, "get"):
                        ct = str(headers.get("Content-Type") or headers.get("content-type") or "")
                    ct_clean = ct.split(";", 1)[0].strip().lower()
                    if ct_clean and not ct_clean.startswith("image/"):
                        return None
                    body = await resp.read()
                    if not body or len(body) > ARTWORK_MAX_BYTES:
                        return None
                    filename = artwork_cache_filename(url, ct_clean)
                    if hasattr(hass, "async_add_executor_job"):
                        await hass.async_add_executor_job(write_cached_artwork, cache_dir, filename, body)
                    else:
                        write_cached_artwork(cache_dir, filename, body)
                    return url, f"{ARTWORK_STATIC_URL_PATH}/{filename}"
            except Exception as err:
                _LOGGER.debug("Failed to cache artwork %s: %s", url, err)
                return None

    results = await asyncio.gather(*(_fetch_one(u) for u in missing), return_exceptions=True)
    newly_cached = {res[0]: res[1] for res in results if isinstance(res, tuple) and len(res) == 2}
    if newly_cached:
        tracker.record_cached_urls(newly_cached)
