"""In-memory FakeVidaaTV MQTT broker and multi-entity harness for user journey tests."""

from __future__ import annotations

import asyncio
import json
import zipfile
from collections.abc import AsyncIterator, Callable
from dataclasses import dataclass, field
from pathlib import Path
from types import MappingProxyType, SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock

from aiomqtt.exceptions import MqttConnectError

from custom_components.vidaa.binary_sensor import (
    VidaaInUseBinarySensor,
    VidaaMqttConnectedBinarySensor,
)
from custom_components.vidaa.client import VidaaClient
from custom_components.vidaa.const import (
    CONF_AUTH_PROFILE,
    CONF_BRAND,
    CONF_IP_ADDRESS,
    CONF_MAC_ADDRESS,
    CONF_MODEL,
    CONF_USE_SSL,
    DOMAIN,
)
from custom_components.vidaa.media_player import VidaaMediaPlayer
from custom_components.vidaa.remote import VidaaRemote
from custom_components.vidaa.sensor import (
    VidaaActiveAppSensor,
    VidaaActiveSourceSensor,
    VidaaSessionStatusSensor,
)
from custom_components.vidaa.switch import VidaaAudioOnlySwitch
from tests.protocol.test_crypto import _create_test_p12_bytes

DEFAULT_SOURCES: list[dict[str, Any]] = [
    {"sourceid": "TV", "sourcename": "TV", "displayname": "TV", "is_signal": "0"},
    {"sourceid": "HDMI1", "sourcename": "HDMI1", "displayname": "HDMI1", "displayname2": "Chromecast"},
    {"sourceid": "HDMI2", "sourcename": "HDMI2", "displayname": "HDMI2", "displayname2": ""},
]

DEFAULT_APPS: list[dict[str, Any]] = [
    {"appId": "1", "name": "Netflix", "url": "url1"},
    {"appId": "3", "name": "YouTube", "url": "url3"},
]


def create_synthetic_xapk(tmp_path: Path, filename: str = "toshiba_remote.xapk") -> Path:
    """Create a real nested .xapk archive containing base.apk -> res/raw/client_mobile_android.p12."""
    p12_bytes = _create_test_p12_bytes()
    apk_path = tmp_path / "_inner_base.apk"
    with zipfile.ZipFile(apk_path, "w") as apk_zip:
        apk_zip.writestr("res/raw/client_mobile_android.p12", p12_bytes)
    xapk_path = tmp_path / filename
    with zipfile.ZipFile(xapk_path, "w") as xapk_zip:
        xapk_zip.write(apk_path, arcname="base.apk")
    apk_path.unlink()
    return xapk_path


class _FakeSession:
    """In-memory aiomqtt.Client context manager bound to FakeVidaaTV."""

    def __init__(self, tv: FakeVidaaTV, kwargs: dict[str, Any]) -> None:
        self._tv = tv
        self._kwargs = kwargs
        self._queue: asyncio.Queue[SimpleNamespace | None] = asyncio.Queue()
        self._closed = False

    async def __aenter__(self) -> _FakeSession:
        self._tv._record_connect(self._kwargs)
        if not self._tv.accept_credentials(self._kwargs):
            raise MqttConnectError(5)
        self._tv._active_sessions.append(self)
        return self

    async def __aexit__(self, *_args: Any) -> bool:
        self.close_stream()
        if self in self._tv._active_sessions:
            self._tv._active_sessions.remove(self)
        return False

    def close_stream(self) -> None:
        if not self._closed:
            self._closed = True
            self._queue.put_nowait(None)

    @property
    def messages(self) -> AsyncIterator[SimpleNamespace]:
        async def _iter() -> AsyncIterator[SimpleNamespace]:
            while True:
                item = await self._queue.get()
                if item is None:
                    break
                yield item

        return _iter()

    def enqueue(self, topic: str, payload: str | dict[str, Any] | list[Any]) -> None:
        if isinstance(payload, (dict, list)):
            raw = json.dumps(payload)
        else:
            raw = payload
        self._queue.put_nowait(SimpleNamespace(topic=topic, payload=raw.encode("utf-8")))

    async def subscribe(self, topics: Any) -> None:
        if isinstance(topics, list):
            for t in topics:
                topic_str = t[0] if isinstance(t, tuple) else str(t)
                self._tv.subscribed.append(topic_str)
        elif isinstance(topics, tuple):
            self._tv.subscribed.append(str(topics[0]))
        else:
            self._tv.subscribed.append(str(topics))

    async def publish(self, topic: str, payload: Any = None) -> None:
        text = payload.decode("utf-8") if isinstance(payload, bytes) else ("" if payload is None else str(payload))
        self._tv.published.append((topic, text))
        self._tv._on_client_publish(topic, text)


