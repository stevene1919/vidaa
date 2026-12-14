# VIDAA Smart TV Integration für Home Assistant

<p align="center">
  <a href="../../README.md"><img src="https://img.shields.io/badge/🇬🇧_English-gray?style=flat-square" alt="English"></a>
  <a href="README.de.md"><img src="https://img.shields.io/badge/🇩🇪_Deutsch-blue?style=flat-square" alt="Deutsch"></a>
  <a href="README.it.md"><img src="https://img.shields.io/badge/🇮🇹_Italiano-gray?style=flat-square" alt="Italiano"></a>
  <a href="README.fr.md"><img src="https://img.shields.io/badge/🇫🇷_Français-gray?style=flat-square" alt="Français"></a>
  <a href="README.ru.md"><img src="https://img.shields.io/badge/🇷🇺_Русский-gray?style=flat-square" alt="Русский"></a>
  <a href="README.uk.md"><img src="https://img.shields.io/badge/🇺🇦_Українська-gray?style=flat-square" alt="Українська"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/🇨🇳_简体中文-gray?style=flat-square" alt="简体中文"></a>
  <a href="README.es.md"><img src="https://img.shields.io/badge/🇪🇸_Español-gray?style=flat-square" alt="Español"></a>
  <a href="README.pl.md"><img src="https://img.shields.io/badge/🇵🇱_Polski-gray?style=flat-square" alt="Polski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)
