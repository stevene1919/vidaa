"""Media playback and source selection execution helpers for VIDAA Smart TV."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from ..client import VidaaClient

__all__ = [
    "async_execute_play_media",
    "async_execute_select_source",
    "clean_source_label",
]


def clean_source_label(source: str) -> str:
    """Strips trailing HDMI-CEC device annotations (e.g. 'HDMI 2 (PlayStation 5)' -> 'HDMI 2')."""
    return source.split(" (")[0].strip() if " (" in source else source.strip()


def _is_http_media_url(media_id: str) -> bool:
    lower = media_id.strip().lower()
    return lower.startswith(("http://", "https://"))


def _is_stream_media_type(type_lower: str) -> bool:
    return type_lower in ("music", "video", "audio", "image", "playlist") or type_lower.startswith(
        ("audio/", "video/", "image/")
    )


async def _async_try_upnp_cast(client: Any, media_id: str) -> bool:
    play_uri = getattr(client, "async_upnp_play_uri", None)
    if not callable(play_uri):
        return False
    with contextlib.suppress(Exception):
        res = play_uri(media_id)
        if inspect.isawaitable(res):
            return bool(await res)
    return False


async def async_execute_play_media(
    client: VidaaClient,
    app_dict: dict[str, dict[str, Any]],
    media_type: str,
    media_id: str,
) -> bool:
    """Executes media playback command asynchronously: launches app, tunes channel number, or sends key."""
    type_lower = media_type.lower()
    if (
        type_lower in ("app", "application", "url", "deep_link", "video", "music", "audio", "image", "playlist")
        or type_lower.startswith(("audio/", "video/", "image/"))
        or "://" in media_id
    ):
        app = app_dict.get(media_id)
        if app:
            return bool(
                await client.async_launch_app(
                    str(app.get("appId") or app.get("app_id") or ""),
                    str(app.get("name") or ""),
                    str(app.get("url") or app.get("appUrl") or ""),
                )
            )
        for app_name, app_info in app_dict.items():
            if app_name.lower() == media_id.lower() or (str(app_info.get("url") or "").lower() == media_id.lower()):
                return bool(
                    await client.async_launch_app(
                        str(app_info.get("appId") or app_info.get("app_id") or ""),
                        str(app_info.get("name") or app_name),
                        str(app_info.get("url") or app_info.get("appUrl") or ""),
                    )
                )

        if _is_http_media_url(media_id) and _is_stream_media_type(type_lower):
            if await _async_try_upnp_cast(client, media_id):
                return True
            return bool(await client.async_launch_app("", media_id, media_id))

        if "://" in media_id or type_lower in ("url", "deep_link"):
            if bool(await client.async_launch_app("", media_id, media_id)):
                return True
            if _is_http_media_url(media_id):
                return await _async_try_upnp_cast(client, media_id)
            return False

    if type_lower in ("source", "input"):
        sources = getattr(client, "source_dict", {}) or {}
        return await async_execute_select_source(client, sources, app_dict, media_id)

    if type_lower in ("channel", "tvshow"):
        clean_id = str(media_id).strip()
        matched_param: str | None = None
        channels = getattr(client, "channels", []) or []
        for ch in channels:
            if isinstance(ch, dict):
                ch_name = str(ch.get("channel_name") or ch.get("name") or "").strip().lower()
                ch_num = str(ch.get("channel_num") or ch.get("num") or ch.get("number") or "").strip()
                if (ch_name and ch_name == clean_id.lower()) or (ch_num and ch_num == clean_id):
                    if param := str(ch.get("channel_param") or "").strip():
                        matched_param = param
                    if ch_num:
                        clean_id = ch_num
                    break

        if matched_param and hasattr(client, "async_change_channel_param"):
            res = await client.async_change_channel_param(matched_param)
            if res:
                return True

        all_ok = True
        for char in clean_id:
            if char.isdigit():
                res = await client.async_send_key(f"KEY_{char}")
                if res is False:
                    all_ok = False
                await asyncio.sleep(0.1)
            elif char in (".", "-"):
                res = await client.async_send_key("KEY_CHANNELDOT")
                if res is False:
                    all_ok = False
                await asyncio.sleep(0.1)
        return all_ok

    return bool(await client.async_send_command(media_id))


async def async_execute_select_source(
    client: VidaaClient,
    source_dict: dict[str, dict[str, Any]],
    app_dict: dict[str, dict[str, Any]],
    source: str,
) -> bool:
    """Resolves and selects a source input or smart TV application asynchronously."""
    if not source:
        return False
    cleaned_source = clean_source_label(source)
    source_lower = source.strip().lower()
    cleaned_lower = cleaned_source.strip().lower()

    app = app_dict.get(source) or app_dict.get(cleaned_source)
    if not app:
        for app_name, app_data in app_dict.items():
            if isinstance(app_data, dict) and app_name.lower() in (source_lower, cleaned_lower):
                app = app_data
                break
    if app:
        return bool(
            await client.async_launch_app(str(app.get("appId", "")), str(app.get("name", "")), str(app.get("url", "")))
        )

    matched_source = source_dict.get(source) or source_dict.get(cleaned_source)
    if not matched_source:
        for source_name, source_data in source_dict.items():
            if isinstance(source_data, dict):
                if source_name.lower() in (source_lower, cleaned_lower):
                    matched_source = source_data
                    break
                cec_label = (
                    str(source_data.get("displayname2") or source_data.get("source_detail") or "").strip().lower()
                )
                if cec_label and cec_label in (source_lower, cleaned_lower):
                    matched_source = source_data
                    break
    if matched_source:
        resolved_source_id = str(matched_source.get("sourceid") or matched_source.get("sourcename") or "")
        resolved_source_name = str(matched_source.get("sourcename") or cleaned_source)
        return bool(await client.async_change_source(resolved_source_id, resolved_source_name))

    return bool(await client.async_change_source(cleaned_source))
