# Integrazione VIDAA Smart TV per Home Assistant

<p align="center">
  <a href="../../README.md"><img src="https://img.shields.io/badge/🇬🇧_English-gray?style=flat-square" alt="English"></a>
  <a href="README.de.md"><img src="https://img.shields.io/badge/🇩🇪_Deutsch-gray?style=flat-square" alt="Deutsch"></a>
  <a href="README.it.md"><img src="https://img.shields.io/badge/🇮🇹_Italiano-blue?style=flat-square" alt="Italiano"></a>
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

[![Apri l'istanza di Home Assistant e apri il repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

Integrazione nativa di Home Assistant per Smart TV e proiettori con sistema operativo **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO e marchi partner).

Si connette **direttamente** al broker MQTT interno del televisore (porta TLS `36669`) tramite certificati client, offrendo aggiornamenti push locali istantanei, controllo del lettore multimediale, avvio delle app, Wake-on-LAN e telecomando virtuale senza bridge o cloud.

---

## 🔰 Guida Rapida (Primi Passi)

La configurazione richiede meno di 3 minuti in 3 semplici passaggi:

### 1️⃣ Installazione tramite Marketplace (HACS)
Fai clic sul pulsante qui sotto (o cerca **VIDAA Smart TV** in Marketplace (HACS) → Integrazioni → Scarica):

[![Apri Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Certificati Client (Caricamento in 1 Clic o Posizionamento Manuale)
I televisori VIDAA richiedono la crittografia reciproca TLS sulla porta 36669.
- **✨ Caricamento in 1 Clic (Consigliato):** Durante la configurazione, Home Assistant rileva automaticamente se i certificati sono presenti. Se mancano, carica semplicemente il pacchetto dell'app ufficiale (`.apk` o `.xapk`), un archivio PKCS#12 (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) o un file `.pem` combinato direttamente dal tuo browser! Home Assistant estrarrà, decifrerà e memorizzerà i certificati in modo completamente automatico.
- **Posizionamento Manuale e Percorsi Personalizzati:** In alternativa, puoi copiare `client_mobile_android.p12`, `El.p12`, `3R.p12` o `hisense.crt` + `hisense.key` in `/config/ssl/` (rilevamento automatico) o specificare percorsi personalizzati nel modulo di configurazione.

> [!TIP]
> **Serve una guida passo dopo passo?**  
> Consulta la **[Guida introduttiva per principianti](../quick_start_beginners.md)** con schermate dettagliate (per chiavi PEM personalizzate e comandi OpenSSL, vedi la [Guida avanzata SSL](../certificates.md)).

### 3️⃣ Associazione con PIN su Schermo
1. Riavvia Home Assistant (`Impostazioni` → `Sistema` → `Riavvia`).
2. Vai su **Impostazioni → Dispositivi e servizi → Aggiungi integrazione** e cerca **VIDAA Smart TV**.
3. Inserisci l'indirizzo IP locale del tuo televisore e fai clic su **Invia**.
4. Digita il **codice PIN a 4 cifre** visualizzato sullo schermo della TV per completare la configurazione!

> [!IMPORTANT]
> **Requisito TV — Attiva Servizi Intelligenti / Connessi**:  
> La TV deve avere i **Servizi Connessi** attivati e i termini d'uso accettati (`Impostazioni → Supporto / Sistema → Termini e Condizioni / Servizi Intelligenti`). Se disabilitati, VIDAA OS impedisce la comparsa del popup del PIN a 4 cifre.  
> *(Suggerimento per la privacy: è completamente sicuro bloccare l'accesso a Internet/WAN della TV sul router una volta completata l'associazione; il controllo locale tramite Home Assistant funziona al 100% offline).*

> [!TIP]
> **Test Diagnostico — Prova con l'App Ufficiale**:  
> Se il PIN a 4 cifre non compare o l'associazione fallisce, verifica la connessione con l'app ufficiale **VIDAA** ([Apple App Store per iOS](https://apps.apple.com/us/app/vidaa/id1526408639) o [Google Play Store per Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Se anche l'app ufficiale non riesce a connettersi, verifica l'accettazione dei servizi intelligenti sulla TV. *Ricorda di chiudere forzatamente l'app mobile prima di associare la TV in Home Assistant per evitare conflitti di sessione!*

---

## 📺 Marchi e Modelli Supportati

Supporta ufficialmente **qualsiasi Smart TV con sistema VIDAA OS** (associazione tramite **PIN a 4 cifre**):

- 📺 **Hisense** (serie U6, U7, U8, UX, A6, A7 — da U4 a U8, modelli dal 2018 al 2026+)
- 📺 **Toshiba** (edizioni C350, M550, Z670 VIDAA)
- 📺 **Loewe** (serie We. SEE, stellar con VIDAA OS)
- 📺 **Philips / TPV** (serie OLED, The One, PUS con VIDAA OS)
- 📺 **Sharp, JVC, Schneider, Beko, Telefunken** e altri marchi autorizzati
- 📽️ **TOPTRO** (proiettori portatili con VIDAA OS)

---

## ✨ Funzionalità Principali

- **Controllo LAN Locale al 100% (`iot_class: local_push`)**: Nessuna dipendenza dal cloud, funziona perfettamente anche in VLAN isolate senza accesso a Internet.
- **Caricamento Intuitivo dei Certificati da Browser**: Carica archivi di app ufficiali (`.apk`/`.xapk`), file PKCS#12 (`.p12`/`.pfx`) o pacchetti `.pem` direttamente dall'interfaccia Home Assistant con estrazione in memoria, decifratura e rilevamento automatico del produttore, senza bisogno di terminale o condivisioni Samba.
- **Piattaforma Media Player**: Accensione/spegnimento, controllo volume, cambio sorgente d'ingresso, selezione canali, avvio rapido delle app, **Browser multimediale** con preimpostazioni dei canali TV in diretta, **Ricerca multimediale** (`media_player.search_media`) e **trasmissione UPnP `AVTransport`** (`play_media` per URL HTTP e `media-source://`).
- **Regolazione Immagine e Audio (`select` e `number`)**: Modalità immagine (`Standard`, `Cinema`, `Dinamica`, `Sport`, `Filmmaker`), Luminosità, Contrasto, Retroilluminazione e cursori dinamici **Colore**, **Nitidezza**, **Bassi** e **Alti** rilevati dal TV; selezione modalità audio ed equalizzatore.
- **Telecomando Dedicato (`remote`)**: Navigazione con D-pad, tasti colorati, menu e ripetizione tasti configurabile.
- **Trigger Dispositivo (`device_trigger`)**: Supporto nativo per `vidaa.turn_on` (prese smart / relè) e trigger UI per **App attiva cambiata**, **Sorgente di ingresso cambiata**, **Connessione MQTT persa** e **Connessione MQTT ripristinata**.
- **Bridge MQTT bidirezionale opzionale**: Espone stato e informazioni normalizzati del TV, **rilevamento automatico MQTT di Home Assistant** (`mqtt_discovery`) e comandi remoti opzionali tramite l’integrazione MQTT di Home Assistant ([Guida al bridge MQTT](../mqtt_bridge.md)).

---

## 📚 Guide e Documentazione Completa

| Guida | Descrizione |
| :--- | :--- |
| 🔰 **[Guida Rapida Principianti](../quick_start_beginners.md)** | Configurazione rapida in 2 minuti tramite caricamento drag-and-drop da browser. |
| ⚙️ **[Parametri e Opzioni](../parameters.md)** | Riferimento completo a tutte le impostazioni e schede di configurazione. |
| ⚡ **[Impostazioni di Alimentazione e Standby](../power_and_standby_settings.md)** | Risparmio energetico, avvio rapido e prevenzione della perdita di token. |
| 📱 **[Schede Lovelace e Dashboard](../lovelace_cards.md)** | Telecomandi grafici, Button Card e template per la dashboard. |
| 🛠️ **[Automazioni ed Esempi di Servizi](../services_and_automations.md)** | Script e ricette YAML pronte all'uso per serate cinema e routine. |
| 🔒 **[Configurazione Avanzata SSL](../certificates.md)** | Gestione certificati PEM, directory di archiviazione e comandi OpenSSL. |
| 🧪 **[Strumenti di Test e Diagnostica CLI](../cli_tools.md)** | Script standalone di diagnostica (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Risoluzione dei Problemi](../troubleshooting.md)** | Diagnosi rapida degli errori di associazione e problemi di rete. |
| 📡 **[Bridge MQTT di Home Assistant](../mqtt_bridge.md)** | Pubblicazione stato MQTT bidirezionale opzionale e controllo remoto per Node-RED e script. |
