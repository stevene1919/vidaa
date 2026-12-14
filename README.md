# VIDAA Smart TV Integration for Home Assistant

<p align="center">
  <a href="README.md"><img src="https://img.shields.io/badge/🇬🇧_English-blue?style=flat-square" alt="English"></a>
  <a href="docs/i18n/README.de.md"><img src="https://img.shields.io/badge/🇩🇪_Deutsch-gray?style=flat-square" alt="Deutsch"></a>
  <a href="docs/i18n/README.it.md"><img src="https://img.shields.io/badge/🇮🇹_Italiano-gray?style=flat-square" alt="Italiano"></a>
  <a href="docs/i18n/README.fr.md"><img src="https://img.shields.io/badge/🇫🇷_Français-gray?style=flat-square" alt="Français"></a>
  <a href="docs/i18n/README.ru.md"><img src="https://img.shields.io/badge/🇷🇺_Русский-gray?style=flat-square" alt="Русский"></a>
  <a href="docs/i18n/README.uk.md"><img src="https://img.shields.io/badge/🇺🇦_Українська-gray?style=flat-square" alt="Українська"></a>
  <a href="docs/i18n/README.zh-CN.md"><img src="https://img.shields.io/badge/🇨🇳_简体中文-gray?style=flat-square" alt="简体中文"></a>
  <a href="docs/i18n/README.es.md"><img src="https://img.shields.io/badge/🇪🇸_Español-gray?style=flat-square" alt="Español"></a>
  <a href="docs/i18n/README.pl.md"><img src="https://img.shields.io/badge/🇵🇱_Polski-gray?style=flat-square" alt="Polski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)
