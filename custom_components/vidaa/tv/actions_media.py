"""TV volume actions for VIDAA Smart TV."""

from __future__ import annotations

import logging

from ..protocol._types import _ClientAttrBase

_LOGGER = logging.getLogger(__name__)


async def async_set_volume(client: _ClientAttrBase, volume: int) -> bool:
    """Sets the absolute volume on the TV (0–100) asynchronously."""
    if client.connected and client.mqtt_client:
        return await client.async_publish(f"{client.topics.platform}actions/changevolume", str(volume))
    return False


class TvMediaActionsMixin(_ClientAttrBase):
    """Mixin providing volume control actions."""

    async def async_set_volume(self, volume: int) -> bool:
        """Sets the absolute volume on the TV (0–100) asynchronously."""
        return await async_set_volume(self, volume=volume)
