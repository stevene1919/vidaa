# 📋 VIDAA Smart TV Integration Roadmap & TODO

This document tracks active pending tasks, investigations, and future roadmap items for the `vidaa` integration.

---

## 🗺️ Roadmap & Future Enhancements

### 1. Planned Feature Enhancements

- [ ] **MQTT Auto-Discovery Toggle (MQTT Bridge)**:
  - Add an optional **Home Assistant MQTT Discovery** toggle (`homeassistant/<domain>/<id>/config`) to the MQTT Bridge so secondary HA instances or compatible hubs can auto-discover the TV without manual YAML.
- [ ] **Browsable Live TV Channel Presets (Media Browser)**:
  - Populate `self._channel_infos` / `client.channels` (wired in `media_player/browse.py` and `tv/media_actions.py` but currently unpopulated) via user-configured channel presets in the Options Flow and/or recently seen `current_channel` MQTT updates so **Live Channels** appears in the Media Browser and supports one-tap `play_media` tuning.
- [ ] **Pre-filled GitHub Bug Report URL**:
  - Build a helper that generates a pre-populated `bug_report.yml` URL (`integration_version`, `ha_version`, `device_brand`, `tv_model`, `profile_telemetry`, `cert_type`) while keeping manual prerequisites checkboxes and description/logs required.
  - Expose the link in `Download Diagnostics` (`diagnostics.py`) and/or a dedicated disabled-by-default diagnostic button (e.g., **Generate Issue Report** / **Report Issue** producing a clickable `persistent_notification`), keeping **Probe Capabilities** focused on picture/sound menu probing.
- [ ] **Additional Device Triggers (`device_trigger.py`)**:
  - Expand `device_trigger.py` beyond `turn_on` with UI triggers for **Active App changed**, **Input Source changed**, and **MQTT Connection lost/restored**.
- [ ] **Media Search (`async_search_media`)**:
  - Implement `async_search_media` in `media_player/browse.py` so users and Assist/Voice can search across installed apps, inputs, and live channel presets.
- [ ] **UPnP `AVTransport` Media Casting (`play_media`)**:
  - Add UPnP `AVTransport` (`SetAVTransportURI` + `Play`) fallback in `tv/media_actions.py` for HTTP media URLs (TTS announcements, camera streams, local media) on TVs that expose `AVTransport`.
- [ ] **Extra Probed Picture/Sound `number` Sliders (`number.py`)**:
  - Expose additional disabled-by-default calibration sliders (e.g., `Color`, `Sharpness`) when reported by the TV's picture/sound menu probe.

### 2. Long-Term: Home Assistant Core Upstream Submission

*The integration currently fulfills 100% of all 54 Integration Quality Scale rules (Bronze, Silver, Gold, Platinum) as tracked in `quality_scale.yaml`.*

- [ ] **Core Submission Readiness**:
  - Monitor stability of native `aiomqtt` engine and multi-brand cascade in production via HACS.
  - Extract pure-Python protocol & TV client (`protocol/` + `tv/`) into a standalone PyPI package (e.g., `aiovidaa`) as required for `home-assistant/core` integrations.
  - Coordinate upstream submission to `home-assistant/core` when appropriate.
