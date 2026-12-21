"""Mock stubs for Home Assistant helper modules."""

from __future__ import annotations

import sys
import types
from unittest.mock import MagicMock

from tests.stubs.helpers_extra import register_extra_helpers

if "homeassistant" not in sys.modules:
    ha = types.ModuleType("homeassistant")
    sys.modules["homeassistant"] = ha
else:
    ha = sys.modules["homeassistant"]

helpers = types.ModuleType("homeassistant.helpers")
helpers.__path__ = []

# helpers.service
service_module = types.ModuleType("homeassistant.helpers.service")
service_module.async_set_service_schema = MagicMock()
helpers.service = service_module
sys.modules["homeassistant.helpers.service"] = service_module

# helpers.entity
entity_module = types.ModuleType("homeassistant.helpers.entity")


class Entity:
    _attr_has_entity_name = True
    _attr_should_poll = False

    def schedule_update_ha_state(self):
        pass

    def async_write_ha_state(self):
        pass

    def async_on_remove(self, func):
        pass

    @property
    def unique_id(self):
        return getattr(self, "_attr_unique_id", None)

    @property
    def entity_registry_enabled_default(self):
        return getattr(self, "_attr_entity_registry_enabled_default", True)


entity_module.Entity = Entity
helpers.entity = entity_module
sys.modules["homeassistant.helpers.entity"] = entity_module

# helpers.selector
selector = types.ModuleType("homeassistant.helpers.selector")


class NumberSelector:
    def __init__(self, config):
        self.config = config

    def __call__(self, data):
        return data


class NumberSelectorConfig:
    def __init__(self, **kwargs):
        self.config = kwargs


class NumberSelectorMode:
    SLIDER = "slider"
    BOX = "box"


class SelectSelector:
    def __init__(self, config):
        self.config = config

    def __call__(self, data):
        return data


class SelectSelectorConfig:
    def __init__(self, **kwargs):
        self.config = kwargs


class SelectSelectorMode:
    DROPDOWN = "dropdown"


class SelectOptionDict(dict):
    def __init__(self, value, label):
        super().__init__(value=value, label=label)


class FileSelector:
    def __init__(self, config=None):
        self.config = config

    def __call__(self, data):
        return data


class FileSelectorConfig:
    def __init__(self, **kwargs):
        self.config = kwargs


class TextSelector:
    def __init__(self, config=None):
        self.config = config

    def __call__(self, data):
        return data


class TextSelectorConfig:
    def __init__(self, **kwargs):
        self.config = kwargs


class TextSelectorType:
    TEXT = "text"


selector.NumberSelector = NumberSelector
selector.NumberSelectorConfig = NumberSelectorConfig
selector.NumberSelectorMode = NumberSelectorMode
selector.SelectSelector = SelectSelector
selector.SelectSelectorConfig = SelectSelectorConfig
selector.SelectSelectorMode = SelectSelectorMode
selector.SelectOptionDict = SelectOptionDict
selector.FileSelector = FileSelector
selector.FileSelectorConfig = FileSelectorConfig
selector.TextSelector = TextSelector
selector.TextSelectorConfig = TextSelectorConfig
selector.TextSelectorType = TextSelectorType
helpers.selector = selector
sys.modules["homeassistant.helpers.selector"] = selector

# helpers.device_registry
device_registry = types.ModuleType("homeassistant.helpers.device_registry")


class DeviceInfo(dict):
    def __init__(self, **kwargs):
        super().__init__(**kwargs)

    def __setitem__(self, key, value):
        raise TypeError(f"DeviceInfo[{key!r}] item assignment is deprecated; pass fields to DeviceInfo(...) instead")

    def update(self, *args, **kwargs):
        raise TypeError("DeviceInfo.update() is deprecated; pass fields to DeviceInfo(...) instead")


def format_mac(mac: str) -> str:
    clean = mac.replace("-", ":").lower()
    parts = clean.split(":")
    return ":".join(f"{p:>02}" for p in parts)


class DeviceEntry:
    def __init__(self, id="test_device_id", name="Hisense TV", name_by_user=None, config_entries=None):
        self.id = id
        self.name = name
        self.name_by_user = name_by_user
        self.config_entries = config_entries or []


device_registry.DeviceEntry = DeviceEntry
device_registry.DeviceInfo = DeviceInfo
device_registry.CONNECTION_NETWORK_MAC = "mac"
device_registry.format_mac = format_mac
device_registry.async_get = MagicMock()
helpers.device_registry = device_registry
sys.modules["homeassistant.helpers.device_registry"] = device_registry

# helpers.entity_platform
entity_platform = types.ModuleType("homeassistant.helpers.entity_platform")
AddEntitiesCallback = MagicMock
entity_platform.AddEntitiesCallback = AddEntitiesCallback
helpers.entity_platform = entity_platform
sys.modules["homeassistant.helpers.entity_platform"] = entity_platform

# helpers.entity_registry
entity_registry = types.ModuleType("homeassistant.helpers.entity_registry")


def async_get(hass):
    return MagicMock()


entity_registry.async_get = async_get
helpers.entity_registry = entity_registry
sys.modules["homeassistant.helpers.entity_registry"] = entity_registry

# helpers.area_registry
area_registry = types.ModuleType("homeassistant.helpers.area_registry")
area_registry.async_get = MagicMock()
helpers.area_registry = area_registry
sys.modules["homeassistant.helpers.area_registry"] = area_registry

# helpers.issue_registry
issue_registry = types.ModuleType("homeassistant.helpers.issue_registry")


class IssueSeverity:
    CRITICAL = "critical"
    ERROR = "error"
    WARNING = "warning"


def async_create_issue(*args, **kwargs):
    pass


def async_delete_issue(*args, **kwargs):
    pass


issue_registry.IssueSeverity = IssueSeverity
issue_registry.async_create_issue = async_create_issue
issue_registry.async_delete_issue = async_delete_issue
helpers.issue_registry = issue_registry
sys.modules["homeassistant.helpers.issue_registry"] = issue_registry

# helpers.config_validation
cv = types.ModuleType("homeassistant.helpers.config_validation")


def config_entry_only_config_schema(domain):
    return lambda val: val


def empty_config_schema(domain):
    return lambda val: val


def ensure_list(val):
    return val if isinstance(val, list) else [val]


cv.config_entry_only_config_schema = config_entry_only_config_schema
cv.empty_config_schema = empty_config_schema
cv.ensure_list = ensure_list
cv.entity_ids = lambda val: val
cv.string = lambda val: str(val)
helpers.config_validation = cv
sys.modules["homeassistant.helpers.config_validation"] = cv

# helpers.typing
typing_mod = types.ModuleType("homeassistant.helpers.typing")
typing_mod.ConfigType = dict
helpers.typing = typing_mod
sys.modules["homeassistant.helpers.typing"] = typing_mod

# helpers.automation
automation_mod = types.ModuleType("homeassistant.helpers.automation")


def move_top_level_schema_fields_to_options(complete_config, schema_dict):
    return complete_config


automation_mod.move_top_level_schema_fields_to_options = move_top_level_schema_fields_to_options
helpers.automation = automation_mod
sys.modules["homeassistant.helpers.automation"] = automation_mod

register_extra_helpers(helpers)

ha.helpers = helpers
sys.modules["homeassistant.helpers"] = helpers
