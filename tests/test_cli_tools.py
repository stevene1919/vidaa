"""Tests for standalone CLI tools (test_client.py).

Validates module imports, argument parser definitions, and help formatting
to guard against regressions in developer CLI utilities.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_test_client_help_invocable() -> None:
    """Test that test_client.py runs --help without import or syntax errors."""
    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "test_client.py"), "--help"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0
    assert "Hisense VIDAA Integration CLI Test Tool" in result.stdout
    assert "report" in result.stdout
    assert "probe" in result.stdout
    assert "text" in result.stdout
    assert "state" in result.stdout
    assert "source" in result.stdout
    assert "--text" in result.stdout
    assert "--text-action" in result.stdout
    assert "--verify-ssl" in result.stdout
    assert "--probe" in result.stdout


def test_cli_tools_syntax_and_import() -> None:
    """Test importing test_client module directly from scripts/."""
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)

    import test_client

    assert callable(test_client.main)
    assert callable(test_client.do_send_text)
    assert callable(test_client.do_state)
    assert callable(test_client.do_change_source)


def test_do_send_text_mocked(monkeypatch) -> None:
    """Test do_send_text connects and dispatches async_send_text_input."""
    from unittest.mock import AsyncMock, MagicMock

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import test_client

    mock_client = MagicMock()
    mock_client.connected = True
    mock_client.async_connect_and_run = AsyncMock()
    mock_client.async_send_text_input = AsyncMock(return_value=True)
    mock_client.async_disconnect = AsyncMock()
    monkeypatch.setattr(test_client, "create_client_from_creds", lambda *a, **k: mock_client)

    test_client.do_send_text({"ip_address": "192.168.1.50"}, "Blade Runner", action="insert")

    mock_client.async_connect_and_run.assert_awaited_once()
    mock_client.async_send_text_input.assert_awaited_once_with("Blade Runner", action="insert")
    mock_client.async_disconnect.assert_awaited_once()


def test_build_setting_payload_and_help_flags() -> None:
    """Verify setting payload builder and new CLI flags (publish, set-picture, set-sound, --wait)."""
    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import test_client

    assert test_client.build_setting_payload(4, "1", set_action="set_value", menu_value_type="int") == {
        "action": "set_value",
        "menu_id": 4,
        "menu_value": 1,
        "menu_value_type": "int",
    }
    assert test_client.build_setting_payload(
        91, "Dynamic", set_action="notify_value_changed", menu_value_type="none"
    ) == {
        "action": "notify_value_changed",
        "menu_id": 91,
        "menu_value": "Dynamic",
    }

    result = subprocess.run(
        [sys.executable, str(REPO_ROOT / "scripts" / "test_client.py"), "--help"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        check=False,
    )
    assert result.returncode == 0
    for token in ("publish", "set-picture", "set-sound", "--wait", "--apk", "--menu-id", "--set-action"):
        assert token in result.stdout


def test_do_publish_mocked(monkeypatch) -> None:
    """Verify do_publish subscribes first, expands {client_id}, publishes, and disconnects."""
    import asyncio
    from unittest.mock import AsyncMock, MagicMock

    scripts_dir = str(REPO_ROOT / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import test_client

    mock_client = MagicMock()
    mock_client.client_id = "aa:bb:cc$his$123456_vidaacommon_001"
    mock_client.mqtt_client = MagicMock()
    mock_client.async_publish = AsyncMock()
    mock_client.async_disconnect = AsyncMock()

    connected_cbs = []
    mock_client.register_connected_callback = lambda cb: connected_cbs.append(cb)
    mock_client.register_raw_message_callback = lambda cb: None

    async def fake_connect_and_run():
        for cb in connected_cbs:
            cb()

    mock_client.async_connect_and_run = fake_connect_and_run
    monkeypatch.setattr(test_client, "create_client_from_creds", lambda *a, **k: mock_client)

    asyncio.run(
        test_client.do_publish(
            {"ip_address": "192.168.1.50"},
            service="platform_service",
            path="actions/picturesetting",
            payload='{"action": "set_value", "menu_id": 4, "menu_value": 1, "menu_value_type": "int"}',
            wait_seconds=0.0,
        )
    )

    mock_client.mqtt_client.subscribe.assert_called_once_with("/remoteapp/#")
    mock_client.async_publish.assert_awaited_once_with(
        "/remoteapp/tv/platform_service/aa:bb:cc$his$123456_vidaacommon_001/actions/picturesetting",
        '{"action": "set_value", "menu_id": 4, "menu_value": 1, "menu_value_type": "int"}',
    )
    mock_client.async_disconnect.assert_awaited_once()


def test_mqtt_schema_import_without_homeassistant() -> None:
    """Pure-Python MQTT schema module imports cleanly without homeassistant."""
    import importlib.util
    from pathlib import Path

    schema_path = Path(__file__).resolve().parent.parent / "custom_components" / "vidaa" / "mqtt" / "schema.py"
    spec = importlib.util.spec_from_file_location("vidaa_mqtt_schema_isolated", schema_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.validate_topic_prefix("vidaa/tv") == "vidaa/tv"