[![Support on Ko-fi](https://img.shields.io/badge/Support%20on-Ko--fi-FF5E5B?style=flat&logo=ko-fi&logoColor=white)](https://ko-fi.com/stevene_)

[![Öffnen Sie Ihre Home Assistant-Instanz und öffnen Sie das Repository im HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

Eine native Home Assistant-Integration für Smart-TVs und Projektoren mit **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO und Partner-Marken).

Verbindet sich **direkt** mit dem internen MQTT-Broker des Fernsehers (TLS-Port `36669`) mittels Client-Zertifikaten. Bietet sofortige lokale Push-Aktualisierungen, Mediensteuerung, App-Start, Wake-on-LAN und virtuelle Fernbedienung – ganz ohne Cloud oder externe Bridges.

---

## 🔰 Schnellstart (Anleitung für Einsteiger)

Die Einrichtung dauert weniger als 3 Minuten in 3 einfachen Schritten:

### 1️⃣ Installation über Marketplace (HACS)
Klicken Sie auf den Button unten (oder suchen Sie in Marketplace (HACS) nach **VIDAA Smart TV** → Integrationen → Herunterladen):

[![Marketplace (HACS) öffnen](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Client-Zertifikate (1-Klick Browser-Upload oder manuelle Ablage)
VIDAA-Fernseher erfordern gegenseitiges TLS auf Port 36669.
- **✨ 1-Klick Browser-Upload (Empfohlen):** Bei der Ersteinrichtung prüft Home Assistant automatisch auf Zertifikate. Falls keine vorhanden sind, laden Sie einfach das offizielle App-Paket (`.apk` oder `.xapk`), eine PKCS#12-Schlüsseldatei (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) oder ein `.pem`-Paket direkt über Ihren Browser hoch! Home Assistant entpackt, entschlüsselt und speichert die Zertifikate vollautomatisch.
- **Manuelle Ablage & Eigene Pfade:** Alternativ können Sie `client_mobile_android.p12`, `El.p12`, `3R.p12` oder `hisense.crt` + `hisense.key` in `/config/ssl/` ablegen (wird automatisch erkannt) oder manuelle Pfade im Einrichtungsdialog angeben.

> [!TIP]
> **Schritt-für-Schritt-Anleitung gesucht?**  
> Siehe **[Schnellstart-Leitfaden für Einsteiger](../quick_start_beginners.md)** mit Screenshots (für fortgeschrittene OpenSSL-Befehle siehe [SSL-Zertifikate](../certificates.md)).

### 3️⃣ Kopplung mit Bildschirm-PIN
1. Starten Sie Home Assistant neu (`Einstellungen` → `System` → `Neu starten`).
2. Gehen Sie zu **Einstellungen → Geräte & Dienste → Integration hinzufügen** und suchen Sie nach **VIDAA Smart TV**.
3. Geben Sie die lokale IP-Adresse Ihres Fernsehers ein und klicken Sie auf **Absenden**.
4. Geben Sie den auf dem Fernsehbildschirm angezeigten **4-stelligen PIN-Code** ein. Fertig!

> [!IMPORTANT]
> **Voraussetzung am Fernseher — Smarte / Verbundene Dienste aktivieren**:  
> Am Fernseher müssen **Smarte / Verbundene Dienste** aktiviert und die Nutzungsbedingungen akzeptiert sein (`Einstellungen → Support / System → Nutzungsbedingungen / Smarte Dienste`). Andernfalls blockiert das VIDAA OS das Erscheinen des 4-stelligen PIN-Fensters bei der Kopplung.  
> *(Datenschutz-Hinweis: Nach erfolgter Kopplung kann der Fernseher am Router gefahrlos vom Internet/WAN getrennt werden; die lokale Steuerung über Home Assistant funktioniert zu 100 % offline).*

> [!TIP]
> **Diagnose-Tipp — Test mit der offiziellen mobilen App**:  
> Falls der 4-stellige PIN nicht erscheint oder die Kopplung fehlschlägt, testen Sie die Verbindung mit der offiziellen **VIDAA**-App ([Apple App Store für iOS](https://apps.apple.com/us/app/vidaa/id1526408639) oder [Google Play Store für Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Wenn auch die offizielle App keine Verbindung herstellen kann, prüfen Sie die Smart-Dienste-Zustimmung am Fernseher. *Denken Sie daran, die mobile App vor der Kopplung in Home Assistant vollständig zu schließen, um Sitzungskonflikte zu vermeiden!*

---

## 📺 Unterstützte TV-Marken & Modelle

Unterstützt offiziell **alle Smart-TVs mit VIDAA OS** (Kopplung per **4-stelligem Bildschirm-PIN**):

- 📺 **Hisense** (U6, U7, U8, UX, A6, A7 Serien — U4 bis U8, Baujahre 2018 bis 2026+)
- 📺 **Loewe** (We. SEE, stellar VIDAA OS Serien)
- 📺 **Toshiba** (C350, M550, Z670 VIDAA-Modelle)
- 📺 **Philips / TPV** (OLED, The One, PUS Serien mit VIDAA OS)
- 📺 **Metz, Schneider, Telefunken, Beko, Sharp, JVC** und weitere Lizenzpartner
- 📽️ **TOPTRO** (Tragbare Smart-Beamer mit VIDAA OS)

---

## ✨ Wichtigste Funktionen

- **100 % Lokale LAN-Steuerung (`iot_class: local_push`)**: Vollständig lokal, keine Cloud-Abhängigkeit, funktioniert in isolierten IoT-VLANs.
- **Komfortabler Browser-Upload für Zertifikate**: Laden Sie offizielle App-Pakete (`.apk`/`.xapk`), PKCS#12-Schlüsseldateien (`.p12`/`.pfx`) oder `.pem`-Bundles direkt über die Home Assistant-Weboberfläche hoch – mit automatischer Extraktion im Arbeitsspeicher, Kennwort-Entschlüsselung und Marken-Erkennung ganz ohne Terminal- oder Samba-Befehle.
- **Mediaplayer (`media_player`)**: Ein-/Ausschalten, Lautstärkeregelung, Eingangsquellen, Senderumschaltung, App-Start, kontextsensitive Tasten (Senderwechsel im Live-TV, Titelsprung in Apps), **Medienbrowser** mit Live-TV-Sender-Voreinstellungen, **Mediensuche** (`media_player.search_media`) sowie **UPnP-`AVTransport`-Medienwiedergabe** (`play_media` für HTTP-URLs & `media-source://`).
- **Bild & Tonjustierung (`select` & `number`)**: Bildmodi (`Standard`, `Kino`, `Dynamisch`, `Sport`, `Filmmaker`), Helligkeit/Kontrast/Hintergrundbeleuchtung sowie deaktivierbare **Farbsättigungs-**, **Bildschärfe-**, **Tiefen-** und **Höhen-Regler** (automatisch erkannt beim TV-Probe-Lauf); Tonmodi und Tonausgabe.
- **Dedizierte Fernbedienung (`remote`)**: Steuerkreuz-Navigation, Zifferntasten, Menü, Farbtasten und konfigurierbare Tastenwiederholung.
- **Geräte-Automationen & Trigger (`device_trigger`)**: Native Unterstützung für `vidaa.turn_on` (Zwischenstecker / Wake-on-LAN) sowie Geräte-Trigger für **Aktive App geändert**, **Eingangsquelle geändert**, **MQTT-Verbindung getrennt** und **MQTT-Verbindung wiederhergestellt**.
- **Optionale bidirektionale MQTT-Brücke**: Stellt normalisierten TV-Status/Infos, optionale **Home Assistant MQTT-Discovery** (`mqtt_discovery`) und optionale Steuerbefehle über die integrierte Home Assistant MQTT-Integration für Node-RED, sekundäre HA-Instanzen und externe Tools bereit ([MQTT-Brücken-Leitfaden](../mqtt_bridge.md)).

---

## 📚 Dokumentations-Bibliothek

| Leitfaden | Beschreibung |
| :--- | :--- |
| 🔰 **[Einsteiger-Schnellstart](../quick_start_beginners.md)** | 2-Minuten-Anleitung für Ersteinrichter mit Drag-and-Drop-Upload im Browser. |
| ⚙️ **[Konfiguration & Optionen](../parameters.md)** | Vollständige Parameter-Referenz für alle Einstellungsmenüs. |
| ⚡ **[Strom- & Standby-Einstellungen](../power_and_standby_settings.md)** | Standby-Verhalten, Schnellstart und Schutz vor Token-Verlust. |
| 📱 **[Lovelace Dashboards & Karten](../lovelace_cards.md)** | Fernbedienungs-Karten, Button-Cards und Dashboard-Vorlagen. |
| 🛠️ **[Dienste & Automationen](../services_and_automations.md)** | Fertige YAML-Vorlagen für Kinoabende, Eingangswahl und Tastenfolgen. |
| 🔒 **[Erweiterte SSL-Zertifikate](../certificates.md)** | Dateipfade, eigene PEM-Zertifikate und OpenSSL-Befehle. |
| 🧪 **[CLI-Test & Diagnose-Tools](../cli_tools.md)** | Eigenständige Werkzeuge (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Fehlerbehebung & Problembehebung](../troubleshooting.md)** | Diagnose und Lösungen für Verbindungs- und Kopplungsfehler. |
| 📡 **[Home Assistant MQTT-Brücke](../mqtt_bridge.md)** | Optionale bidirektionale MQTT-Statusveröffentlichung und Fernsteuerung für Node-RED und Skripte. |
