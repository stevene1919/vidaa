# 📡 Home Assistant MQTT Bridge

The **VIDAA Smart TV** integration includes an optional, built-in **MQTT Bridge** powered by Home Assistant's native `mqtt` integration. It lets external tools read normalized TV state and optionally control the TV over plain MQTT — without dealing with VIDAA's TLS client certificates, dynamic PIN pairing, or rolling tokens.

---

## 💡 Why Use the MQTT Bridge? (And When You Don't Need It)

### When you probably don't need it
- **Standard Home Assistant usage:** If you only control your TV with Home Assistant dashboards, automations, scripts, or Voice/Assist, leave the bridge **disabled** (the default). The integration already connects directly to your TV over local push and exposes native Home Assistant entities (`media_player`, `remote`, sensors, switches, etc.).

### When it is worth enabling
- **Node-RED & external automation engines:** Subscribe directly to `vidaa/<tv>/state` or `vidaa/<tv>/volume` with standard `mqtt in` / `mqtt out` nodes—no Home Assistant API tokens or WebSocket nodes required.
- **Wall panels & ESPHome / openHASP / NSPanel displays:** Lightweight microcontrollers and touchscreens can subscribe to retained `availability`, `power`, `volume`, and `source` topics and publish simple commands like `toggle` or `+5`.
- **Scripts, Stream Decks & CLI tools:** Trigger TV actions (or launch apps and switch inputs in one batch JSON payload) with a single `mosquitto_pub` call from any machine on your LAN.
- **Secondary smart home hubs:** Share normalized TV state and capabilities (`sources`, `apps`) with another hub on your network without re-implementing VIDAA's TLS certificate and PIN-pairing protocol.

---

## ✅ Prerequisites

