"""Constants for the VIDAA Smart TV integration."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.helpers.selector import SelectOptionDict

DOMAIN = "vidaa"
LEGACY_DOMAIN = "hisense_vidaa"

CONF_IP_ADDRESS = "ip_address"
CONF_MAC_ADDRESS = "mac_address"
CONF_NAME = "name"
CONF_CERTFILE = "certfile"
CONF_KEYFILE = "keyfile"
CONF_CERT_FILE = "cert_file"
CONF_MANUAL_PATHS = "manual_paths"
CONF_USE_SSL = "use_ssl"
CONF_AUTH_PROFILE = "auth_profile"
CONF_CLIENT_ID = "client_id"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_ACCESS_TOKEN = "access_token"
CONF_ACCESS_TOKEN_TIME = "access_token_time"
CONF_ACCESS_TOKEN_DURATION = "access_token_duration"
CONF_REFRESH_TOKEN = "refresh_token"
CONF_REFRESH_TOKEN_TIME = "refresh_token_time"
CONF_REFRESH_TOKEN_DURATION = "refresh_token_duration"
CONF_MODEL = "model"
CONF_MANUFACTURER = "manufacturer"
CONF_BRAND = "brand"
CONF_SW_VERSION = "sw_version"
CONF_SECONDARY_MAC_ADDRESS = "secondary_mac_address"

CONF_ENABLE_REMOTE = "enable_remote"  # Deprecated: remote platform is now always enabled
CONF_ENABLE_WOL = "enable_wol"
CONF_INCLUDE_APPS_IN_SOURCES = "include_apps_in_sources"
CONF_SOURCES = "sources"
CONF_CHANNEL_PRESETS = "channel_presets"
CONF_ENABLE_MEDIA_CONTROLS = "enable_media_controls"
CONF_ENABLE_CEC_NAMES = "enable_cec_names"
CONF_ENABLE_APP_ICONS = "enable_app_icons"
CONF_ENABLE_PICTURE_CONTROLS = "enable_picture_controls"
CONF_ENABLE_SOUND_CONTROLS = "enable_sound_controls"
CONF_ENABLE_AUDIO_ONLY = "enable_audio_only"
CONF_KEY_DELAY = "key_delay"
CONF_KEY_REPEAT = "key_repeat"
CONF_REFRESH_IN_STANDBY = "refresh_in_standby"
CONF_ENABLE_MQTT = "enable_mqtt"
CONF_MQTT_TOPIC_PREFIX = "mqtt_topic_prefix"
CONF_MQTT_ALLOW_COMMANDS = "mqtt_allow_commands"
CONF_MQTT_INDIVIDUAL_TOPICS = "mqtt_individual_topics"
CONF_MQTT_DISCOVERY = "mqtt_discovery"

DEFAULT_PORT = 36669
DEFAULT_NAME = "VIDAA Smart TV"
DEFAULT_BRAND = "his"
DEFAULT_BRAND_OPTION = "auto"
DEFAULT_TIMEOUT = 10
DEFAULT_WOL_TIMEOUT = 30
DEFAULT_RECONNECT_INTERVAL = 15

DEFAULT_CERT_DIR = "ssl"
DEFAULT_CERT_FILENAME = "hisense.crt"
DEFAULT_KEY_FILENAME = "hisense.key"

DEFAULT_ENABLE_REMOTE = True
DEFAULT_ENABLE_WOL = True
DEFAULT_REFRESH_IN_STANDBY = True
DEFAULT_INCLUDE_APPS_IN_SOURCES = True
DEFAULT_ENABLE_MEDIA_CONTROLS = False
DEFAULT_ENABLE_CEC_NAMES = False
DEFAULT_ENABLE_APP_ICONS = True
DEFAULT_CHANNEL_PRESETS = ""
DEFAULT_ENABLE_PICTURE_CONTROLS = False
DEFAULT_ENABLE_SOUND_CONTROLS = False
DEFAULT_ENABLE_AUDIO_ONLY = False
DEFAULT_KEY_DELAY = 0.2
DEFAULT_KEY_REPEAT = 1
DEFAULT_AUTH_PROFILE = "auto"
DEFAULT_USE_SSL = True
DEFAULT_ENABLE_MQTT = False
DEFAULT_MQTT_TOPIC_PREFIX = "vidaa"
DEFAULT_MQTT_ALLOW_COMMANDS = False
DEFAULT_MQTT_INDIVIDUAL_TOPICS = False
DEFAULT_MQTT_DISCOVERY = False
DEFAULT_MQTT_DISCOVERY_PREFIX = "homeassistant"

CONF_PLAYBACK_DEBOUNCE = "playback_debounce"
DEFAULT_PLAYBACK_DEBOUNCE = 0.5

# Service Names & Attributes
SERVICE_SEND_KEY = "send_key"
SERVICE_SEND_KEY_SEQUENCE = "send_key_sequence"
SERVICE_CHANGE_CHANNEL = "change_channel"
SERVICE_LAUNCH_APP = "launch_app"
SERVICE_SET_PICTURE_SETTING = "set_picture_setting"
SERVICE_SET_SOUND_SETTING = "set_sound_setting"
SERVICE_SEND_TEXT_INPUT = "send_text_input"

ATTR_KEY = "key"
ATTR_REPEAT = "repeat"
ATTR_DELAY = "delay"
ATTR_SEQUENCE = "sequence"
ATTR_CHANNEL = "channel"
ATTR_CONFIRM = "confirm"
ATTR_APP = "app"
ATTR_APP_ID = "app_id"
ATTR_APP_NAME = "app_name"
ATTR_URL = "url"
ATTR_MENU_ID = "menu_id"
ATTR_MENU_VALUE = "menu_value"
ATTR_TEXT = "text"
ATTR_ACTION = "action"

AUTH_PROFILES = {
    "auto": "Auto Detect (Recommended)",
    "modern": "VIDAA 2.0 (Newer Firmware / 2024+)",
    "middle": "VIDAA 1.5 / Middle (3000–3285)",
    "remotenow": "RemoteNOW (Standard / 2018–2023)",
    "legacy": "Legacy Static (Pre-2022 / Static Credentials)",
}

selector: Any
try:
    from homeassistant.helpers import selector
except ImportError:
    selector = None

AUTH_PROFILE_OPTIONS: list[SelectOptionDict] = [
    {"value": "auto", "label": "Auto Detect (Recommended)"},
    {"value": "modern", "label": "VIDAA 2.0 / 2024+ (vidaa_2024)"},
    {"value": "middle", "label": "VIDAA 1.5 / Middle (3000–3285)"},
    {"value": "remotenow", "label": "RemoteNOW / 2018–2023 (standard)"},
    {"value": "legacy", "label": "Legacy Static (Pre-2022 / Static Credentials)"},
]

AUTH_PROFILE_SELECTOR = (
    selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=AUTH_PROFILE_OPTIONS,
            mode=selector.SelectSelectorMode.DROPDOWN,
            translation_key="auth_profile",
        )
    )
    if selector is not None
    else None
)

from .const_brands import (
    BRAND_CODE_MAP as BRAND_CODE_MAP,
    BRAND_MAP as BRAND_MAP,
    BRAND_OPTIONS as BRAND_OPTIONS,
    BRAND_PROFILES as BRAND_PROFILES,
    BRAND_SELECTOR as BRAND_SELECTOR,
    GENERIC_MANUFACTURERS as GENERIC_MANUFACTURERS,
)

POWER_KEYS: frozenset[str] = frozenset(
    {
        "power",
        "power_off",
        "pwr",
        "standby",
        "off",
        "on",
        "key_power",
        "key_wakeup",
        "key_poweron",
        "wakeup",
    }
)