@dataclass
class FakeVidaaTV:
    """Lightweight in-memory VIDAA MQTT broker simulating real TV protocol flows."""

    ip: str = "192.168.1.100"
    mac: str = "e8:51:77:aa:bb:cc"
    brand: str = "his"
    expected_pin: str = "1234"
    early_tokenissuance: bool = False
    is_awake: bool = True
    in_standby: bool = False
    volume: int = 12
    muted: bool = False
    current_source: str = "HDMI1"
    reject_all_tokens: bool = False
    valid_access_tokens: set[str] = field(default_factory=lambda: {"valid_access"})
    valid_refresh_tokens: set[str] = field(default_factory=lambda: {"valid_refresh"})
    sources: list[dict[str, Any]] = field(default_factory=lambda: [dict(s) for s in DEFAULT_SOURCES])
    apps: list[dict[str, Any]] = field(default_factory=lambda: [dict(a) for a in DEFAULT_APPS])
    connect_history: list[dict[str, Any]] = field(default_factory=list)
    published: list[tuple[str, str]] = field(default_factory=list)
    subscribed: list[str] = field(default_factory=list)
    _active_sessions: list[_FakeSession] = field(default_factory=list)
    _issued_counter: int = 0

    def client_factory(self, **kwargs: Any) -> _FakeSession:
        """Drop-in replacement for aiomqtt.Client."""
        return _FakeSession(self, kwargs)

    def _record_connect(self, kwargs: dict[str, Any]) -> None:
        self.connect_history.append(
            {
                "hostname": kwargs.get("hostname"),
                "identifier": kwargs.get("identifier"),
                "username": kwargs.get("username"),
                "password": kwargs.get("password"),
            }
        )

    def accept_credentials(self, kwargs: dict[str, Any]) -> bool:
        if self.reject_all_tokens:
            return False
        password = str(kwargs.get("password") or "")
        username = str(kwargs.get("username") or "")
        if password in self.valid_access_tokens or password in self.valid_refresh_tokens:
            return True
        # Allow initial dynamic pairing credentials (`brand$timestamp...`)
        return "$" in username and password != ""

    def push(self, topic: str, payload: str | dict[str, Any] | list[Any]) -> None:
        for session in list(self._active_sessions):
            session.enqueue(topic, payload)

    def _mobile_base(self, topic: str) -> str:
        # Topic format: /remoteapp/tv/<service>/<cid>/actions/...
        parts = topic.split("/")
        if len(parts) >= 5 and parts[1] == "remoteapp" and parts[2] == "tv":
            return f"/remoteapp/mobile/{parts[4]}/"
        return "/remoteapp/mobile/cid/"

    def _issue_tokens(self) -> dict[str, Any]:
        self._issued_counter += 1
        acc = f"issued_access_{self._issued_counter}"
        ref = f"issued_refresh_{self._issued_counter}"
        self.valid_access_tokens.add(acc)
        self.valid_refresh_tokens.add(ref)
        return {
            "accesstoken": acc,
            "accesstoken_time": 1700000000,
            "accesstoken_duration_day": 2,
            "refreshtoken": ref,
            "refreshtoken_time": 1700000000,
            "refreshtoken_duration_day": 30,
        }

    def _on_client_publish(self, topic: str, payload: str) -> None:
        mobile = self._mobile_base(topic)
        broadcast = "/remoteapp/mobile/broadcast/"

        if topic.endswith(("/actions/vidaa_app_connect", "/actions/authentication")):
            self.push(f"{mobile}ui_service/data/authentication", '{"result": 1}')
            return

        if topic.endswith("/actions/authenticationcode"):
            data = json.loads(payload or "{}")
            accepted = str(data.get("authNum")) == str(int(self.expected_pin))
            self.push(f"{mobile}ui_service/data/authenticationcode", json.dumps({"result": 1 if accepted else 0}))
            if accepted and self.early_tokenissuance:
                self.push(f"{mobile}platform_service/data/tokenissuance", self._issue_tokens())
            return

        if topic.endswith("/data/gettoken"):
            tokens = self._issue_tokens()
            self.push(f"{mobile}platform_service/data/tokenissuance", tokens)
            return

        if topic.endswith("/actions/sourcelist"):
            self.push(f"{mobile}ui_service/data/sourcelist", self.sources)
            return

        if topic.endswith("/actions/applist"):
            self.push(f"{mobile}ui_service/data/applist", self.apps)
            return

        if topic.endswith("/actions/gettvinfo"):
            sleep_state = 0 if (self.in_standby or not self.is_awake) else 1
            self.push(
                f"{mobile}platform_service/data/gettvinfo",
                {"brand": self.brand, "fake_sleep": 1, "fake_sleep_state": sleep_state, "uVersion": "U6.1.0"},
            )
            return

        if topic.endswith("/actions/getdeviceinfo"):
            self.push(
                f"{mobile}platform_service/data/getdeviceinfo",
                {"tv_name": "Living Room TV", "model_name": "65U7G", "tv_version": "V1.0", "wlan0": self.mac},
            )
            return

        if topic.endswith("/actions/getvolume"):
            self.push(
                f"{mobile}platform_service/data/getvolume",
                {"volume_type": 0, "volume_value": self.volume, "is_mute": self.muted},
            )
            return

        if topic.endswith("/actions/changevolume"):
            self.volume = int(str(payload).strip())
            self.push(
                f"{broadcast}platform_service/actions/volumechange",
                {"volume_type": 0, "volume_value": self.volume, "is_mute": self.muted},
            )
            return

        if topic.endswith("/actions/sendkey") and payload == "KEY_POWER":
            self.in_standby = not self.in_standby
            self.is_awake = not self.in_standby
            statetype = "fake_sleep_0" if self.in_standby else "fake_sleep_1"
            self.push(
                f"{broadcast}ui_service/state",
                {"statetype": statetype, "sourceid": self.current_source, "sourcename": self.current_source},
            )
            return

        if topic.endswith("/actions/launchapp"):
            data = json.loads(payload or "{}")
            name = data.get("name", "")
            app_id = data.get("appId", "")
            self.current_source = name
            self.push(
                f"{broadcast}ui_service/state",
                {"statetype": "app", "name": name, "appId": app_id, "url": data.get("url", "")},
            )
            return

        if topic.endswith("/actions/changesource"):
            data = json.loads(payload or "{}")
            src = data.get("sourcename") or data.get("sourceid") or "HDMI1"
            self.current_source = src
            self.push(
                f"{broadcast}ui_service/state",
                {"statetype": "sourceswitch", "sourceid": src, "sourcename": src, "displayname": src},
            )

    async def wait_for(self, predicate: Callable[[], bool], timeout: float = 2.0) -> None:
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while not predicate():
            if loop.time() >= deadline:
                raise TimeoutError("Timed out waiting for FakeVidaaTV condition")
            await asyncio.sleep(0.01)


