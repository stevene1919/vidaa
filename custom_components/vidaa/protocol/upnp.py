"""Asynchronous UPnP/DLNA LAN control client for VIDAA Smart TV.

Provides zero-certificate local volume, mute, playback state tracking,
and fast device reachability probing via UPnP RenderingControl and AVTransport.
"""

from __future__ import annotations

import asyncio
import logging
from typing import Any

try:
    import defusedxml.ElementTree as ET
except ImportError:
    import xml.etree.ElementTree as ET

import aiohttp

from ..tv.upnp_desc import parse_upnp_description_properties
from .upnp_controls import (
    PATH_AV_TRANSPORT,
    PATH_LAN_CONTROL,
    PATH_RENDERING_CONTROL,
    SERVICE_AV_TRANSPORT,
    SERVICE_LAN_CONTROL,
    SERVICE_RENDERING_CONTROL,
    UpnpControlsMixin,
)

__all__ = [
    "CANDIDATE_UPNP_PORTS",
    "DEFAULT_UPNP_PORT",
    "PATH_AV_TRANSPORT",
    "PATH_LAN_CONTROL",
    "PATH_RENDERING_CONTROL",
    "SERVICE_AV_TRANSPORT",
    "SERVICE_LAN_CONTROL",
    "SERVICE_RENDERING_CONTROL",
    "SOAP_ENVELOPE",
    "HisenseUpnpClient",
    "VidaaUpnpClient",
]

_LOGGER = logging.getLogger(__name__)

DEFAULT_UPNP_PORT = 38400
CANDIDATE_UPNP_PORTS = (38400, 18400)

SOAP_ENVELOPE = (
    '<?xml version="1.0" encoding="utf-8"?>'
    '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
    's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/">'
    "<s:Body>"
    '<u:{action} xmlns:u="{service}">'
    "{args}"
    "</u:{action}>"
    "</s:Body>"
    "</s:Envelope>"
)


