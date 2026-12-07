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

BRAND_OPTIONS: list[SelectOptionDict] = [
    {"value": "auto", "label": "Auto Detect (Recommended)"},
    {"value": "his", "label": "Hisense"},
    {"value": "tos", "label": "Toshiba"},
    {"value": "loe", "label": "Loewe"},
    {"value": "tpv", "label": "TPV / Philips / AOC"},
    {"value": "shp", "label": "Sharp"},
    {"value": "jvc", "label": "JVC"},
    {"value": "sch", "label": "Schneider"},
    {"value": "aka", "label": "Akai"},
    {"value": "bek", "label": "Beko"},
    {"value": "tel", "label": "Telefunken"},
    {"value": "bus", "label": "Bush"},
    {"value": "vic", "label": "Vizio"},
    {"value": "phi", "label": "Philco"},
    {"value": "nob", "label": "Noblex"},
    {"value": "san", "label": "Sansei"},
    {"value": "rca", "label": "RCA"},
    {"value": "sin", "label": "Sinotec"},
    {"value": "ves", "label": "Vestel"},
    {"value": "bra", "label": "Brandt"},
    {"value": "met", "label": "Metz"},
    {"value": "lei", "label": "Leica"},
    {"value": "tpo", "label": "TOPTRO"},
]

BRAND_PROFILES: dict[str, str] = {opt["value"]: opt["label"] for opt in BRAND_OPTIONS}

BRAND_SELECTOR = (
    selector.SelectSelector(
        selector.SelectSelectorConfig(
            options=BRAND_OPTIONS,
            mode=selector.SelectSelectorMode.DROPDOWN,
            translation_key="brand",
        )
    )
    if selector is not None
    else None
)

GENERIC_MANUFACTURERS: set[str] = {
    "",
    "smarttv",
    "smart tv",
    "smarttv.com",
    "http://www.smarttv.com",
    "https://www.smarttv.com",
    "unknown",
}

BRAND_MAP: dict[str, str] = {
    "his": "Hisense",
    "hisense": "Hisense",
    "tos": "Toshiba",
    "toshiba": "Toshiba",
    "loe": "Loewe",
    "loewe": "Loewe",
    "tpv": "TPV",
    "philips": "Philips",
    "aoc": "AOC",
    "shp": "Sharp",
    "sharp": "Sharp",
    "jvc": "JVC",
    "sch": "Schneider",
    "schneider": "Schneider",
    "aka": "Akai",
    "akai": "Akai",
    "bek": "Beko",
    "beko": "Beko",
    "tel": "Telefunken",
    "telefunken": "Telefunken",
    "bus": "Bush",
    "bush": "Bush",
    "vic": "Vizio",
    "vizio": "Vizio",
    "phi": "Philco",
    "philco": "Philco",
    "nob": "Noblex",
    "noblex": "Noblex",
    "san": "Sansei",
    "sansei": "Sansei",
    "ilo": "iLo",
    "pio": "Pioneer",
    "pioneer": "Pioneer",
    "sei": "Seiki",
    "seiki": "Seiki",
    "ton": "Tonomac",
    "tonomac": "Tonomac",
    "psc": "Panasonic",
    "panasonic": "Panasonic",
    "sma": "Smart",
    "qua": "Quantum",
    "quantum": "Quantum",
    "adi": "Admiral",
    "admiral": "Admiral",
    "rca": "RCA",
    "sin": "Sinotec",
    "sinotec": "Sinotec",
    "ves": "Vestel",
    "vestel": "Vestel",
    "bra": "Brandt",
    "brandt": "Brandt",
    "met": "Metz",
    "metz": "Metz",
    "lei": "Leica",
    "leica": "Leica",
    "tpo": "TOPTRO",
    "toptro": "TOPTRO",
}

BRAND_CODE_MAP: dict[str, str] = {
    "his": "his",
    "hisense": "his",
    "tos": "tos",
    "toshiba": "tos",
    "loe": "loe",
    "loewe": "loe",
    "tpv": "tpv",
    "philips": "tpv",
    "aoc": "tpv",
    "shp": "shp",
    "sharp": "shp",
    "jvc": "jvc",
    "sch": "sch",
    "schneider": "sch",
    "aka": "aka",
    "akai": "aka",
    "bek": "bek",
    "beko": "bek",
    "tel": "tel",
    "telefunken": "tel",
    "bus": "bus",
    "bush": "bus",
    "vic": "vic",
    "vizio": "vic",
    "phi": "phi",
    "philco": "phi",
    "nob": "nob",
    "noblex": "nob",
    "san": "san",
    "sansei": "san",
    "ilo": "ilo",
    "pio": "pio",
    "pioneer": "pio",
    "sei": "sei",
    "seiki": "sei",
    "ton": "ton",
    "tonomac": "ton",
    "psc": "psc",
    "panasonic": "psc",
    "sma": "sma",
    "qua": "qua",
    "quantum": "qua",
    "adi": "adi",
    "admiral": "adi",
    "rca": "rca",
    "sin": "sin",
    "sinotec": "sin",
    "ves": "ves",
    "vestel": "ves",
    "bra": "bra",
    "brandt": "bra",
    "met": "met",
    "metz": "met",
    "lei": "lei",
    "leica": "lei",
    "tpo": "tpo",
    "toptro": "tpo",
}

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
