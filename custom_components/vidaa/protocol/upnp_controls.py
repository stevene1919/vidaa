"""UPnP/DLNA RenderingControl, AVTransport, and LanControl SOAP action mixin."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from xml.sax.saxutils import escape

try:
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

_LOGGER = logging.getLogger(__name__)

PATH_RENDERING_CONTROL = "/upnp/control/mingusrcr"
PATH_AV_TRANSPORT = "/upnp/control/mingusavtr"
PATH_LAN_CONTROL = "/upnp/control/hisense_lan_control"

SERVICE_RENDERING_CONTROL = "urn:schemas-upnp-org:service:RenderingControl:1"
SERVICE_AV_TRANSPORT = "urn:schemas-upnp-org:service:AVTransport:1"
SERVICE_LAN_CONTROL = "urn:schemas-upnp-org:service:HisenseLanControl:1"


class UpnpControlsMixin:
    """Mixin providing high-level UPnP SOAP volume, mute, transport, and LanControl calls."""

    if TYPE_CHECKING:

        async def async_send_soap(
            self,
            control_path: str,
            service: str,
            action: str,
            args: str = "",
        ) -> tuple[int, str]: ...

    async def async_get_volume(self) -> int | None:
        """Retrieves master volume level (0-100) via RenderingControl."""
        status, resp_xml = await self.async_send_soap(
            PATH_RENDERING_CONTROL,
            SERVICE_RENDERING_CONTROL,
            "GetVolume",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        if status == 200:
            try:
                root = ET.fromstring(resp_xml)
                vol = root.find(".//CurrentVolume")
                if vol is not None and vol.text and vol.text.isdigit():
                    return int(vol.text)
            except Exception as err:
                _LOGGER.debug("Failed parsing GetVolume XML response: %s", err)
        return None

    async def async_set_volume(self, volume: int) -> bool:
        """Sets master volume level (0-100) via RenderingControl."""
        clamped = max(0, min(100, volume))
        status, _ = await self.async_send_soap(
            PATH_RENDERING_CONTROL,
            SERVICE_RENDERING_CONTROL,
            "SetVolume",
            f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredVolume>{clamped}</DesiredVolume>",
        )
        return status == 200

    async def async_get_mute(self) -> bool | None:
        """Retrieves master mute status via RenderingControl."""
        status, resp_xml = await self.async_send_soap(
            PATH_RENDERING_CONTROL,
            SERVICE_RENDERING_CONTROL,
            "GetMute",
            "<InstanceID>0</InstanceID><Channel>Master</Channel>",
        )
        if status == 200:
            try:
                root = ET.fromstring(resp_xml)
                mute = root.find(".//CurrentMute")
                if mute is not None and mute.text:
                    return mute.text in ("1", "true", "True")
            except Exception as err:
                _LOGGER.debug("Failed parsing GetMute XML response: %s", err)
        return None

    async def async_set_mute(self, mute: bool) -> bool:
        """Sets master mute status (True/False) via RenderingControl."""
        desired = "1" if mute else "0"
        status, _ = await self.async_send_soap(
            PATH_RENDERING_CONTROL,
            SERVICE_RENDERING_CONTROL,
            "SetMute",
            f"<InstanceID>0</InstanceID><Channel>Master</Channel><DesiredMute>{desired}</DesiredMute>",
        )
        return status == 200

    async def async_get_transport_info(self) -> dict[str, str] | None:
        """Retrieves media playback state from AVTransport."""
        status, resp_xml = await self.async_send_soap(
            PATH_AV_TRANSPORT,
            SERVICE_AV_TRANSPORT,
            "GetTransportInfo",
            "<InstanceID>0</InstanceID>",
        )
        if status == 200:
            try:
                root = ET.fromstring(resp_xml)
                state = root.find(".//CurrentTransportState")
                st = root.find(".//CurrentTransportStatus")
                speed = root.find(".//CurrentSpeed")
                return {
                    "state": state.text if state is not None and state.text else "UNKNOWN",
                    "status": st.text if st is not None and st.text else "UNKNOWN",
                    "speed": speed.text if speed is not None and speed.text else "1",
                }
            except Exception as err:
                _LOGGER.debug("Failed parsing GetTransportInfo XML response: %s", err)
        return None

    async def async_set_av_transport_uri(self, uri: str, metadata: str = "") -> bool:
        """Set the active media URI via UPnP AVTransport SetAVTransportURI."""
        escaped_uri = escape(str(uri))
        escaped_meta = escape(str(metadata))
        args = (
            "<InstanceID>0</InstanceID>"
            f"<CurrentURI>{escaped_uri}</CurrentURI>"
            f"<CurrentURIMetaData>{escaped_meta}</CurrentURIMetaData>"
        )
        status, _ = await self.async_send_soap(
            PATH_AV_TRANSPORT,
            SERVICE_AV_TRANSPORT,
            "SetAVTransportURI",
            args,
        )
        return status == 200

    async def async_play(self, speed: str = "1") -> bool:
        """Start or resume playback via UPnP AVTransport Play."""
        args = f"<InstanceID>0</InstanceID><Speed>{escape(str(speed))}</Speed>"
        status, _ = await self.async_send_soap(
            PATH_AV_TRANSPORT,
            SERVICE_AV_TRANSPORT,
            "Play",
            args,
        )
        return status == 200

    async def async_stop(self) -> bool:
        """Stop playback via UPnP AVTransport Stop."""
        status, _ = await self.async_send_soap(
            PATH_AV_TRANSPORT,
            SERVICE_AV_TRANSPORT,
            "Stop",
            "<InstanceID>0</InstanceID>",
        )
        return status == 200

    async def async_play_uri(self, uri: str, metadata: str = "") -> bool:
        """Cast a media URI via UPnP AVTransport (SetAVTransportURI followed by Play)."""
        if not uri or not await self.async_set_av_transport_uri(uri, metadata):
            return False
        return await self.async_play()

    async def async_send_lan_control(self, op_class: str, op_type: str, op_para: str = "") -> tuple[int, str]:
        """Sends proprietary LanControlInfo command (available on VIDAA U6+)."""
        args = f"<OpClass>{op_class}</OpClass><OpType>{op_type}</OpType><OpPara>{op_para}</OpPara>"
        return await self.async_send_soap(
            PATH_LAN_CONTROL,
            SERVICE_LAN_CONTROL,
            "LanControlInfo",
            args,
        )