class VidaaUpnpClient(UpnpControlsMixin):
    """Asynchronous client for VIDAA OS Smart TV UPnP / DLNA endpoints."""

    def __init__(
        self,
        host: str,
        port: int = DEFAULT_UPNP_PORT,
        session: aiohttp.ClientSession | None = None,
        timeout: float = 2.0,
    ) -> None:
        """Initializes the UPnP client."""
        self.host = host
        self.port = port
        self._session = session
        self._timeout = timeout
        self._owns_session = False
        self._active_port: int | None = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Returns the active ClientSession or creates a managed one."""
        if self._session is None or self._session.closed:
            self._session = aiohttp.ClientSession()
            self._owns_session = True
        return self._session

    async def close(self) -> None:
        """Closes the underlying session if owned."""
        if self._owns_session and self._session and not self._session.closed:
            await self._session.close()
            await asyncio.sleep(0.05)

    def _candidate_ports(self) -> list[int]:
        """Return candidate UPnP ports, trying the last active port first."""
        if self._active_port is not None:
            return [self._active_port, *(p for p in CANDIDATE_UPNP_PORTS if p != self._active_port)]
        return list(CANDIDATE_UPNP_PORTS)

    async def async_probe(self) -> dict[str, Any] | None:
        """Probes candidate UPnP ports and returns basic device info if alive."""
        session = await self._get_session()
        ports_to_try = self._candidate_ports()
        for port in ports_to_try:
            url = f"http://{self.host}:{port}/MediaServer/rendererdevicedesc.xml"
            try:
                async with session.get(url, timeout=aiohttp.ClientTimeout(total=self._timeout)) as resp:
                    if resp.status == 200:
                        text = await resp.read()
                        root = ET.fromstring(text.decode("utf-8", errors="ignore"))
                        ns = {"d": "urn:schemas-upnp-org:device-1-0"}
                        fn = root.find(".//d:friendlyName", ns)
                        mn = root.find(".//d:modelName", ns)
                        friendly = fn.text if fn is not None else "VIDAA TV"
                        model = mn.text if mn is not None else "Renderer"
                        self._active_port = port
                        return {
                            "is_alive": True,
                            "port": port,
                            "friendly_name": friendly,
                            "model_name": model,
                        }
            except Exception as err:
                _LOGGER.debug("UPnP probe on %s:%s failed: %s", self.host, port, err)
        return None

    async def async_get_tv_timestamp(self, timeout: float = 2.0) -> int | None:
        """Fetches the live timestamp from the TV's UPnP HTTP Date header asynchronously."""
        import email.utils

        session = await self._get_session()
        ports_to_try = self._candidate_ports()
        for port in ports_to_try:
            url = f"http://{self.host}:{port}/MediaServer/rendererdevicedesc.xml"
            try:
                async with session.get(
                    url,
                    headers={"User-Agent": "HisenseVIDAAClient/1.0"},
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    date_str = resp.headers.get("Date")
                    if date_str:
                        dt = email.utils.parsedate_to_datetime(date_str)
                        self._active_port = port
                        return int(dt.timestamp())
            except Exception as err:
                _LOGGER.debug(
                    "Could not fetch TV clock from HTTP Date header on %s:%s: %s",
                    self.host,
                    port,
                    err,
                )
        return None

    async def async_get_device_fingerprint(self, timeout: float = 2.0) -> dict[str, Any]:
        """Queries UPnP/DLNA XML descriptors asynchronously across candidate ports."""
        info: dict[str, Any] = {
            "friendly_name": None,
            "model_name": None,
            "model_number": None,
            "manufacturer": None,
            "serial_number": None,
            "presentation_url": None,
            "upnp_port": None,
            "brand": None,
            "model": None,
            "platform": None,
            "vidaa_support": None,
            "voice": None,
            "transport_protocol": None,
            "mac_wifi": None,
            "mac_ethernet": None,
            "model_description": None,
        }
        session = await self._get_session()
        ports_to_try = self._candidate_ports()
        for port in ports_to_try:
            url = f"http://{self.host}:{port}/MediaServer/rendererdevicedesc.xml"
            try:
                async with session.get(
                    url,
                    headers={"User-Agent": "HisenseVIDAAClient/1.0"},
                    timeout=aiohttp.ClientTimeout(total=timeout),
                ) as resp:
                    if resp.status == 200:
                        content = await resp.read()
                        root = ET.fromstring(content.decode("utf-8", errors="ignore"))
                        ns = {"d": "urn:schemas-upnp-org:device-1-0"}
                        device = root.find(".//d:device", ns)
                        if device is not None:
                            for tag, key in (
                                ("friendlyName", "friendly_name"),
                                ("modelName", "model_name"),
                                ("modelNumber", "model_number"),
                                ("manufacturer", "manufacturer"),
                                ("serialNumber", "serial_number"),
                                ("presentationURL", "presentation_url"),
                            ):
                                el = device.find(f"d:{tag}", ns)
                                if el is not None and el.text:
                                    info[key] = el.text.strip()

                            desc_el = device.find("d:modelDescription", ns)
                            if desc_el is not None and desc_el.text:
                                raw_desc = desc_el.text.strip()
                                info["model_description"] = raw_desc
                                props = parse_upnp_description_properties(raw_desc)
                                if "macWifi" in props:
                                    info["mac_wifi"] = props["macWifi"]
                                elif "mac" in props:
                                    info["mac_wifi"] = props["mac"]
                                elif "network_device" in props:
                                    info["mac_wifi"] = props["network_device"]
                                if "macEthernet" in props:
                                    info["mac_ethernet"] = props["macEthernet"]
                                for prop_key in (
                                    "brand",
                                    "model",
                                    "platform",
                                    "vidaa_support",
                                    "voice",
                                    "transport_protocol",
                                ):
                                    if prop_key in props:
                                        info[prop_key] = props[prop_key]

                            info["upnp_port"] = port
                            self._active_port = port
                            return info
            except Exception as err:
                _LOGGER.debug(
                    "Could not fetch UPnP descriptor on %s:%s: %s",
                    self.host,
                    port,
                    err,
                )
        return info

    async def async_send_soap(
        self,
        control_path: str,
        service: str,
        action: str,
        args: str = "",
    ) -> tuple[int, str]:
        """Dispatches a SOAP action across candidate UPnP ports."""
        ports = (
            self._candidate_ports()
            if self._active_port is not None or self.port == DEFAULT_UPNP_PORT
            else [self.port, *(p for p in CANDIDATE_UPNP_PORTS if p != self.port)]
        )
        headers = {
            "Content-Type": 'text/xml; charset="utf-8"',
            "SOAPAction": f'"{service}#{action}"',
            "User-Agent": "HisenseVIDAAClient/1.0",
        }
        data = SOAP_ENVELOPE.format(action=action, service=service, args=args).encode("utf-8")
        session = await self._get_session()
        last_err = ""
        for port in ports:
            url = f"http://{self.host}:{port}{control_path}"
            try:
                async with session.post(
                    url, headers=headers, data=data, timeout=aiohttp.ClientTimeout(total=self._timeout)
                ) as resp:
                    text = await resp.text()
                    self._active_port = port
                    return resp.status, text
            except (TimeoutError, aiohttp.ClientError) as err:
                _LOGGER.debug("UPnP SOAP error on %s (%s): %s", url, action, err)
                last_err = str(err)
            except Exception as err:
                _LOGGER.warning("Unexpected UPnP error on %s (%s): %s", url, action, err)
                return 0, str(err)
        return 0, last_err


# Backwards-compatible alias during migration
HisenseUpnpClient = VidaaUpnpClient
