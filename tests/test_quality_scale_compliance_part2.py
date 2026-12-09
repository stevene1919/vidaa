"""Tests verifying Bronze, Silver, and Gold Quality Scale compliance."""

from __future__ import annotations

import ast
import json
import re
from unittest.mock import MagicMock

from homeassistant.components.sensor import SensorDeviceClass

from custom_components.vidaa.button import (
    VidaaForceReconnectButton,
    VidaaProbeCapabilitiesButton,
    VidaaSyncClockButton,
    VidaaTriggerReauthButton,
)
from custom_components.vidaa.const import CONF_IP_ADDRESS, CONF_SECONDARY_MAC_ADDRESS
from custom_components.vidaa.remote import VidaaRemote
from custom_components.vidaa.sensor import (
    VidaaActiveAppSensor,
    VidaaActiveSourceSensor,
    VidaaReportedNameSensor,
    VidaaSessionStatusSensor,
)
from tests.test_quality_scale_compliance import (
    INTEGRATION_DIR,
    _flatten_json_leaves,
)


def test_translations_exceptions_and_icons_compliance() -> None:
    """All exceptions, session_status states, and icons match strings.json, translations, and icons.json."""
    strings = json.loads((INTEGRATION_DIR / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((INTEGRATION_DIR / "translations" / "en.json").read_text(encoding="utf-8"))
    assert strings == en

    translation_files = sorted((INTEGRATION_DIR / "translations").glob("*.json"))
    assert len(translation_files) == 13
    for path in translation_files:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert "invalid_ip" in data["config"]["error"], f"{path.name} missing invalid_ip"
        assert "hostname_not_supported" in data["issues"], f"{path.name} missing hostname_not_supported"
        assert "unique_id_mismatch" in data["config"]["abort"], f"{path.name} missing unique_id_mismatch"
        assert "cannot_connect" in data["exceptions"], f"{path.name} missing cannot_connect"
        assert "missing_credentials" in data["exceptions"], f"{path.name} missing missing_credentials"
        assert "mqtt" in data["options"]["step"], f"{path.name} missing options.step.mqtt"
        assert "{mqtt_status}" in data["options"]["step"]["mqtt"]["description"], (
            f"{path.name} missing {{mqtt_status}} placeholder"
        )
        assert "invalid_mqtt_topic" in data["options"]["error"], f"{path.name} missing invalid_mqtt_topic"
        assert "duplicate_mqtt_topic" in data["options"]["error"], f"{path.name} missing duplicate_mqtt_topic"
        assert set(data["entity"]["sensor"]["session_status"]["state"].keys()) == {
            "active",
            "standby",
            "reauth_required",
        }, f"{path.name} missing session_status state keys"

    exceptions_defined = set(strings["exceptions"].keys())
    for py_path in sorted(INTEGRATION_DIR.rglob("*.py")):
        tree = ast.parse(py_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Raise) and isinstance(node.exc, ast.Call):
                fn = node.exc.func
                name = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                if name in {
                    "HomeAssistantError",
                    "ServiceValidationError",
                    "ConfigEntryNotReady",
                    "ConfigEntryAuthFailed",
                }:
                    kws = {kw.arg: kw.value for kw in node.exc.keywords}
                    assert "translation_domain" in kws, f"{py_path.name}:{node.lineno} missing translation_domain"
                    assert "translation_key" in kws, f"{py_path.name}:{node.lineno} missing translation_key"
                    key_node = kws["translation_key"]
                    if isinstance(key_node, ast.Constant) and isinstance(key_node.value, str):
                        assert key_node.value in exceptions_defined, (
                            f"{py_path.name}:{node.lineno} unknown translation_key {key_node.value}"
                        )

    assert VidaaRemote._attr_translation_key == "remote"
    assert VidaaSessionStatusSensor._attr_device_class == SensorDeviceClass.ENUM
    for cls in (
        VidaaForceReconnectButton,
        VidaaSyncClockButton,
        VidaaProbeCapabilitiesButton,
        VidaaTriggerReauthButton,
        VidaaReportedNameSensor,
        VidaaActiveAppSensor,
        VidaaActiveSourceSensor,
    ):
        assert "_attr_icon" not in cls.__dict__


def test_manifest_keys_sorted_for_hassfest() -> None:
    """Hassfest requires manifest.json keys to start with domain, name, then alphabetical order."""
    manifest = json.loads((INTEGRATION_DIR / "manifest.json").read_text(encoding="utf-8"))
    keys = list(manifest.keys())
    assert keys[:2] == ["domain", "name"]
    assert keys[2:] == sorted(keys[2:]), f"Manifest keys not sorted: {keys}"
    assert isinstance(manifest.get("version"), str) and manifest["version"]


def test_platinum_quality_scale_compliance() -> None:
    """Verify Platinum criteria: py.typed, quality_scale.yaml, async runtime, and websession injection."""
    import yaml

    assert (INTEGRATION_DIR / "py.typed").is_file()

    qs = yaml.safe_load((INTEGRATION_DIR / "quality_scale.yaml").read_text(encoding="utf-8"))
    rules = qs["rules"]
    for rule in ("async-dependency", "inject-websession", "strict-typing"):
        assert rules[rule] == "done", f"Platinum rule {rule} is {rules.get(rule)!r}"

    import tomllib

    pyproject = tomllib.loads((INTEGRATION_DIR.parent.parent / "pyproject.toml").read_text(encoding="utf-8"))
    assert "ASYNC240" not in pyproject["tool"]["ruff"]["lint"].get("ignore", [])
    assert pyproject["tool"]["mypy"].get("ignore_missing_imports") is not True

    ha_runtime_files = [
        *(INTEGRATION_DIR.glob("*.py")),
        *(INTEGRATION_DIR / "flow").glob("*.py"),
        *(INTEGRATION_DIR / "media_player").glob("*.py"),
        *(INTEGRATION_DIR / "mqtt").glob("*.py"),
        *(INTEGRATION_DIR / "protocol").glob("*.py"),
        *(INTEGRATION_DIR / "sensor").glob("*.py"),
        *(INTEGRATION_DIR / "services").glob("*.py"),
        *(INTEGRATION_DIR / "triggers").glob("*.py"),
    ]
    for py_path in sorted(ha_runtime_files):
        tree = ast.parse(py_path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name not in {"urllib.request", "urllib.error"}, (
                        f"{py_path.name}:{node.lineno} imports blocking {alias.name}"
                    )
            elif isinstance(node, ast.ImportFrom):
                assert node.module not in {"urllib.request", "urllib.error"}, (
                    f"{py_path.name}:{node.lineno} imports from blocking {node.module}"
                )
            elif isinstance(node, ast.Call):
                if (
                    isinstance(node.func, ast.Attribute)
                    and node.func.attr == "sleep"
                    and isinstance(node.func.value, ast.Name)
                    and node.func.value.id == "time"
                ):
                    raise AssertionError(f"{py_path.name}:{node.lineno} calls blocking time.sleep")
                fn_name = (
                    node.func.id
                    if isinstance(node.func, ast.Name)
                    else (node.func.attr if isinstance(node.func, ast.Attribute) else "")
                )
                if fn_name in {"VidaaClient", "client_cls"}:
                    kw_names = {kw.arg for kw in node.keywords}
                    assert "session" in kw_names, (
                        f"{py_path.name}:{node.lineno} instantiates {fn_name} without session="
                    )


def test_mapping_proxy_type_config_entry_compatibility(mock_client) -> None:
    """Real HA ConfigEntry.data and ConfigEntry.options are MappingProxyType, not dict."""
    from types import MappingProxyType

    from custom_components.vidaa.artwork import should_use_app_artwork
    from custom_components.vidaa.const import (
        AUTH_PROFILES,
        CONF_AUTH_PROFILE,
        CONF_BRAND,
        CONF_ENABLE_APP_ICONS,
        CONF_ENABLE_WOL,
        CONF_MAC_ADDRESS,
    )
    from custom_components.vidaa.flow.isolation import entry_mac_addresses, find_conflicting_entry
    from custom_components.vidaa.helpers import resolve_wol_mac_targets

    entry = MagicMock()
    entry.entry_id = "mp_entry"
    entry.unique_id = "aa:bb:cc:dd:ee:ff"
    entry.runtime_data = None
    entry.data = MappingProxyType(
        {
            CONF_IP_ADDRESS: "192.168.1.200",
            CONF_MAC_ADDRESS: "aa:bb:cc:dd:ee:ff",
            CONF_AUTH_PROFILE: "modern",
            CONF_BRAND: "his",
        }
    )
    entry.options = MappingProxyType(
        {
            CONF_ENABLE_APP_ICONS: False,
            CONF_ENABLE_WOL: True,
            CONF_SECONDARY_MAC_ADDRESS: "11:22:33:44:55:66",
            CONF_AUTH_PROFILE: "middle",
        }
    )

    assert should_use_app_artwork(entry) is False
    assert resolve_wol_mac_targets(entry) == ["aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66"]

    sensor = VidaaSessionStatusSensor(mock_client, entry)
    attrs = sensor.extra_state_attributes
    assert attrs["configured_auth_profile"] == AUTH_PROFILES["middle"]
    assert attrs["brand_profile"] == "Hisense"

    macs = entry_mac_addresses(entry)
    assert {"aa:bb:cc:dd:ee:ff", "11:22:33:44:55:66"} <= macs
    conflict, reason = find_conflicting_entry([entry], ip_address="192.168.1.200")
    assert conflict is entry
    assert reason == "ip"

    from custom_components.vidaa.repairs import _entry_id_for_issue, _entry_placeholders

    entry.title = "Living Room TV"
    mock_hass = MagicMock()
    mock_hass.config_entries.async_get_entry.return_value = entry
    assert _entry_placeholders(mock_hass, "mp_entry") == {
        "name": "Living Room TV",
        "ip_address": "192.168.1.200",
    }
    assert (
        _entry_id_for_issue(
            "certificate_missing_mp_entry",
            MappingProxyType({"entry_id": "mp_entry"}),
        )
        == "mp_entry"
    )


def test_module_size_limit_compliance() -> None:
    """Every Python module in custom_components/vidaa/ and tests/ must stay at or below 300 lines."""
    repo_root = INTEGRATION_DIR.parent.parent
    oversized: list[tuple[str, int]] = []
    for base_dir in (INTEGRATION_DIR, repo_root / "tests"):
        for py_path in sorted(base_dir.rglob("*.py")):
            line_count = len(py_path.read_text(encoding="utf-8").splitlines())
            if line_count > 300:
                oversized.append((str(py_path.relative_to(repo_root)), line_count))
    assert not oversized, f"Python modules exceeding 300 lines: {oversized}"


def test_translations_completeness_and_placeholder_parity() -> None:
    """All non-English translations must match en.json keys, placeholders, and have no untranslated strings."""
    en_data = json.loads((INTEGRATION_DIR / "translations" / "en.json").read_text(encoding="utf-8"))
    en_leaves = _flatten_json_leaves(en_data)

    allowed_cognates = {
        ("de.json", "entity.sensor.session_status.state.standby"),
        ("de.json", "services.send_text_input.fields.text.name"),
        ("fr.json", "services.send_text_input.fields.action.name"),
    }

    translation_files = sorted((INTEGRATION_DIR / "translations").glob("*.json"))
    assert len(translation_files) == 13
    for path in translation_files:
        if path.name == "en.json":
            continue
        locale_data = json.loads(path.read_text(encoding="utf-8"))
        locale_leaves = _flatten_json_leaves(locale_data)

        missing = set(en_leaves) - set(locale_leaves)
        extra = set(locale_leaves) - set(en_leaves)
        assert not missing, f"{path.name} missing translation keys: {sorted(missing)}"
        assert not extra, f"{path.name} has unexpected extra keys: {sorted(extra)}"

        for key, en_val in en_leaves.items():
            loc_val = locale_leaves[key]
            en_ph = set(re.findall(r"\{[a-zA-Z0-9_]+\}", en_val))
            loc_ph = set(re.findall(r"\{[a-zA-Z0-9_]+\}", loc_val))
            assert en_ph == loc_ph, f"{path.name} placeholder mismatch on {key}: expected {en_ph}, got {loc_ph}"

            if loc_val == en_val:
                is_brand_name = key.startswith("selector.brand.options.") and key != "selector.brand.options.auto"
                if not is_brand_name and (path.name, key) not in allowed_cognates:
                    raise AssertionError(f"{path.name} has untranslated key {key}: {loc_val!r}")
