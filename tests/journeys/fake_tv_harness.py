"""Home Assistant harness helpers for user journey tests."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any
from unittest.mock import AsyncMock, MagicMock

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
