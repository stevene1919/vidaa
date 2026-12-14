"""Markdown diagnostic report generation for VIDAA TV feature probing."""

from __future__ import annotations

import sys
import time
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from ..protocol.network_utils import format_drift_human, get_arp_mac
from .fingerprint import get_tv_timestamp

if TYPE_CHECKING:
    from ..client import VidaaClient
    from .probe import FeatureProbeResult


def generate_markdown_report(
    ip: str,
    ping_result: dict[str, Any],
    probe_result: FeatureProbeResult | None = None,
    mac: str | None = None,
    version: str = "Unknown",
) -> str:
    """Generate a GitHub Issue compatible Markdown report."""
    dev = ping_result.get("device_info") or {}
    auth_probe = ping_result.get("auth_probe") or {}
    arp_mac = mac or get_arp_mac(ip)

    lines = []
    lines.append("### 📺 Hardware & System Information")
    model_str = dev.get("model_code") or dev.get("model_name") or dev.get("friendly_name") or "Unknown"
    mfg_str = dev.get("manufacturer") or dev.get("brand") or "Hisense"
    fv_str = dev.get("firmware_version") or "N/A"
    lines.append(f"- **TV Model:** {mfg_str} {model_str}")
    if dev.get("model_number"):
        lines.append(f"- **Model Number:** {dev['model_number']}")
    if dev.get("platform"):
        lines.append(
            f"- **VIDAA Platform Indicator:** Platform {dev['platform']} (Voice: {dev.get('voice', 'N/A')}, Transport: {dev.get('transport_protocol', 'N/A')})"
        )
    lines.append(f"- **Discovered Firmware Build:** {fv_str}")
    if arp_mac:
        lines.append(f"- **Discovered MAC (ARP):** `{arp_mac}`")
    if dev.get("mac_wifi"):
        lines.append(f"- **Wi-Fi MAC (UPnP):** `{dev['mac_wifi']}`")
    if dev.get("mac_ethernet"):
        lines.append(f"- **Ethernet MAC (UPnP):** `{dev['mac_ethernet']}`")
    udp = getattr(probe_result, "udp_discovery", None) if probe_result else None
    if udp:
        lines.append(
            f"- **UDP Discovery (Port 36671):** ✅ Responded (`name={udp.get('name')}`, `model={udp.get('model')}`, `mac={udp.get('mac')}`)"
        )
    elif probe_result:
        lines.append("- **UDP Discovery (Port 36671):** ℹ️ No response (Modern VIDAA sets use UPnP/MQTT)")

    if probe_result and getattr(probe_result, "hotel_mode", False):
        lines.append("- **Hotel Mode:** ⚠️ ACTIVE (Source switches and app launches are dropped by TV)")
    elif probe_result:
        lines.append("- **Hotel Mode:** Inactive (Standard operation)")

    probe_mod = sys.modules.get("custom_components.vidaa.tv.probe")
    fn_get_tv_ts: Any = getattr(probe_mod, "get_tv_timestamp", get_tv_timestamp)
    tv_ts = dev.get("tv_timestamp") or fn_get_tv_ts(ip)
    if tv_ts:
        drift = tv_ts - int(time.time())
        drift_str = format_drift_human(drift)
        tv_dt = datetime.fromtimestamp(tv_ts, tz=UTC)
        sync_status = "✅ Synchronized" if abs(drift) < 60 else f"⚠️ Out of sync ({drift_str})"
        lines.append(f"- **Hardware Clock:** `{tv_dt.strftime('%Y-%m-%d %H:%M:%S UTC')}` ({sync_status})")

    lines.append("\n### 📡 Connectivity & TLS Status")
    tcp_status = "✅ OPEN" if ping_result.get("tcp_port_open") else "❌ CLOSED"
    tls_status = "✅ SUCCESS" if ping_result.get("tls_handshake") else "❌ FAILED"
    lines.append(f"- **Port 36669 (TCP):** {tcp_status}")
    lines.append(
        f"- **TLS Handshake:** {tls_status} ({ping_result.get('tls_version') or 'N/A'}, {ping_result.get('cipher') or 'N/A'})"
    )
    cert_presented = ping_result.get("client_cert_presented") or (
        auth_probe.get("client_cert_presented") if isinstance(auth_probe, dict) else False
    )
    cert_desc = (
        f"✅ Presented (`{ping_result.get('certfile')}`)"
        if cert_presented and ping_result.get("certfile")
        else ("✅ Presented" if cert_presented else "⚠️ None Presented (Unauthenticated TLS)")
    )
    lines.append(f"- **Client Certificate:** {cert_desc}")

    lines.append("\n### 🔐 MQTT Authentication Capabilities")
    legacy = auth_probe.get("legacy_static", {})
    std = auth_probe.get("standard_dynamic", {})
    middle = auth_probe.get("middle_dynamic", {})
    modern = auth_probe.get("modern_dynamic", {})

    leg_str = "✅ ACCEPTED (rc=0)" if legacy.get("supported") else f"❌ REJECTED (rc={legacy.get('rc')})"
    std_str = "✅ ACCEPTED (rc=0)" if std.get("supported") else f"❌ REJECTED (rc={std.get('rc')})"
    mid_str = "✅ ACCEPTED (rc=0)" if middle.get("supported") else f"❌ REJECTED (rc={middle.get('rc')})"
    mod_str = "✅ ACCEPTED (rc=0)" if modern.get("supported") else f"❌ REJECTED (rc={modern.get('rc')})"

    brand_tag = dev.get("brand") or "his"
    lines.append(f"- **Legacy Static Auth (`hisenseservice`):** {leg_str}")
    lines.append(f"- **Standard Dynamic Auth (`{brand_tag}$<timestamp>`):** {std_str}")
    lines.append(f"- **Middle Dynamic Auth (`{brand_tag}$<timestamp ^ XOR>` / Standard Salt):** {mid_str}")
    lines.append(f"- **Modern Dynamic Auth (`{brand_tag}$<timestamp ^ XOR>` / Modern Salt):** {mod_str}")

    all_unsupported = (
        not legacy.get("supported")
        and not std.get("supported")
        and not middle.get("supported")
        and not modern.get("supported")
    )
    any_rejected = any(tier.get("rc") == 5 for tier in (legacy, std, middle, modern))

    if all_unsupported and any_rejected:
        if not cert_presented:
            lines.append(
                "\n> [!WARNING]\n"
                "> **All standard authentication profiles rejected (rc=5) — No Client Certificate Presented**:\n"
                "> The TV broker accepted the initial TLS handshake but rejected all MQTT authentication profiles with `rc=5`.\n"
                "> Many VIDAA models (especially UK/European models such as the 75E8QTUK, or TVs with strict broker configuration) "
                "allow TLS negotiation without a client certificate, but will actively reject all MQTT pairing attempts with `rc=5` "
                "(and display a compatibility warning on the TV screen) until a valid client certificate is presented.\n"
                ">\n"
                "> **Next Steps**:\n"
                "> 1. Provide an official client certificate and private key via `--cert <path>` and `--key <path>` (e.g. `hisense.crt` and `hisense.key`).\n"
                "> 2. If you extracted `client_mobile_android.p12` from an official APK bundle, convert it to PEM with OpenSSL using the `-legacy` flag:\n"
                ">    ```bash\n"
                ">    openssl pkcs12 -legacy -in client_mobile_android.p12 -passin pass:186e990688070325a1c4b0ce275d2388 -clcerts -nokeys -out hisense.crt\n"
                ">    openssl pkcs12 -legacy -in client_mobile_android.p12 -passin pass:186e990688070325a1c4b0ce275d2388 -nocerts -nodes -out hisense.key\n"
                ">    ```\n"
                "> 3. Re-run `python3 scripts/test_client.py ping --cert hisense.crt --key hisense.key` to verify if Modern XOR Dynamic Auth is accepted."
            )
        else:
            lines.append(
                "\n> [!WARNING]\n"
                "> **All standard authentication profiles rejected (rc=5)**: The TV broker accepted the TLS handshake and client certificate, but rejected initial MQTT credentials. "
                "This typically indicates the TV is running a newer firmware generation (e.g. VIDAA U7+ / build Q0704+ / App v1.09+) with updated credential hashing or pairing handshakes."
            )

    if ping_result.get("mqtt_rc") is not None:
        stored_str = (
            "✅ ACCEPTED (rc=0)"
            if ping_result.get("mqtt_connected")
            else f"❌ REJECTED (rc={ping_result.get('mqtt_rc')})"
        )
        lines.append(f"- **Stored Credentials Auth:** {stored_str}")

    if probe_result and probe_result.connected:
        lines.append("\n### 🎛️ Feature & Control Capabilities")

        lines.append("#### 🖼️ Dynamic Calibration & Menu Trees")
        if probe_result.picture_settings:
            lines.append(
                "<details><summary><b>✅ Dynamic Picture Settings Discovered</b> (Click to expand)</summary>\n"
            )
            for item in probe_result.picture_settings:
                opts = f" (Options: {', '.join(item.options)})" if item.options else ""
                val = f" [Current: {item.value}]" if item.value is not None else ""
                lines.append(f"- **{item.name}** (ID: `{item.menu_id}`){val}{opts}")
            lines.append("\n</details>")
        else:
            lines.append(
                "- **Picture Settings:** ⚠️ Not exposed over MQTT (Firmware uses internal OSD; dynamic picture mode/sliders not instantiated)"
            )

        if probe_result.sound_settings:
            lines.append("<details><summary><b>✅ Dynamic Sound Settings Discovered</b> (Click to expand)</summary>\n")
            for item in probe_result.sound_settings:
                opts = f" (Options: {', '.join(item.options)})" if item.options else ""
                val = f" [Current: {item.value}]" if item.value is not None else ""
                lines.append(f"- **{item.name}** (ID: `{item.menu_id}`){val}{opts}")
            lines.append("\n</details>")
        else:
            lines.append(
                "- **Sound Settings:** ⚠️ Not exposed over MQTT (Firmware uses internal OSD; dynamic sound mode selects not instantiated)"
            )

        lines.append("\n#### 🎮 Interactive Media & Navigation Controls")
        if probe_result.sources:
            lines.append(
                f"<details><summary><b>🔌 Controllable Input Sources ({len(probe_result.sources)})</b> (Click to expand)</summary>\n"
            )
            for s in probe_result.sources:
                active = " [ACTIVE]" if s.get("is_signal") in ("1", 1, True) or s.get("is_active") else ""
                lines.append(f"- `{s.get('sourceid')}`: **{s.get('sourcename', 'Unknown')}**{active}")
            lines.append("\n</details>")
        else:
            lines.append("- **Input Sources:** 0 discovered")

        if probe_result.apps:
            lines.append(
                f"<details><summary><b>📱 Launchable Smart TV Apps ({len(probe_result.apps)})</b> (Click to expand)</summary>\n"
            )
            lines.extend(
                f"- **{a.get('name') or a.get('appName', 'Unknown')}** (`appId`: `{a.get('appId')}`)"
                for a in probe_result.apps
            )
            lines.append("\n</details>")
        else:
            lines.append("- **Installed Apps:** 0 discovered")

        lines.append("\n#### 📊 Telemetry & Live State Sensors")
        lines.append("- `media_player.<tv>`: Power, Volume, Mute, Source Selection, Media Transport")
        lines.append("- `remote.<tv>`: Fast Direct Remote Key Commands (`KEY_POWER`, `KEY_HOME`, `KEY_BACK`, etc.)")
        lines.append("- `sensor.<tv>_active_source`: Live input tracking")
        lines.append("- `sensor.<tv>_active_app`: Live foreground app tracking")
        lines.append(
            "- `media_player.<tv>` `audio_output` attribute: Live audio output routing (TV Speakers vs ARC/eARC)"
        )
        lines.append("- `sensor.<tv>_session_status`: Token session health & encryption status")
        lines.append("- `binary_sensor.<tv>_mqtt_connected`: Real-time broker connection status")

    lines.append("\n### 📦 Integration Environment")
    lines.append(f"- **Integration Version:** `{version}`")
    lines.append(f"- **Python Version:** `{sys.version.split()[0]}`")

    return "\n".join(lines)


format_probe_results_markdown = generate_markdown_report


def probe_tv_features_and_report(
    client: VidaaClient,
    ping_result: dict[str, Any],
    ip: str,
    mac: str | None = None,
    version: str = "Unknown",
    wait_time: float = 2.5,
    probe_fn: Any = None,
) -> str:
    """Probes TV features and returns a formatted markdown report."""
    if probe_fn is None:
        probe_mod = sys.modules.get("custom_components.vidaa.tv.probe")
        if probe_mod is not None and hasattr(probe_mod, "probe_tv_features"):
            probe_fn = probe_mod.probe_tv_features
        else:
            from .probe import probe_tv_features

            probe_fn = probe_tv_features
    probe_res = probe_fn(client, wait_time=wait_time)
    return generate_markdown_report(
        ip=ip,
        ping_result=ping_result,
        probe_result=probe_res,
        mac=mac,
        version=version,
    )
