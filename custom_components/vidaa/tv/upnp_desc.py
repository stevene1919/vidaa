"""Backwards-compatible re-export shim for ``protocol.upnp_desc``."""

from __future__ import annotations

from ..protocol.upnp_desc import (
    UPNP_DEVICE_NS,
    parse_soap_mute_response,
    parse_soap_transport_info_response,
    parse_soap_volume_response,
    parse_upnp_description_properties,
    parse_upnp_friendly_name,
    parse_upnp_renderer_descriptor,
)

__all__ = [
    "UPNP_DEVICE_NS",
    "parse_soap_mute_response",
    "parse_soap_transport_info_response",
    "parse_soap_volume_response",
    "parse_upnp_description_properties",
    "parse_upnp_friendly_name",
    "parse_upnp_renderer_descriptor",
]