@dataclass
class BoundEntities:
    """All real Home Assistant entities bound to a live VidaaClient for journey testing."""

    entry: Any
    media_player: VidaaMediaPlayer
    remote: VidaaRemote
    active_source: VidaaActiveSourceSensor
    active_app: VidaaActiveAppSensor
    session_status: VidaaSessionStatusSensor
    in_use: VidaaInUseBinarySensor
    mqtt_connected: VidaaMqttConnectedBinarySensor
    audio_only: VidaaAudioOnlySwitch
    all_entities: list[Any]

    async def cleanup(self) -> None:
        for ent in self.all_entities:
            await ent.async_will_remove_from_hass()


def make_journey_hass() -> MagicMock:
    """Create a lightweight HomeAssistant mock supporting background tasks and entity updates."""
    hass = MagicMock()
    hass.loop = asyncio.get_running_loop()
    hass.data = {}
    hass.config = MagicMock()
    hass.config.config_dir = "/tmp"
    hass.config.path = MagicMock(side_effect=lambda *parts: str(Path("/tmp", *parts)))
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *args: func(*args))
    hass.config_entries = MagicMock()
    hass.config_entries.async_entries = MagicMock(return_value=[])
    hass.config_entries.async_update_entry = MagicMock(
        side_effect=lambda entry, **kw: (
            setattr(entry, "data", MappingProxyType(kw["data"])) if "data" in kw else None,
            setattr(entry, "options", MappingProxyType(kw["options"])) if "options" in kw else None,
        )
    )
    hass.config_entries.async_reload = AsyncMock(return_value=True)

    def _create_bg_task(coro: Any, name: str = "") -> asyncio.Task[Any]:
        return asyncio.create_task(coro, name=name)

    hass.async_create_background_task = MagicMock(side_effect=_create_bg_task)
    return hass


