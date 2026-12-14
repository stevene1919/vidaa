"""Live TV channel preset parsing, formatting, and observation helpers."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

_CHANNEL_NUM_RE = re.compile(r"^\d+(?:[.-]\d+)?$")

__all__ = [
    "channel_infos_to_client_channels",
    "format_channel_presets_text",
    "parse_channel_presets",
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
