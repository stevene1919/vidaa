# 📚 VIDAA Smart TV Integration Documentation Index

Welcome to the technical documentation library for the **VIDAA Smart TV Integration for Home Assistant**.

This directory contains in-depth documentation covering installation, networking, SSL certificates, protocol reverse-engineering, custom automations, and UI dashboard cards.

---

## 📖 Documentation Directory

| Document | Topic | Description |
| :--- | :--- | :--- |
| [**`quick_start_beginners.md`**](quick_start_beginners.md) | **🔰 Beginner's Quick Start** | 2-minute, zero-jargon setup guide for first-time users (browser `.apk`/`.p12` upload and pairing). |
| [**`parameters.md`**](parameters.md) | **Configuration, Diagnostics & Debugging** | Complete reference for all Config Flow and Options Flow parameters, built-in diagnostic entities, and Home Assistant debug logging/diagnostics procedures. |
| [**`power_and_standby_settings.md`**](power_and_standby_settings.md) | **TV Power & Standby** | Optimal TV settings across VIDAA versions (U4–U8, 2024+), two-tier standby architecture, and preventing volatile token wipes with HDMI sources. |
| [**`protocol_architecture.md`**](protocol_architecture.md) | **Protocol & Cryptography** | Complete technical breakdown of the VIDAA MQTT protocol, UPnP/DLNA LAN control, 64-bit XOR masks, challenge-response pairing, and multi-brand OEM ecosystem. |
| [**`certificates.md`**](certificates.md) | **SSL & Certificates** | Guide for configuring mutual TLS (mTLS), recommended file locations (`/config/ssl/`), file naming conventions, and PKCS#12 (`.p12`/`.pfx`) automatic extraction. |
| [**`network_requirements.md`**](network_requirements.md) | **Networking & Firewall** | Port requirements (`36669`, `38400`, `18400`, `9`), isolated IoT VLAN firewall rules, subnet Wake-on-LAN routing, and mDNS/SSDP discovery prerequisites. |
| [**`services_and_automations.md`**](services_and_automations.md) | **Services & Automations** | Comprehensive reference for integration actions (`send_key`, `launch_app`, `set_picture_setting`, `set_sound_setting`, `send_text_input`) with copy-paste YAML automation recipes. |
| [**`mqtt_bridge.md`**](mqtt_bridge.md) | **Home Assistant MQTT Bridge** | Optional bidirectional MQTT bridge for publishing normalized TV state/info and controlling the TV from Node-RED, scripts, or external tools. |
| [**`installation_advanced.md`**](installation_advanced.md) | **Advanced Installation & Lifecycle** | Direct Git cloning, submodules, tracking beta branches, venv setup, air-gapped VLAN installs, and clean uninstallation. |
| [**`lovelace_cards.md`**](lovelace_cards.md) | **Dashboard UI Cards** | Lovelace UI dashboard designs, custom TV remote controller cards, and media playback widgets. |
| [**`cli_tools.md`**](cli_tools.md) | **CLI Diagnostics Tool** | Guide for using the standalone `test_client.py` utility and zero-setup `diag.sh` runner to test reachability, TLS handshakes, UPnP, and pairing without running Home Assistant. |
| [**`compatibility_matrix.md`**](compatibility_matrix.md) | **TV & Projector Compatibility Matrix** | Community-reported models, firmware builds, chipsets, auth/TLS setups, and known firmware limitations. |
| [**`screenshots.md`**](screenshots.md) | **Visual Showcase** | Gallery of integration screenshots, entity platform views, and categorized options menus. |
| [**`troubleshooting.md`**](troubleshooting.md) | **Troubleshooting & Error Reference** | Action error resolution table, standby wake issues, pairing/token recovery, and network connectivity diagnostics. |

---

## 🧭 Recommended Reading Paths

### 🚀 Getting Started & Setup
1. [**`quick_start_beginners.md`**](quick_start_beginners.md) — 2-minute quick start for beginners (browser `.apk`/`.p12` upload and pairing).
2. [**`certificates.md`**](certificates.md) — Advanced certificate reference for custom PEM keypairs and OpenSSL commands.
3. [**`network_requirements.md`**](network_requirements.md) — Verify that your Home Assistant instance and TV can communicate across ports and VLANs.
4. [**`power_and_standby_settings.md`**](power_and_standby_settings.md) — Configure your TV to prevent auto-standby token wipes when HDMI devices sleep.

### 🎮 Customization & Automations
1. [**`parameters.md`**](parameters.md) — Fine-tune Wake-on-LAN, source filtering, remote key delays/repeats, picture/sound entities, and the MQTT Bridge in the Options Flow.
2. [**`services_and_automations.md`**](services_and_automations.md) — Explore available services, key aliases, and automation patterns for movie modes, sleep timers, and game console input switching.
3. [**`mqtt_bridge.md`**](mqtt_bridge.md) — Publish normalized TV state and accept commands over Home Assistant's MQTT broker (with optional MQTT Auto-Discovery).
4. [**`lovelace_cards.md`**](lovelace_cards.md) — Copy pre-built TV remote and media dashboard cards into your Lovelace views.

### 🔬 Troubleshooting & Protocol Internals
1. [**`parameters.md#5-home-assistant-debugging--diagnostics-guide`**](parameters.md#5-home-assistant-debugging--diagnostics-guide) — Enable real-time debug logging via `switch.<tv>_debug_logging` or `logger`, download sanitized HA diagnostics, and trigger repairs.
2. [**`cli_tools.md`**](cli_tools.md) — Use `test_client.py ping`, `upnp`, and `test-ssl` to diagnose connection, network, clock drift, or authentication issues directly from terminal.
3. [**`protocol_architecture.md`**](protocol_architecture.md) — Understand how the multi-tier auth cascade, UPnP LAN control, token persistence, and MQTT topic routing operate under the hood.