1. Home Assistant's built-in **MQTT** integration (`mqtt`) must be configured and connected to your broker (for example, Mosquitto). If `vidaa` loads before `mqtt` finishes starting, the bridge automatically starts as soon as `mqtt` loads.
2. In **Settings → Devices & Services → VIDAA Smart TV → Configure**, open **📡 MQTT Bridge** (the menu item is hidden automatically when Home Assistant's MQTT integration is not set up).

---

## ⚙️ Configuration Options

| Option | Default | Description |
| :--- | :--- | :--- |
| **Enable MQTT Bridge** (`enable_mqtt`) | `false` | Enables publishing TV availability, normalized state JSON, and device capabilities to your Home Assistant MQTT broker. |
| **Base Topic Prefix** (`mqtt_topic_prefix`) | `vidaa/<tv_slug>` | Base MQTT topic prefix for this TV (for example, `vidaa/living_room_tv`). Must be unique across all configured VIDAA TVs and must not contain spaces, `//`, or MQTT wildcards (`+` or `#`). |
| **Allow Remote Control via MQTT** (`mqtt_allow_commands`) | `false` | Subscribes to `<prefix>/set` and `<prefix>/set/<action>` so external tools can control the TV. |
| **Publish Individual State Topics** (`mqtt_individual_topics`) | `false` | In addition to `<prefix>/state` JSON, publishes scalar retained topics for `power`, `volume`, `muted`, `source`, `app`, `channel`, `picture_mode`, and `sound_mode`. |
| **Publish Home Assistant MQTT Discovery** (`mqtt_discovery`) | `false` | Publishes retained Home Assistant MQTT Discovery config payloads (`homeassistant/<component>/<node_id>/<object_id>/config`) so secondary Home Assistant instances or compatible hubs can auto-discover the TV. |

---

## 📤 Published Topics (Read-Only State)

All state topics are **retained** and deduplicated so unchanged updates are not repeatedly published.

| Topic | Retained | Payload |
| :--- | :--- | :--- |
| `<prefix>/availability` | Yes | `online` when connected, `offline` when disconnected, unloaded, or Home Assistant stops. |
| `<prefix>/state` | Yes | JSON snapshot containing `power`, `state`, `volume`, `muted`, `source`, `source_id`, `connected_device`, `app`, `app_id`, `channel`, `channel_number`, `program`, `picture_mode`, `sound_mode`, `backlight`, `brightness`, `contrast`, `hdr_mode`, `audio_format`, `audio_output`, `sleep_timer`, and `hotel_mode`. |
| `<prefix>/info` | Yes | JSON metadata containing `name`, `manufacturer`, `model`, `firmware`, `brand`, `ip`, `sources` (available inputs), and `apps` (installed apps). |
| `<prefix>/<key>` *(optional)* | Yes | Scalar values for `power`, `volume`, `muted`, `source`, `app`, `channel`, `picture_mode`, and `sound_mode` when **Publish Individual State Topics** is enabled. |
| `<prefix>/command_result` | No | Command feedback JSON (`{"command":"volume","status":"ok"}` or `{"command":"source","status":"error","error":"..."}`) when **Allow Remote Control via MQTT** is enabled. |
| `<prefix>/get` *(subscribed)* | No | Read-only trigger topic: publishing any non-retained message immediately re-publishes `availability`, `state`, `info`, and (if enabled) individual scalar topics. Send `"poll"` or `"refresh"` to also query live TV state first when connected. |

> [!TIP]
> **Automatic Broker Reconnect Sync:** When Home Assistant reconnects to your MQTT broker (for example after a Mosquitto restart), the bridge automatically clears its deduplication cache and re-publishes `availability`, `discovery` (if enabled), `state`, and `info`.

---

## 🔍 Home Assistant MQTT Auto-Discovery (Opt-In)

When **Publish Home Assistant MQTT Discovery** (`mqtt_discovery`) is enabled, the bridge publishes retained Home Assistant discovery payloads under `homeassistant/<component>/<node_id>/<object_id>/config` (with `node_id` derived from the config entry, e.g. `vidaa_<entry_id>`):

- **Always published (read-only sensors):** `sensor` entities for `state`, `source`, `app`, and `channel` (reading `<prefix>/state` via `value_template`, sharing `device` metadata and `<prefix>/availability`).
- **When `mqtt_allow_commands` is `false`:** Read-only `binary_sensor` (`power`, `muted`) and `sensor` (`volume`).
- **When `mqtt_allow_commands` is `true`:** Interactive `switch` (`power`, `mute`), `number` (`volume`, `0`–`100`), plus `select` entities for `source` and `app` populated from `<prefix>/info` (automatically refreshed when sources or apps update).
- **Clean teardown:** Disabling `mqtt_discovery` or `enable_mqtt` in **Configure → MQTT Bridge** automatically publishes empty retained payloads to clear previously published discovery topics from the broker.

---

## 📥 Subscribed Command Topics (Opt-In)

When **Allow Remote Control via MQTT** is enabled, the bridge subscribes to `<prefix>/set` and `<prefix>/set/+`.

### Single-Action Topics (`<prefix>/set/<action>`)

| Action | Example Payloads | Notes |
| :--- | :--- | :--- |
| `power` | `on`, `off`, `toggle` | `on` uses your configured Wake-on-LAN / custom Turn-On trigger. |
| `volume` | `25`, `up`, `down`, `+5`, `-5` | Absolute `0`–`100` or relative step. |
| `mute` | `on`, `off`, `toggle` | Idempotent `on`/`off`. |
| `media` | `play`, `pause`, `stop`, `next`, `previous` | Transport controls (`next`/`previous` step channels on Live TV or skip tracks in apps). |
| `audio_only` | `on`, `off` | Toggles Audio-Only (screen off) mode on supported TVs. |
| `source` | `HDMI 1`, `TV` | Automatically wakes the TV first if it is off. |
| `app` | `YouTube` or `{"app_id":"...","url":"..."}` | Matches by name, ID, or deep-link URL; wakes TV first if off. |
| `key` | `home`, `KEY_OK`, `up`, `back` | Supports all VIDAA key aliases. |
| `key_sequence` | `["home","down","ok"]` or `home,down,ok` | Uses your configured remote inter-key delay (up to 50 keys). |
| `channel` | `701` | Sends numeric digits (up to 10 digits) followed by `KEY_OK`. |
| `text` | `hello` or `{"text":"hello","action":"replace"}` | Sends virtual keyboard text input (`insert`, `replace`, or `clear`). |
| `picture_mode` | `Cinema Day` | TV must be on and support MQTT picture menus. |
| `sound_mode` | `Theatre` | TV must be on and support MQTT sound menus. |
| `backlight` / `brightness` / `contrast` | `0`–`100` | TV must be on and support MQTT picture menus. |

### Batch JSON Commands (`<prefix>/set`)

Send a JSON object to `<prefix>/set` to execute multiple actions in deterministic order (`power` first, then `source`/`app`/`channel`/`volume`/`mute`/`media`/settings/keys). When `power: "on"` is combined with other keys while the TV is off, the bridge waits for the TV to finish waking before running the remaining commands:

```json
{"power": "on", "source": "HDMI 1", "volume": 20}
```

### Examples (`mosquitto_pub`)

```bash
# Power on and switch to HDMI 1 in one batch command
mosquitto_pub -h 192.168.1.10 -t "vidaa/living_room_tv/set" \
  -m '{"power":"on","source":"HDMI 1","volume":20}'

# Adjust volume up by 5
mosquitto_pub -h 192.168.1.10 -t "vidaa/living_room_tv/set/volume" -m "+5"

# Launch YouTube
mosquitto_pub -h 192.168.1.10 -t "vidaa/living_room_tv/set/app" -m "YouTube"
```

---

## 🔒 Safety & Security

- **Retained commands are ignored:** Any command published with the MQTT `retain` flag set is ignored so a stale message on the broker cannot wake or control your TV after a restart.
- **No token or credential leakage:** Only normalized TV state and non-sensitive device info are published. Internal TV authentication tokens, passwords, MAC addresses, and `client_id` values are never exposed.
- **Non-fatal isolation:** External MQTT broker outages are logged without disconnecting or reloading the TV integration.
