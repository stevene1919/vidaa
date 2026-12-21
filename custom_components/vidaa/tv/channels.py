"""Live TV channel preset parsing, formatting, and observation helpers."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_CHANNEL_NUM_RE = re.compile(r"^\d+(?:[.-]\d+)?$")

__all__ = [
    "channel_infos_to_client_channels",
    "format_channel_presets_text",
    "merge_tv_channels",
    "parse_channel_presets",
    "parse_channellist_info_payload",
    "parse_channellist_payload",
    "record_observed_channel",
]


def _normalize_channel_pair(num: Any, name: Any) -> tuple[str, str] | None:
    num_str = str(num or "").strip()
    if not num_str or not _CHANNEL_NUM_RE.match(num_str):
        return None
    name_str = str(name or "").strip()
    return num_str, name_str


def parse_channel_presets(raw: Any) -> dict[str, dict[str, str]]:
    """Parse configured channel presets into ``{num: {"number": num, "name": name}}``."""
    presets: dict[str, dict[str, str]] = {}
    if not raw:
        return presets

    if isinstance(raw, Mapping):
        for key, val in raw.items():
            if isinstance(val, Mapping):
                pair = _normalize_channel_pair(val.get("number") or val.get("num") or key, val.get("name"))
            else:
                pair = _normalize_channel_pair(key, val)
            if pair is not None:
                presets[pair[0]] = {"number": pair[0], "name": pair[1]}
        return presets

    items: list[Any]
    if isinstance(raw, str):
        items = [part.strip() for part in re.split(r"[\r\n;]+", raw) if part.strip()]
    elif isinstance(raw, (list, tuple, set)):
        items = list(raw)
    else:
        return presets

    for item in items:
        if isinstance(item, Mapping):
            pair = _normalize_channel_pair(
                item.get("number") or item.get("num") or item.get("channel_num"),
                item.get("name") or item.get("channel_name"),
            )
            if pair is not None:
                presets[pair[0]] = {"number": pair[0], "name": pair[1]}
            continue

        line = str(item).strip()
        if not line:
            continue

        pair = None
        for sep in (":", "=", ","):
            if sep in line:
                left, right = (part.strip() for part in line.split(sep, 1))
                pair = _normalize_channel_pair(left, right)
                if pair is None:
                    pair = _normalize_channel_pair(right, left)
                break
        if pair is None:
            pair = _normalize_channel_pair(line, "")
        if pair is not None:
            presets[pair[0]] = {"number": pair[0], "name": pair[1]}

    return presets


def format_channel_presets_text(presets: Any) -> str:
    """Format channel presets dict or raw input into canonical ``num: name`` lines."""
    parsed = parse_channel_presets(presets)
    lines: list[str] = []
    for num, info in parsed.items():
        name = str(info.get("name") or "").strip()
        lines.append(f"{num}: {name}" if name else num)
    return "\n".join(lines)


def channel_infos_to_client_channels(channel_infos: Mapping[str, Any]) -> list[dict[str, str]]:
    """Convert ``_channel_infos`` mapping into ``client.channels`` list entries."""
    result: list[dict[str, str]] = []
    for key, info in channel_infos.items():
        if isinstance(info, Mapping):
            num = str(info.get("number") or info.get("num") or key).strip()
            name = str(info.get("name") or "").strip()
        else:
            num = str(key).strip()
            name = str(info or "").strip()
        if not num:
            continue
        result.append(
            {
                "channel_num": num,
                "channel_name": name,
                "num": num,
                "name": name,
            }
        )
    return result


def record_observed_channel(
    channel_infos: dict[str, Any],
    channel_num: Any,
    channel_name: Any,
    *,
    protected_numbers: set[str] | None = None,
    max_entries: int = 50,
) -> bool:
    """Record an observed Live TV channel without overwriting user presets."""
    num_str = str(channel_num or "").strip()
    name_str = str(channel_name or "").strip()
    if not num_str or not _CHANNEL_NUM_RE.match(num_str):
        return False

    if protected_numbers and num_str in protected_numbers:
        return False

    existing = channel_infos.get(num_str)
    if isinstance(existing, Mapping) and not name_str and existing.get("name"):
        return False
    if isinstance(existing, Mapping) and str(existing.get("name") or "") == name_str:
        return False

    if num_str not in channel_infos and max_entries > 0 and len(channel_infos) >= max_entries:
        for oldest_key in list(channel_infos):
            if not protected_numbers or oldest_key not in protected_numbers:
                channel_infos.pop(oldest_key, None)
                break
        if num_str not in channel_infos and len(channel_infos) >= max_entries:
            return False

    channel_infos[num_str] = {"number": num_str, "name": name_str}
    return True


def parse_channellist_info_payload(data: Any) -> list[dict[str, str]]:
    """Parse ``platform_service/data/getchannellistinfo`` payload into list descriptors."""
    items = data if isinstance(data, list) else (data.get("list", []) if isinstance(data, Mapping) else [])
    if not isinstance(items, list):
        return []
    result: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        list_para = str(item.get("list_para") or "").strip()
        list_name = str(item.get("list_name") or "").strip()
        if list_para:
            result.append({"list_para": list_para, "list_name": list_name})
    return result


def parse_channellist_payload(data: Any) -> list[dict[str, str]]:
    """Parse ``platform_service/data/channellist`` payload into normalized channel dicts."""
    items = data if isinstance(data, list) else (data.get("list", []) if isinstance(data, Mapping) else [])
    if not isinstance(items, list):
        return []
    channels: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, Mapping):
            continue
        num = str(item.get("channel_num") or item.get("num") or "").strip()
        name = str(item.get("channel_name") or item.get("name") or "").strip()
        param = str(item.get("channel_param") or "").strip()
        if not (num or name or param):
            continue
        entry: dict[str, str] = {
            "channel_num": num,
            "channel_name": name,
            "num": num,
            "name": name,
        }
        if param:
            entry["channel_param"] = param
        channels.append(entry)
    return channels


def merge_tv_channels(
    observed_or_presets: Mapping[str, Any],
    tv_channels: list[dict[str, str]],
) -> list[dict[str, str]]:
    """Merge TV-reported channels with observed/preset channels, preserving channel_param."""
    merged: dict[str, dict[str, str]] = {
        str(ch["channel_num"]): dict(ch) for ch in channel_infos_to_client_channels(observed_or_presets)
    }
    ordered: list[dict[str, str]] = []
    seen_nums: set[str] = set()
    for ch in tv_channels:
        num = str(ch.get("channel_num") or "").strip()
        if num and num in merged:
            combined = dict(ch)
            if not combined.get("channel_name") and merged[num].get("channel_name"):
                combined["channel_name"] = merged[num]["channel_name"]
                combined["name"] = merged[num]["channel_name"]
            ordered.append(combined)
            seen_nums.add(num)
        else:
            ordered.append(dict(ch))
            if num:
                seen_nums.add(num)
    for num, entry in merged.items():
        if num not in seen_nums:
            ordered.append(entry)
    return ordered
