"""Menu item dataclass and payload parsers for VIDAA Picture & Sound settings."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class SettingMenuItem:
    """Represents a single setting menu option or slider."""

    menu_id: int
    name: str
    value: str | int | float
    options: list[str] = field(default_factory=list)
    min_value: int | float | None = None
    max_value: int | float | None = None
    step: int | float | None = None
    raw_data: dict[str, Any] = field(default_factory=dict)

    @property
    def menu_name(self) -> str:
        """Alias for name."""
        return self.name

    @property
    def menu_value(self) -> str | int | float:
        """Alias for value."""
        return self.value

    @property
    def is_select(self) -> bool:
        """Return True if this menu item represents a select / choice."""
        return bool(self.options)

    @property
    def is_slider(self) -> bool:
        """Return True if this menu item represents a numeric slider."""
        return self.min_value is not None or self.max_value is not None

    @property
    def menu_type(self) -> str:
        """Return the menu type: 'select', 'slider', or 'value'."""
        if self.is_select:
            return "select"
        if self.is_slider:
            return "slider"
        return "value"

    @classmethod
    def from_dict(cls, data: Any) -> SettingMenuItem | None:
        """Parses a menu item from raw TV JSON payload."""
        if not isinstance(data, dict):
            return None

        raw_id = None
        for key in ("menu_id", "id", "menuid"):
            if key in data and data[key] is not None:
                raw_id = data[key]
                break
        if raw_id is None:
            return None

        try:
            menu_id = int(raw_id)
        except (ValueError, TypeError):
            return None

        name = str(data.get("menu_name") or data.get("name") or f"Menu_{menu_id}").strip()
        raw_value = data.get("menu_value") if data.get("menu_value") is not None else data.get("value", "")
        value: str | int | float = raw_value if isinstance(raw_value, (str, int, float)) else str(raw_value or "")

        options_raw = data.get("menu_opts") or data.get("options") or data.get("opts") or []
        options: list[str] = []
        if isinstance(options_raw, list):
            for option in options_raw:
                if isinstance(option, str):
                    options.append(option.strip())
                elif isinstance(option, dict) and "name" in option:
                    options.append(str(option["name"]).strip())
                elif isinstance(option, dict) and "value" in option:
                    options.append(str(option["value"]).strip())

        minimum_value = data.get("min_value", data.get("min"))
        maximum_value = data.get("max_value", data.get("max"))
        step_value = data.get("step")

        return cls(
            menu_id=menu_id,
            name=name,
            value=value,
            options=options,
            min_value=minimum_value,
            max_value=maximum_value,
            step=step_value,
            raw_data=data,
        )


def parse_settings_payload(payload: dict[str, Any] | list[Any]) -> list[SettingMenuItem]:
    """Parses a TV settings JSON payload (either dict with menu_info/item list, or raw list) into SettingMenuItems."""
    items_to_parse: list[Any] = []
    if isinstance(payload, list):
        items_to_parse = payload
    elif isinstance(payload, dict):
        if "menu_info" in payload and isinstance(payload["menu_info"], list):
            items_to_parse = payload["menu_info"]
        elif "items" in payload and isinstance(payload["items"], list):
            items_to_parse = payload["items"]
        elif "data" in payload and isinstance(payload["data"], list):
            items_to_parse = payload["data"]
        elif "menu_id" in payload or "id" in payload:
            items_to_parse = [payload]

    results: list[SettingMenuItem] = []
    for raw_item in items_to_parse:
        item = SettingMenuItem.from_dict(raw_item)
        if item:
            results.append(item)
    return results


def find_menu_item_by_name(
    menu_items: list[SettingMenuItem] | dict[int, SettingMenuItem],
    target_name: str,
    default_id: int | None = None,
) -> SettingMenuItem | None:
    """Finds a SettingMenuItem matching target name or fallback ID."""
    items = list(menu_items.values()) if isinstance(menu_items, dict) else menu_items
    if not items:
        return None

    normalized_target = re.sub(r"[^a-z0-9]", "", str(target_name).lower())

    for item in items:
        normalized_name = re.sub(r"[^a-z0-9]", "", str(item.name).lower())
        if normalized_target and normalized_name == normalized_target:
            return item

    for item in items:
        normalized_name = re.sub(r"[^a-z0-9]", "", str(item.name).lower())
        if normalized_target and (normalized_target in normalized_name or normalized_name in normalized_target):
            return item

    if default_id is not None:
        for item in items:
            if item.menu_id == default_id:
                return item

    return None
