"""Brand profiles and OEM mapping tables for VIDAA Smart TV."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from homeassistant.helpers.selector import SelectOptionDict

selector: Any
try:
    from homeassistant.helpers import selector
except ImportError:
    selector = None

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