def make_journey_entry(
    *,
    ip: str = "192.168.1.100",
    mac: str = "e8:51:77:aa:bb:cc",
    brand: str = "his",
    auth_profile: str = "modern",
    options: dict[str, Any] | None = None,
) -> Any:
    """Build a realistic ConfigEntry-like object using MappingProxyType."""
    entry = MagicMock()
    entry.entry_id = "journey_entry_1"
    entry.domain = DOMAIN
    entry.title = "Living Room TV"
    entry.unique_id = mac
    entry.data = MappingProxyType(
        {
            CONF_IP_ADDRESS: ip,
            CONF_MAC_ADDRESS: mac,
            CONF_BRAND: brand,
            CONF_AUTH_PROFILE: auth_profile,
            CONF_USE_SSL: False,
            CONF_MODEL: "65U7G",
        }
    )
    entry.options = MappingProxyType(options or {})
    entry.async_start_reauth = MagicMock()
    return entry


async def bind_tv_entities(client: VidaaClient, entry: Any, hass: Any) -> BoundEntities:
    """Instantiate and attach all real integration entities to ``client`` and ``entry``."""
    mp = VidaaMediaPlayer(client, entry)
    remote = VidaaRemote(client, entry)
    active_source = VidaaActiveSourceSensor(client, entry)
    active_app = VidaaActiveAppSensor(client, entry)
    session_status = VidaaSessionStatusSensor(client, entry)
    in_use = VidaaInUseBinarySensor(client, entry)
    mqtt_connected = VidaaMqttConnectedBinarySensor(client, entry)
    audio_only = VidaaAudioOnlySwitch(client, entry)

    entities = [mp, remote, active_source, active_app, session_status, in_use, mqtt_connected, audio_only]
    for ent in entities:
        ent.hass = hass
        ent.entity_id = f"test.{ent.unique_id}"
        ent.async_write_ha_state = MagicMock()
        ent.schedule_update_ha_state = MagicMock()
        await ent.async_added_to_hass()

    return BoundEntities(
        entry=entry,
        media_player=mp,
        remote=remote,
        active_source=active_source,
        active_app=active_app,
        session_status=session_status,
        in_use=in_use,
        mqtt_connected=mqtt_connected,
        audio_only=audio_only,
        all_entities=entities,
    )
