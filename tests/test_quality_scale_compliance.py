"""Tests verifying Bronze, Silver, and Gold Quality Scale compliance."""

from __future__ import annotations

import ast
import asyncio
import contextlib
import json
import logging
import re
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiomqtt.exceptions import MqttConnectError
from homeassistant.components.sensor import SensorDeviceClass
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import AbortFlow

from custom_components.vidaa.binary_sensor import (
    VidaaAuthProblemBinarySensor,
    VidaaInUseBinarySensor,
    VidaaMqttConnectedBinarySensor,
)
from custom_components.vidaa.button import (
    VidaaForceReconnectButton,
    VidaaProbeCapabilitiesButton,
    VidaaSyncClockButton,
    VidaaTriggerReauthButton,
)
from custom_components.vidaa.config_flow import VidaaConfigFlow
from custom_components.vidaa.const import CONF_IP_ADDRESS, CONF_SECONDARY_MAC_ADDRESS
from custom_components.vidaa.protocol.auth import async_perform_token_refresh
from custom_components.vidaa.protocol.auth_lifecycle import TokenLifecycleManager
from custom_components.vidaa.remote import VidaaRemote
from custom_components.vidaa.sensor import (
    VidaaActiveAppSensor,
    VidaaActiveSourceSensor,
    VidaaClockDriftSensor,
    VidaaReportedNameSensor,
    VidaaSessionStatusSensor,
)

INTEGRATION_DIR = Path(__file__).resolve().parent.parent / "custom_components" / "vidaa"


@pytest.mark.anyio
async def test_entity_unavailable_on_auth_failed_and_disconnect(mock_client, mock_entry) -> None:
    """Operational entities go unavailable when auth fails; diagnostic recovery entities stay available."""
    mock_client.connected = True
    mock_client.auth_failed = False

    app_sensor = VidaaActiveAppSensor(mock_client, mock_entry)
    source_sensor = VidaaActiveSourceSensor(mock_client, mock_entry)
    in_use = VidaaInUseBinarySensor(mock_client, mock_entry)
    reported_name = VidaaReportedNameSensor(mock_client, mock_entry)
    clock_drift = VidaaClockDriftSensor(mock_client, mock_entry)
    probe_btn = VidaaProbeCapabilitiesButton(mock_client, mock_entry)

    session_sensor = VidaaSessionStatusSensor(mock_client, mock_entry)
    auth_problem = VidaaAuthProblemBinarySensor(mock_client, mock_entry)
    mqtt_conn = VidaaMqttConnectedBinarySensor(mock_client, mock_entry)
    reconnect_btn = VidaaForceReconnectButton(mock_client, mock_entry)
    reauth_btn = VidaaTriggerReauthButton(mock_client, mock_entry)

    for entity in (
        app_sensor,
        source_sensor,
        in_use,
        reported_name,
        clock_drift,
        probe_btn,
        session_sensor,
        auth_problem,
        mqtt_conn,
        reconnect_btn,
        reauth_btn,
    ):
        assert entity.available is True

    await app_sensor.async_added_to_hass()
    await source_sensor.async_added_to_hass()
    await in_use.async_added_to_hass()
    await reported_name.async_added_to_hass()
    await clock_drift.async_added_to_hass()
    await probe_btn.async_added_to_hass()

    mock_client.auth_failed = True
    mock_client.connected = False
    probe_btn._handle_connection_change()

    for entity in (app_sensor, source_sensor, in_use, reported_name, clock_drift, probe_btn):
        assert entity.available is False

    # Diagnostic recovery tools and status sensors remain available so the user can recover
    for entity in (session_sensor, auth_problem, mqtt_conn, reconnect_btn, reauth_btn):
        assert entity.available is True

    await app_sensor.async_will_remove_from_hass()
    await source_sensor.async_will_remove_from_hass()
    await in_use.async_will_remove_from_hass()
    await reported_name.async_will_remove_from_hass()
    await clock_drift.async_will_remove_from_hass()
    await probe_btn.async_will_remove_from_hass()


@pytest.mark.anyio
async def test_all_platforms_register_and_unregister_auth_failed(mock_entry) -> None:
    """Media player, select, number, switch, and probe button subscribe/unsubscribe auth_failed."""
    from custom_components.vidaa.binary_sensor import VidaaMqttConnectedBinarySensor
    from custom_components.vidaa.client import VidaaClient
    from custom_components.vidaa.media_player import VidaaMediaPlayer
    from custom_components.vidaa.number import VidaaBrightnessNumber
    from custom_components.vidaa.select import VidaaPictureModeSelect, VidaaSoundModeSelect
    from custom_components.vidaa.switch import VidaaAudioOnlySwitch

    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", client_id="cid")
    entities = [
        VidaaMediaPlayer(client, mock_entry),
        VidaaPictureModeSelect(client, mock_entry),
        VidaaSoundModeSelect(client, mock_entry),
        VidaaBrightnessNumber(client, mock_entry),
        VidaaAudioOnlySwitch(client, mock_entry),
        VidaaMqttConnectedBinarySensor(client, mock_entry),
    ]
    for entity in entities:
        await entity.async_added_to_hass()
    assert len(client._callbacks["auth_failed"]) == len(entities)

    for entity in entities:
        await entity.async_will_remove_from_hass()
    assert len(client._callbacks["auth_failed"]) == 0


