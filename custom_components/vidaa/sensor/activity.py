"""Active application and input source sensors for VIDAA Smart TV."""

from __future__ import annotations

from .active_app import VidaaActiveAppSensor, _format_input_app_label
from .active_source import VidaaActiveSourceSensor

__all__ = [
    "HisenseVidaaActiveAppSensor",
    "HisenseVidaaActiveSourceSensor",
    "VidaaActiveAppSensor",
    "VidaaActiveSourceSensor",
    "_format_input_app_label",
]

HisenseVidaaActiveAppSensor = VidaaActiveAppSensor
HisenseVidaaActiveSourceSensor = VidaaActiveSourceSensor
