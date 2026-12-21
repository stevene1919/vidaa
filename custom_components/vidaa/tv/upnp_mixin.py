"""UPnP and DLNA control delegation mixin for VidaaClient."""

from __future__ import annotations

from typing import Any

from ..protocol._types import _ClientAttrBase


class TvUpnpMixin(_ClientAttrBase):
    """Delegator mixin forwarding UPnP AV and volume calls to internal upnp client."""

    async def async_upnp_get_volume(self) -> int | None:
        """Retrieves master volume level (0-100) via UPnP RenderingControl."""
        return await self.upnp.async_get_volume()

    async def async_upnp_set_volume(self, volume: int) -> bool:
        """Sets master volume level (0-100) via UPnP RenderingControl."""
        return await self.upnp.async_set_volume(volume)

    async def async_upnp_get_mute(self) -> bool | None:
        """Retrieves master mute status via UPnP RenderingControl."""
        return await self.upnp.async_get_mute()

    async def async_upnp_set_mute(self, mute: bool) -> bool:
        """Sets master mute status (True/False) via UPnP RenderingControl."""
        return await self.upnp.async_set_mute(mute)

    async def async_upnp_get_transport_info(self) -> dict[str, str] | None:
        """Retrieves playback transport info (PLAYING, STOPPED, etc.) via UPnP AVTransport."""
        return await self.upnp.async_get_transport_info()

    async def async_upnp_set_av_transport_uri(self, uri: str, metadata: str = "") -> bool:
        """Sets active media URI via UPnP AVTransport SetAVTransportURI."""
        return await self.upnp.async_set_av_transport_uri(uri, metadata)

    async def async_upnp_play(self, speed: str = "1") -> bool:
        """Starts UPnP AVTransport playback."""
        return await self.upnp.async_play(speed)

    async def async_upnp_stop(self) -> bool:
        """Stops UPnP AVTransport playback."""
        return await self.upnp.async_stop()

    async def async_upnp_play_uri(self, uri: str, metadata: str = "") -> bool:
        """Casts a media URI via UPnP AVTransport (SetAVTransportURI + Play)."""
        return await self.upnp.async_play_uri(uri, metadata)

    async def async_upnp_probe(self) -> dict[str, Any] | None:
        """Probes UPnP endpoint for fast sub-second reachability and status."""
        return await self.upnp.async_probe()