@pytest.mark.anyio
async def test_log_when_unavailable_deduplicates_connect_and_refresh_warnings(caplog) -> None:
    """Repeated MQTT connect rejections and refresh retries log WARNING once, then DEBUG."""
    from custom_components.vidaa.client import VidaaClient

    client = VidaaClient(ip="192.168.1.100", mac="e8:51:77:aa:bb:cc", client_id="cid")
    client.access_token = "tok"
    client.username = "his$1"

    class _FailingClientCtx:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            raise MqttConnectError(5)

        async def __aexit__(self, *args):
            return False

    caplog.set_level(logging.DEBUG)
    wait_calls = 0

    async def _fake_wait_for_break(coro, timeout=None):
        nonlocal wait_calls
        coro.close()
        wait_calls += 1
        if wait_calls == 1:
            raise TimeoutError
        raise asyncio.CancelledError

    # Test non-auth rejection code loop deduplication (rc=2 -> keeps retrying)
    with (
        patch("custom_components.vidaa.protocol.connection.Client", _FailingClientCtx),
        patch("custom_components.vidaa.protocol.connection.extract_connect_rc", return_value=2),
        patch(
            "custom_components.vidaa.protocol.connection.asyncio.wait_for",
            side_effect=_fake_wait_for_break,
        ),
        contextlib.suppress(asyncio.CancelledError),
    ):
        await client._mqtt_session_loop("cid", "u", "p", None, reconnect=True, standard=True)

    connect_warnings = [
        r for r in caplog.records if r.levelno == logging.WARNING and "Failed to connect to TV MQTT broker" in r.message
    ]
    connect_debugs = [
        r for r in caplog.records if r.levelno == logging.DEBUG and "Failed to connect to TV MQTT broker" in r.message
    ]
    assert len(connect_warnings) == 1
    assert len(connect_debugs) >= 1

    # Reconnect resets the flag
    client._handle_connected()
    assert client._logged_connect_failure is False

    # Token refresh retry warnings are deduplicated across attempts
    caplog.clear()
    client.refresh_token = "rtok"
    client.refresh_token_time = 10**10
    client.refresh_token_duration = 30
    client.async_check_and_refresh_token = AsyncMock(return_value=False)
    client._schedule_rejected_retry = MagicMock()
    manager = TokenLifecycleManager(client)
    manager.last_refresh_connect_rc = 2

    await manager.async_refresh_token_and_update_creds()
    await manager.async_refresh_token_and_update_creds()

    retry_warnings = [
        r
        for r in caplog.records
        if r.levelno == logging.WARNING and "Token refresh after rejected connection failed" in r.message
    ]
    retry_debugs = [
        r
        for r in caplog.records
        if r.levelno == logging.DEBUG and "Token refresh after rejected connection failed" in r.message
    ]
    assert len(retry_warnings) == 1
    assert len(retry_debugs) == 1


@pytest.mark.anyio
async def test_async_perform_token_refresh_log_warnings_flag(caplog) -> None:
    """async_perform_token_refresh suppresses WARNING when log_warnings=False."""

    class _RejectingCtx:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            raise MqttConnectError(5)

        async def __aexit__(self, *args):
            return False

    caplog.set_level(logging.DEBUG)
    with patch("aiomqtt.Client", _RejectingCtx):
        res = await async_perform_token_refresh(
            "192.168.1.100",
            "cid",
            "user",
            "rtok",
            use_ssl=False,
            log_warnings=False,
        )
    assert res is None
    assert not [
        r for r in caplog.records if r.name.startswith("custom_components.vidaa") and r.levelno >= logging.WARNING
    ]


@pytest.mark.anyio
async def test_reconfigure_aborts_on_unique_id_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    """Reconfiguring an entry to an IP belonging to a different physical TV aborts with unique_id_mismatch."""
    hass = MagicMock(spec=HomeAssistant)
    entry = MagicMock()
    entry.entry_id = "own_entry"
    entry.unique_id = "e8:51:77:aa:bb:cc"
    entry.data = {
        CONF_IP_ADDRESS: "192.168.1.100",
        CONF_SECONDARY_MAC_ADDRESS: "e8:51:77:aa:bb:cd",
        "auth_profile": "legacy",
    }
    entry.options = {}
    hass.config_entries.async_get_entry = MagicMock(return_value=entry)
    hass.config_entries.async_entries = MagicMock(return_value=[entry])

    flow = VidaaConfigFlow()
    flow.hass = hass
    flow.context = {"entry_id": "own_entry"}

    monkeypatch.setattr(
        "custom_components.vidaa.flow.reauth.async_resolve_mac",
        AsyncMock(return_value="aa:bb:cc:dd:ee:ff"),
    )

    with pytest.raises(AbortFlow) as err:
        await flow.async_step_reconfigure(user_input={CONF_IP_ADDRESS: "192.168.1.150", "auth_profile": "legacy"})
    assert err.value.reason == "unique_id_mismatch"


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
        CONF_IP_ADDRESS,
        CONF_MAC_ADDRESS,
        CONF_SECONDARY_MAC_ADDRESS,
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


def _flatten_json_leaves(data: dict[str, Any], prefix: str = "") -> dict[str, str]:
    """Flatten a nested translation dict into dot-delimited leaf key/value pairs."""
    out: dict[str, str] = {}
    for key, val in data.items():
        next_key = f"{prefix}.{key}" if prefix else key
        if isinstance(val, dict):
            out.update(_flatten_json_leaves(val, next_key))
        else:
            out[next_key] = str(val)
    return out


def test_module_size_limit_compliance() -> None:
    """Every Python module in custom_components/vidaa/ must stay at or below 300 lines."""
    oversized: list[tuple[str, int]] = []
    for py_path in sorted(INTEGRATION_DIR.rglob("*.py")):
        line_count = len(py_path.read_text(encoding="utf-8").splitlines())
        if line_count > 300:
            oversized.append((str(py_path.relative_to(INTEGRATION_DIR)), line_count))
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