[![Support on Ko-fi](https://img.shields.io/badge/Support%20on-Ko--fi-FF5E5B?style=flat&logo=ko-fi&logoColor=white)](https://ko-fi.com/stevene_)
[![Validate with HACS](https://github.com/stevene1919/vidaa/actions/workflows/validate.yml/badge.svg)](https://github.com/stevene1919/vidaa/actions/workflows/validate.yml)
[![Lint & Verify](https://github.com/stevene1919/vidaa/actions/workflows/lint.yml/badge.svg)](https://github.com/stevene1919/vidaa/actions/workflows/lint.yml)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

A native Home Assistant integration for smart TVs and projectors running **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO, and partner brands).

Connects **directly** to the TV's internal MQTT broker (TLS port `36669`) using client certificates, providing instant local push updates, media player controls, app launching, Wake-on-LAN, and virtual remote navigation without external bridges or cloud dependencies.

<p align="center">
  <img src="https://raw.githubusercontent.com/stevene1919/vidaa/main/assets/screenshots/integration_device.png" alt="VIDAA Smart TV in Home Assistant" width="100%" />
</p>

---

## 🔰 Quick Start (Beginners Guide)

Setting up your TV takes less than 3 minutes across 3 simple steps:

### 1️⃣ Install via Marketplace (HACS)
Click the one-click button below (or search **VIDAA Smart TV** in Marketplace (HACS) → Integrations → Download):

[![Open Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Client Certificates (Native UI Upload or Manual Placement)
VIDAA TVs enforce mutual TLS on port 36669.
- **✨ 1-Click UI Upload (Recommended):** During setup, Home Assistant checks for certificates automatically. If missing, simply upload the official companion app package (`.apk` or `.xapk`), an extracted PKCS#12 keystore (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`), or a combined `.pem` bundle directly from your browser! Home Assistant extracts, validates, and stores the certificates automatically.
- **Manual Placement & Custom Paths:** Alternatively, drop `client_mobile_android.p12`, `El.p12`, `3R.p12`, or `hisense.crt` + `hisense.key` into `/config/ssl/` (auto-detected), or select manual path configuration in the setup dialog.

> [!TIP]
> **Need a step-by-step walkthrough?**  
> See the **[Beginner's Quick Start Guide](docs/quick_start_beginners.md)** for detailed instructions with screenshots and zero terminal commands. (For custom PEM keys and OpenSSL commands, see the [Advanced SSL Guide](docs/certificates.md)).

### 3️⃣ Pair with On-Screen PIN
1. Restart Home Assistant (`Settings` → `System` → `Restart`).
2. Go to **Settings → Devices & Services → Add Integration** and search for **VIDAA Smart TV**.
3. Enter your TV's local IP address (e.g. `192.168.1.50`; DNS hostnames are not supported—use auto-discovery or a static DHCP reservation) and click **Submit**.
4. Type the **4-digit PIN** displayed on your TV screen to complete setup!

> [!IMPORTANT]
> **TV Prerequisite — Enable Smart / Connected Services**:  
> The TV must have **Smart / Connected Services** enabled and the vendor terms of use accepted (`Settings → Support / System → Terms & Conditions / Smart Services`). If left disabled, the TV blocks the on-screen 4-digit PIN dialog from appearing during pairing.  
> *(Privacy Tip: It is completely safe to block the TV from internet/WAN access at your router once paired; local control via Home Assistant operates 100% offline).*

> [!TIP]
> **Diagnostic Baseline — Testing with the Official Mobile App**:  
> If the 4-digit PIN never appears or pairing fails, test pairing with the official **VIDAA** companion app ([iOS App Store](https://apps.apple.com/us/app/vidaa/id1526408639) or [Google Play Store](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). If the official app also fails to connect or display a PIN, check that Smart Services are accepted on the TV. *Remember to force-close the mobile app before pairing in Home Assistant to avoid session conflicts!*

---

## 📺 Supported TV Brands & Models

This integration officially supports **any smart TV running VIDAA OS** (pairing via **4-Digit Screen PIN**):

- 📺 **Hisense** (U6, U7, U8, UX, A6, A7 series — U4 to U8, 2018 to 2026+ builds)
- 📺 **Toshiba** (C350, M550, Z670 VIDAA editions)
- 📺 **Loewe** (We. SEE, stellar VIDAA OS series)
- 📺 **Philips / TPV** (OLED, The One, PUS series running VIDAA OS)
- 📺 **Sharp & JVC** (Aquos & Smart TV VIDAA editions)
- 📽️ **TOPTRO** (FreeStyle & portable smart projectors running VIDAA OS)
- *...and other licensed VIDAA OS partner brands.*

> 💡 **Universal Architecture**: All VIDAA OS devices share the same internal broker and certificate authority (`RemoteCA`). The integration features **zero-configuration auto-detection** (querying UPnP `<modelDescription>` on port 38400 or certificate filename hints) to resolve your TV or projector brand, apply the correct security salt, and configure the proper manufacturer in Home Assistant's Device Registry. See the **[Complete OEM Brand Reference Matrix](docs/protocol_architecture.md#-multi-brand-vidaa-os-ecosystem--oem-licensing)** for the full table of all 22+ supported partner brands.

> [!NOTE]
> **VIDAA OS vs Android TV / Google TV**:
> This integration is specifically for televisions powered by **VIDAA OS** (embedded Linux).
> If your TV or projector runs **Android TV** or **Google TV** (such as North American Hisense Android models, Sony, TCL, Chromecast, or NVIDIA Shield):
> - **Basic Remote Control**: Use Home Assistant's core [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/) integration for standard directional navigation and volume control.
> - **Advanced Control & Diagnostics**: Check out [**ADB mDNS**](https://github.com/stevene1919/adb_mdns/) for direct OS shell access (`dumpsys`, `am`), dynamic HDMI-CEC input discovery, real-time on-screen keyboard detection, hardware SoC health sensors (CPU/RAM/storage), and reboot-proof dynamic mDNS tracking.

---

## ✨ Features

- **100% Local LAN Control (`iot_class: local_push`)**: Connects directly to the TV's hardware MQTT broker over your local network with **zero cloud dependencies**, zero external API calls, and full support for isolated IoT VLANs (WAN blocked). All cryptographic authentication logic is implemented in **100% native Python** with zero compiled binary dependencies.
- **Seamless Browser Certificate & App Uploader**: Upload official vendor `.apk`/`.xapk` packages, PKCS#12 bundles (`.p12`/`.pfx`), or combined `.pem` files directly through the Home Assistant web interface with automatic in-memory extraction, password decryption, brand auto-hinting, and zero terminal or Samba setup required.
- **Local Push Updates**: Instant feedback for power state, volume, mute, source input, and active app.
- **Media Player Platform**: Full power toggle, volume stepping, input source switcher, dynamic app artwork, deep linking, and configurable media transport controls. Exposes `MediaPlayerDeviceClass.TV` for native Apple HomeKit and iOS Control Center virtual remote integration. Includes interactive **Media Browser** (`media_player.browse_media` for apps, inputs, and **Live Channels** populated from configured presets or tuned channels), **Media Search** (`media_player.search_media` for dashboards and Assist/Voice), **UPnP `AVTransport` media casting** (`play_media` for HTTP URLs and `media-source://` items such as TTS announcements), **context-aware track controls** (steps channels on Live TV, skips tracks on apps/HDMI), channel name tuning via `play_media`, and user-customizable source list filtering (`CONF_SOURCES`).
- **Device Automations & Triggers (`device_trigger`)**: Intercepts `media_player.turn_on` via standard Home Assistant `PluggableAction` (`vidaa.turn_on`), enabling custom power-on sequences (smart plugs, relays, IR blasters) with automatic fallback to native WoL and MQTT power keys, plus UI device triggers for **Active app changed**, **Input source changed** (with optional target filter), **MQTT connection lost**, and **MQTT connection restored**.
- **Dedicated Remote Platform**: Fast key command dispatching, key aliases (`home`, `menu`, `back`, `ok`, etc.), configurable repeat counts, inter-key delay options, and **Remote Activity Tracking** (`RemoteEntityFeature.ACTIVITY` exposing current active app with `remote.turn_on(activity=...)` support).
- **Picture & Display Adjustments (`number` & `select`)**: Fine-tune Backlight, Brightness, and Contrast slider entities (0–100), dynamically discover disabled-by-default **Color** and **Sharpness** sliders when reported by TV menu probes, and switch Picture Modes (`Standard`, `Cinema Day`, `Cinema Night`, `Dynamic`, `Sports`, `Game`, `Filmmaker Mode`) dynamically.
- **Sound Mode & Calibration (`select` & `number`)**: Switch real-time TV sound equalizer modes (`Standard`, `Theatre`, `Music`, `Speech`, `Late Night`, `Sports`) and expose disabled-by-default **Bass** and **Treble** sliders when reported by TV sound menu probes. Audio output routing (`TV Speakers` vs `ARC / eARC`) is exposed as the `audio_output` attribute on the media player.
- **Subnet Wake-on-LAN**: Reliable, multi-burst WoL magic packet dispatching across dual-NIC and VLAN networks.
- **Optional Bidirectional MQTT Bridge**: Expose normalized TV state/info, optional **Home Assistant MQTT Auto-Discovery** (`mqtt_discovery`), and optional remote control topics (`<prefix>/set`, `<prefix>/set/<action>`) through Home Assistant's built-in MQTT integration for Node-RED, secondary HA instances, scripts, and external dashboards ([MQTT Bridge Guide](docs/mqtt_bridge.md)).
- **Tabbed Options Flow**: Beautiful, categorized options menu (`Power & Network`, `Playback & Sources`, `Entities & Remote Controls`, `Connection & Security`, and `MQTT Bridge` when HA MQTT is active) for adjusting settings without re-pairing.

---

## 📚 Complete Documentation & Guides

For deep technical details, configuration parameters, and dashboard templates, refer to the dedicated documentation library:

| Guide | Description |
| :--- | :--- |
| 🔰 **[Beginner's Quick Start Guide](docs/quick_start_beginners.md)** | 2-minute, zero-jargon setup guide for first-time users (browser drag-and-drop upload and pairing). |
| ⚙️ **[Configuration & Options Parameters](docs/parameters.md)** | Complete reference for all initial setup fields and Options Flow parameters across all tabs. |
| ⚡ **[TV Power, Standby & Network Settings](docs/power_and_standby_settings.md)** | Model settings (VIDAA U4–U8, 2024+), two-tier standby architecture, and preventing token loss. |
| 📱 **[Lovelace Remote Cards & Dashboards](docs/lovelace_cards.md)** | Australian EN2G30H 12-app remote, Classic FTA, Button Card, and Android TV Card templates. |
| 🛠️ **[Services & Automation Examples](docs/services_and_automations.md)** | Ready-to-use YAML automations for movie modes, picture/sound toggling, and keyboard input. |
| 📡 **[Home Assistant MQTT Bridge](docs/mqtt_bridge.md)** | Optional bidirectional MQTT state publishing and remote control for Node-RED and external tools. |
| 🔒 **[Advanced SSL Certificate Setup](docs/certificates.md)** | Mutual TLS file placement, filename matrix, custom PEM keypairs, and OpenSSL reference. |
| 🌐 **[Network & Wake-on-LAN Requirements](docs/network_requirements.md)** | 100% local LAN architecture, UPnP LAN control, IoT VLAN rules, and reliable wired WoL setup. |
| 🧪 **[CLI Testing & Diagnostic Tools](docs/cli_tools.md)** | Standalone [`scripts/test_client.py`](scripts/test_client.py) and zero-setup [`scripts/diag.sh`](scripts/diag.sh) command-line tool reference. |
| 🔬 **[Protocol & Cryptographic Architecture](docs/protocol_architecture.md)** | Reverse-engineered UPnP LAN control, XOR bitmasks, token lifecycles, and multi-brand ecosystem. |
| 🛠️ **[Advanced Installation & Lifecycle](docs/installation_advanced.md)** | Git cloning, submodules, air-gapped VLAN installs, and clean uninstallation. |
| 🩺 **[Troubleshooting & Error Reference](docs/troubleshooting.md)** | Diagnostic procedures, error recovery, pairing resets, and action error resolutions. |
| 🖼️ **[Screenshots & UI Gallery](docs/screenshots.md)** | Full visual tour of device controls, media player dialogs, source dropdowns, and option menus. |

---

## ⚡ Integration Actions & Services

The integration exposes dedicated Home Assistant actions for automations, scripts, and dashboard buttons:
- **Remote Navigation & Playback**: `send_key`, `send_key_sequence` (multi-key sequences with delays), and `change_channel` (direct numeric live TV channel tuning).
- **App Launching**: `launch_app` (by name, app ID, or video deep-link URL).
- **Picture & Sound Modes**: `set_picture_setting` and `set_sound_setting` (direct hardware mode changes).
- **Virtual Keyboard**: `send_text_input` (inject search queries into onscreen inputs).

> For copy-paste YAML automation recipes, key tables, and service parameters, see the **[Services & Automations Guide](docs/services_and_automations.md)**.

---

## 🛠️ Diagnostics & CLI Utilities

Standalone CLI tools ([`scripts/test_client.py`](scripts/test_client.py) and the zero-setup [`scripts/diag.sh`](scripts/diag.sh) runner) are available to test network reachability, verify TLS certificates, probe TV capabilities, and generate pre-formatted report blocks for GitHub issues without running Home Assistant. See the **[CLI Testing & Diagnostic Tools Guide](docs/cli_tools.md)**.

---

## 📋 Roadmap & Backlog

See [`TODO.md`](TODO.md) for active development items, planned enhancements, and feature requests.

---

## 🌟 Other Integrations

- 📺 [**ADB mDNS - Android Debug Bridge**](https://github.com/stevene1919/adb_mdns/): For smart TVs or streaming boxes running Android TV / Google TV. While Home Assistant's core integration covers basic remote keys, ADB mDNS unlocks advanced capabilities over native TLS 1.3 Wireless Debugging—including full shell execution, dynamic HDMI-CEC device discovery, keyboard active sensing, hardware telemetry, and reboot-proof dynamic mDNS tracking.

---

## ☕ Support the Project

If this integration makes your smart home better or saved you hours of troubleshooting, consider supporting continued reverse-engineering, maintenance, and new features:

<p align="center">
  <a href="https://ko-fi.com/stevene_" target="_blank">
    <img src="https://storage.ko-fi.com/cdn/kofi3.png?v=3" height="44" style="border:0px;height:44px;" alt="Buy Me A Coffee at ko-fi.com" />
  </a>
</p>

---

## 🤝 Credits & Acknowledgments

This integration is an independent implementation built upon foundational protocol reverse-engineering research and documentation by the open-source smart home community (including `mqtt-hisensetv` and community research into the Hisense RemoteNOW and VIDAA MQTT protocol).
