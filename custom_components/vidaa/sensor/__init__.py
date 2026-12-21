"""Operational and metadata sensors for VIDAA Smart TV."""

from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from ..client import VidaaClient
from ..const import DOMAIN, LEGACY_DOMAIN
from .activity import (
    HisenseVidaaActiveAppSensor,
    HisenseVidaaActiveSourceSensor,
    VidaaActiveAppSensor,
    VidaaActiveSourceSensor,
    _format_input_app_label,
)
from .diagnostic import (
    HisenseVidaaBaseSensor,
    HisenseVidaaClockDriftSensor,
    HisenseVidaaReportedNameSensor,
    HisenseVidaaSessionStatusSensor,
    VidaaBaseSensor,
    VidaaClockDriftSensor,
    VidaaReportedNameSensor,
    VidaaSessionStatusSensor,
)
from .tracking import HisenseVidaaMqttTrackingSensor, VidaaMqttTrackingSensor

if TYPE_CHECKING:
    from .. import VidaaConfigEntry

PARALLEL_UPDATES = 0

__all__ = [
    "HisenseVidaaActiveAppSensor",
    "HisenseVidaaActiveSourceSensor",
    "HisenseVidaaBaseSensor",
    "HisenseVidaaClockDriftSensor",
    "HisenseVidaaMqttTrackingSensor",
    "HisenseVidaaReportedNameSensor",
    "HisenseVidaaSessionStatusSensor",
    "VidaaActiveAppSensor",
    "VidaaActiveSourceSensor",
    "VidaaBaseSensor",
    "VidaaClockDriftSensor",
    "VidaaMqttTrackingSensor",
    "VidaaReportedNameSensor",
    "VidaaSessionStatusSensor",
    "_format_input_app_label",
    "async_setup_entry",
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: VidaaConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up VIDAA sensors based on a config entry."""
    entity_reg = er.async_get(hass)
    for suffix in ("audio_output", "brand_profile", "auth_profile"):
        unique_id = f"{entry.entry_id}_{suffix}"
        for domain in (DOMAIN, LEGACY_DOMAIN):
            if entity_id := entity_reg.async_get_entity_id("sensor", domain, unique_id):
                entity_reg.async_remove(entity_id)

    client: VidaaClient = entry.runtime_data.client
    async_add_entities(
        [
            VidaaSessionStatusSensor(client, entry),
            VidaaReportedNameSensor(client, entry),
            VidaaActiveAppSensor(client, entry),
            VidaaActiveSourceSensor(client, entry),
            VidaaClockDriftSensor(client, entry),
        ]
    )
