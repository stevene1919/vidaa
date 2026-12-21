# 📺 TV & Projector Compatibility Matrix

This matrix summarizes **community-reported TVs and projectors** from GitHub issues, including tested firmware builds, chipsets, authentication/TLS requirements, and known firmware-level limitations.

> [!NOTE]
> Models not listed here may still work out of the box with **Auto Detect** (`auth_profile: auto`, `brand: auto`). If you test a new model or firmware, feel free to share your **Probe Capabilities** notification or `./scripts/diag.sh --probe` output in a GitHub issue.

---

## 1. Reported Devices & Firmware Matrix

### Hisense TVs

| Model (Reported ID) | VIDAA / Era | Chipset | Firmware Build(s) | Auth & TLS Setup | Known Behavior & Limitations | Issue |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`H43B7100`** | VIDAA U3/U4 | — | — | `legacy` over TLS (`36669`), **no client cert** | Standby & wake-up detected via `volumechange` (`v3.6.0+`). | [#71](https://github.com/stevene1919/vidaa/issues/71) |
| **`50A6101EE`** | Legacy (`MSD6886`) | `mstar6886` (`MSD6886`) | `V1001.01.00a.P0219` | `legacy` static (`his`), TLS (`36669`) | Core controls work; requires `gettvstate` query on connect so Active App sensor updates (`v3.7.0+`). | [#87](https://github.com/stevene1919/vidaa/issues/87) |
| **Hisense `MSD6886` (VIDAA 5.x)** | VIDAA 5.x | `MSD6886` | `V0000.01.00F.P0220` | `auto` (`his`), TLS (`36669`) | Core controls & WoL work; TV responds to WoL immediately even during `fake_sleep` standby (fixed in `v3.7.0-beta.2` to skip WoL while MQTT is connected, avoiding a double-toggle). | [#89](https://github.com/stevene1919/vidaa/issues/89) |
| **`58A53FXVT`** | Modern | — | — | `auto` (`his`), mTLS (`36669`) | Core controls & WoL work. Physical remote presses in third-party apps / screen-off do not broadcast over MQTT. | Owner test unit |
| **`65U69GEVS` (`65U7HQ`)** | VIDAA U6 | — | `V0000.06.21U.N1023` | `auto` (`his`), mTLS (`36669`) | Core controls work. Physical remote pause/play in third-party apps (YouTube/Netflix) and audio-only toggle do not broadcast over MQTT. | [#80](https://github.com/stevene1919/vidaa/issues/80) |
| **`65U7GEVS`** | VIDAA U6 | — | `V0000.06.12K.N1213` | `auto`, mTLS (`36669`) | Core controls and SPDIF (Optical) audio output selection work. | [#57](https://github.com/stevene1919/vidaa/issues/57) |
| **`43A60LEVS`** | VIDAA U6/U9 | `MTK9603` | `V0004.09.60A.Q0707` / `V0000.09.60A.Q0707` | `auto`, mTLS (`36669`) | Core controls work. `Picture Menu: Unsupported (0 items)`, `Sound Menu: Unsupported (0 items)` (Phoenix loopback APIs are not bridged to MQTT). | [#78](https://github.com/stevene1919/vidaa/issues/78) |
| **`65UR8SAU` (`65U77SAVS_01`)** | VIDAA 9.5 (2026) | `MTK9655` (`VD9655O_GL`) | `V0000.09.62M.Q0921` (`V01.09.62M.Q0921`) | `auto` (`his`), TLSv1.2 + mTLS (`36669`) | Core controls and ARC/eARC `volume_up`/`volume_down` work (`volume_set` does not apply over ARC). `Picture Menu: Unsupported (0 items)`, `Sound Menu: Unsupported (0 items)`. | [#82](https://github.com/stevene1919/vidaa/issues/82) |
| **`55Q7SE` (`55Q70SEVS_25`)** | VIDAA 9 | `MTK9618` | `V0000.09.60C.Q0516` | `auto`, mTLS (`36669`) | Core controls work; power-on state sync fixed in `v3.6.0+`. | [#76](https://github.com/stevene1919/vidaa/issues/76) |
| **`55U75LEVS`** | VIDAA 9 | — | `V0000.09.60D` | `auto` (`his`), mTLS (`client_mobile_android`) | Media player & controls work; MQTT toast/notification action has no effect. | [#54](https://github.com/stevene1919/vidaa/issues/54) |
| **`85E70QEVS`** | VIDAA 9 | — | `V0000.09.60V` | `auto`, mTLS (`36669`) | Core controls work; `remote_launcher` Home app reporting fixed. | [#58](https://github.com/stevene1919/vidaa/issues/58) |
| **`65U70QEVS`** | VIDAA 9 | — | `VIDAA U09.60` | `auto`, mTLS (`36669`) | Core controls work. | [#85](https://github.com/stevene1919/vidaa/issues/85) |
| **`75U79D Pro`** | Modern | — | — | `auto`, mTLS (`36669`) | Core controls & `vidaa.turn_on` trigger work (`v3.7.0-beta.2+`). | [#88](https://github.com/stevene1919/vidaa/issues/88) |
| **`40E4QTUK`** | VIDAA 9 | — | `V0009.09.60W.*` | `auto`, mTLS (`36669`) | Core controls work (`v3.5.x+`). | [#70](https://github.com/stevene1919/vidaa/issues/70) |
| **`75E8QTUK`** | VIDAA U7 | — | Platform 1 (Transport 3290) | `auto`, mTLS (`36669`) | **Client certificate required** (fails with `rc=5` on all profiles without cert; supports UI `.p12`/`.apk` upload or OpenSSL `-legacy` PEM conversion). | [#30](https://github.com/stevene1919/vidaa/issues/30) |
| **`100E7Q PRO`** | VIDAA U7/9 | — | `V0000.09.09U.P1027` | `auto`, mTLS (`36669`) | Client cert required; token refresh storm fixed. | [#6](https://github.com/stevene1919/vidaa/issues/6) |
| **`75U7NQ`** | VIDAA U7/9 | — | `V0000.09.61B.Q0704` | `auto`, mTLS (`36669`) | Client cert required (`remotenow` / `vidaa_client_v01`). | [#6](https://github.com/stevene1919/vidaa/issues/6) |
| **`65Q75QE`**, **`65U6KE`** | Modern | — | — | `auto`, mTLS (`36669`) | Core controls work (wildcard token refresh & duplicate `client_id` flapping fixed). | [#25](https://github.com/stevene1919/vidaa/issues/25), [#28](https://github.com/stevene1919/vidaa/issues/28) |
| **`43A6QTUK`**, **`85K80SAVT_01`**, **`85U7LE`**, **`65U71HQ`** | Modern | — | — | `auto`, mTLS (`36669`) | Reported active in HA setups. | [#26](https://github.com/stevene1919/vidaa/issues/26), [#47](https://github.com/stevene1919/vidaa/issues/47), [#49](https://github.com/stevene1919/vidaa/issues/49), [#60](https://github.com/stevene1919/vidaa/issues/60) |

### Projectors & Partner OEM Devices

| Device / Model | Brand Profile | Firmware Build(s) | Auth & TLS Setup | Known Behavior & Limitations | Issue |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Hisense `PX3-Pro`** | `auto` (`his`) | `V1000.09.61P.Q0804` | mTLS (`36669`) | Core controls & broadcast WoL from deep standby work (`v3.3.1+`). | [#52](https://github.com/stevene1919/vidaa/issues/52), [#53](https://github.com/stevene1919/vidaa/issues/53) |
| **Hisense `C2 Ultra`** | `auto` (`his`) | — | mTLS (`36669`) | Core controls & wake after physical chassis power-button boot over Wi-Fi (`v3.6.x`). | [#77](https://github.com/stevene1919/vidaa/issues/77) |
| **TOPTRO Projector (`VG1740FG3_0101`)** | `auto` | `V0000.09.50P.Q0630` | mTLS (`36669`) | Core controls work; startup standby detection fixed in `v3.5.1+`. | [#61](https://github.com/stevene1919/vidaa/issues/61) |

---

## 2. Feature & Firmware Patterns

- **Authentication & TLS:**
  - **Legacy (pre-2022 VIDAA U2.5/U3/U4):** Uses the `legacy` static credential profile over TLS (`36669`) without a client certificate ([#71](https://github.com/stevene1919/vidaa/issues/71)).
  - **Modern (2022+ VIDAA U5–U9.5 & Projectors):** Uses `auto` dynamic challenge-response auth over mTLS (`36669`) and **requires a client certificate**. Missing or unreadable certificates typically return `rc=5` (Not authorized) across all profiles ([#30](https://github.com/stevene1919/vidaa/issues/30)).
- **Picture & Sound Controls (`actions/picturesetting`, `actions/soundsetting`):**
  - Disabled by default (`false`). Newer MediaTek boards (`MTK9602`, `MTK9603`, `MTK9655`) and recent VIDAA U6–U9.5 firmwares commonly return `Unsupported (0 items)` on capability probes ([#78](https://github.com/stevene1919/vidaa/issues/78), [#82](https://github.com/stevene1919/vidaa/issues/82)).
  - Use the **Probe Capabilities** button (`button.<tv>_probe_capabilities`) in Home Assistant to check whether your TV replies before enabling these entities.
- **Physical Remote State Sync:**
  - On most VIDAA firmwares, physical remote presses inside third-party streaming apps (YouTube, Netflix) and screen-off/audio-only toggles do not publish MQTT state broadcasts to Home Assistant ([#80](https://github.com/stevene1919/vidaa/issues/80)).
- **ARC / eARC Soundbar Volume:**
  - When audio is routed over ARC/eARC, `volume_up` and `volume_down` pass through to the soundbar, while absolute `volume_set` may not change volume on the external receiver ([#82](https://github.com/stevene1919/vidaa/issues/82)).
