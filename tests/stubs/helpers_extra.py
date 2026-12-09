"""Extended mock stubs for Home Assistant helper modules (trigger, service_info, event, aiohttp_client)."""

from __future__ import annotations

import asyncio
import sys
import types
from unittest.mock import MagicMock


def register_extra_helpers(helpers: types.ModuleType) -> None:
    """Register trigger, service_info, event, and aiohttp_client helper stubs."""
    # helpers.trigger
    trigger_mod = types.ModuleType("homeassistant.helpers.trigger")
    DATA_PLUGGABLE_ACTIONS = "pluggable_actions"

    class Trigger:
        def __init__(self, hass, config):
            self._hass = hass
            self._config = config

        @classmethod
        async def async_validate_complete_config(cls, hass, config):
            return config

        @classmethod
        async def async_validate_config(cls, hass, config):
            return config

        async def async_attach_runner(self, run_action, did_not_trigger=None):
            return lambda: None

    class TriggerConfig:
        def __init__(self, options=None):
            self.options = options or {}

    class PluggableAction:
        def __init__(self, update=None):
            self._update = update
            self._registered_key = None
            self._hass = None

        def __bool__(self):
            if not self._hass or not self._registered_key:
                return False
            reg = self._hass.data.get(DATA_PLUGGABLE_ACTIONS, {})
            entry = reg.get(self._registered_key)
            return bool(entry and entry.get("actions"))

        def async_run_update(self):
            if self._update:
                self._update()

        @staticmethod
        def async_attach_trigger(hass, trigger, action, variables):
            reg = hass.data.setdefault(DATA_PLUGGABLE_ACTIONS, {})
            key = tuple(sorted(trigger.items()))
            entry = reg.setdefault(key, {"actions": []})
            action_item = (action, variables)
            entry["actions"].append(action_item)

            def _remove():
                if action_item in entry["actions"]:
                    entry["actions"].remove(action_item)

            return _remove

        def async_register(self, hass, trigger):
            self._hass = hass
            self._registered_key = tuple(sorted(trigger.items()))
            reg = hass.data.setdefault(DATA_PLUGGABLE_ACTIONS, {})
            reg.setdefault(self._registered_key, {"actions": []})

            def _remove():
                self._registered_key = None

            return _remove

        async def async_run(self, hass, context=None):
            if not self._registered_key:
                return
            reg = hass.data.get(DATA_PLUGGABLE_ACTIONS, {})
            entry = reg.get(self._registered_key)
            if entry and entry.get("actions"):
                for action, variables in list(entry["actions"]):
                    try:
                        res = action(variables, context)
                    except TypeError:
                        res = action(variables)
                    if asyncio.iscoroutine(res):
                        await res

    trigger_mod.Trigger = Trigger
    trigger_mod.TriggerConfig = TriggerConfig
    trigger_mod.TriggerActionRunner = MagicMock
    trigger_mod.TriggerNotTriggeredReporter = MagicMock
    trigger_mod.TriggerActionType = MagicMock
    trigger_mod.TriggerInfo = MagicMock
    trigger_mod.PluggableAction = PluggableAction
    helpers.trigger = trigger_mod
    sys.modules["homeassistant.helpers.trigger"] = trigger_mod

    # helpers.service_info.ssdp & zeroconf
    service_info = types.ModuleType("homeassistant.helpers.service_info")
    ssdp = types.ModuleType("homeassistant.helpers.service_info.ssdp")

    class SsdpServiceInfo:
        def __init__(
            self, ssdp_usn=None, ssdp_st=None, ssdp_location=None, ssdp_headers=None, upnp=None, ssdp_udn=None
        ):
            self.ssdp_usn = ssdp_usn
            self.ssdp_st = ssdp_st
            self.ssdp_location = ssdp_location
            self.ssdp_headers = ssdp_headers or {}
            self.upnp = upnp or {}
            self.ssdp_udn = ssdp_udn

    ssdp.SsdpServiceInfo = SsdpServiceInfo
    service_info.ssdp = ssdp
    sys.modules["homeassistant.helpers.service_info.ssdp"] = ssdp

    zeroconf_info = types.ModuleType("homeassistant.helpers.service_info.zeroconf")

    class ZeroconfServiceInfo:
        def __init__(
            self,
            host=None,
            port=None,
            hostname=None,
            type=None,
            name=None,
            properties=None,
            ip_address=None,
            ip_addresses=None,
        ):
            self.host = host or ip_address
            self.port = port
            self.hostname = hostname
            self.type = type
            self.name = name
            self.properties = properties or {}
            self.ip_address = ip_address or host
            self.ip_addresses = ip_addresses or ([self.ip_address] if self.ip_address else [])

    zeroconf_info.ZeroconfServiceInfo = ZeroconfServiceInfo
    service_info.zeroconf = zeroconf_info
    sys.modules["homeassistant.helpers.service_info.zeroconf"] = zeroconf_info

    helpers.service_info = service_info
    sys.modules["homeassistant.helpers.service_info"] = service_info

    # helpers.event
    event = types.ModuleType("homeassistant.helpers.event")

    def async_track_time_interval(hass, action, interval):
        return lambda: None

    event.async_track_time_interval = async_track_time_interval
    helpers.event = event
    sys.modules["homeassistant.helpers.event"] = event

    # helpers.aiohttp_client
    aiohttp_client = types.ModuleType("homeassistant.helpers.aiohttp_client")

    def async_get_clientsession(hass=None, verify_ssl=True):
        return MagicMock()

    aiohttp_client.async_get_clientsession = async_get_clientsession
    helpers.aiohttp_client = aiohttp_client
    sys.modules["homeassistant.helpers.aiohttp_client"] = aiohttp_client
