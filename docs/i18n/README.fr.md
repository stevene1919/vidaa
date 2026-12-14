# Intégration VIDAA Smart TV pour Home Assistant

<p align="center">
  <a href="../../README.md"><img src="https://img.shields.io/badge/🇬🇧_English-gray?style=flat-square" alt="English"></a>
  <a href="README.de.md"><img src="https://img.shields.io/badge/🇩🇪_Deutsch-gray?style=flat-square" alt="Deutsch"></a>
  <a href="README.it.md"><img src="https://img.shields.io/badge/🇮🇹_Italiano-gray?style=flat-square" alt="Italiano"></a>
  <a href="README.fr.md"><img src="https://img.shields.io/badge/🇫🇷_Français-blue?style=flat-square" alt="Français"></a>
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

[![Ouvrez votre instance Home Assistant et ouvrez le dépôt dans HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

Une intégration native Home Assistant pour téléviseurs intelligents et projecteurs fonctionnant sous **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO et marques partenaires).

Elle se connecte **directement** au courtier MQTT interne du téléviseur (port TLS `36669`) via des certificats clients, offrant des mises à jour push locales instantanées, le contrôle multimédia, le lancement d'applications, le Wake-on-LAN et une télécommande virtuelle, sans aucun cloud ni passerelle externe.

---

## 🔰 Démarrage Rapide (Guide Débutant)

L'installation prend moins de 3 minutes en 3 étapes simples :

### 1️⃣ Installation via Marketplace (HACS)
Cliquez sur le bouton ci-dessous (ou recherchez **VIDAA Smart TV** dans Marketplace (HACS) → Intégrations → Télécharger) :

[![Ouvrir Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Certificats Clients (Téléversement en 1 Clic ou Emplacement Manuel)
Les téléviseurs VIDAA nécessitent une négociation TLS mutuelle sur le port 36669.
- **✨ Téléversement en 1 Clic (Recommandé) :** Lors de la configuration, Home Assistant vérifie automatiquement la présence de certificats. S'ils sont absents, téléversez simplement le fichier de l'application officielle (`.apk` ou `.xapk`), un trousseau PKCS#12 (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) ou un paquet `.pem` combiné directement depuis votre navigateur ! Home Assistant extrait, décrypte et enregistre les certificats automatiquement.
- **Emplacement Manuel et Chemins Personnalisés :** Vous pouvez également déposer `client_mobile_android.p12`, `El.p12`, `3R.p12` ou `hisense.crt` + `hisense.key` dans `/config/ssl/` (détection automatique) ou saisir des chemins manuels dans le dialogue de configuration.

> [!TIP]
> **Besoin d'instructions pas à pas ?**  
> Consultez le **[Guide de démarrage rapide pour débutants](../quick_start_beginners.md)** avec captures d'écran (pour les certificats PEM et commandes OpenSSL, voir le [Guide avancé SSL](../certificates.md)).

### 3️⃣ Appairage avec le code PIN à l'écran
1. Redémarrez Home Assistant (`Paramètres` → `Système` → `Redémarrer`).
2. Allez dans **Paramètres → Appareils et services → Ajouter une intégration** et recherchez **VIDAA Smart TV**.
3. Saisissez l'adresse IP locale de votre téléviseur et cliquez sur **Soumettre**.
4. Saisissez le **code PIN à 4 chiffres** affiché sur l'écran du téléviseur pour finaliser la configuration !

> [!IMPORTANT]
> **Prérequis sur le téléviseur — Activer les services connectés / intelligents** :  
> Le téléviseur doit avoir les **Services connectés** activés et les conditions d'utilisation acceptées (`Paramètres → Support / Système → Conditions générales / Services connectés`). Si cette option reste désactivée, VIDAA OS empêche l'affichage du code PIN à 4 chiffres lors de l'appairage.  
> *(Conseil confidentialité : vous pouvez bloquer l'accès internet/WAN du téléviseur au niveau de votre routeur après l'appairage ; le contrôle local via Home Assistant fonctionne 100 % hors ligne).*

> [!TIP]
> **Conseil de diagnostic — Test avec l'application mobile officielle** :  
> Si le code PIN n'apparaît pas ou si l'appairage échoue, testez la connexion avec l'application officielle **VIDAA** ([App Store Apple pour iOS](https://apps.apple.com/us/app/vidaa/id1526408639) ou [Google Play Store pour Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Si l'application officielle ne parvient pas non plus à se connecter, vérifiez l'acceptation des services connectés sur le téléviseur. *Pensez à fermer complètement l'application mobile avant de lancer l'appairage dans Home Assistant afin d'éviter tout conflit de session !*

---

## 📺 Marques et Modèles de Téléviseurs Compatibles

Prend officiellement en charge **tous les téléviseurs sous VIDAA OS** (appairage avec **code PIN à 4 chiffres à l'écran**) :

- 📺 **Hisense** (Séries U6, U7, U8, UX, A6, A7 — U4 à U8, années 2018 à 2026+)
- 📺 **Loewe** (Séries We. SEE, stellar sous VIDAA OS)
- 📺 **Toshiba** (Modèles VIDAA C350, M550, Z670)
- 📺 **Philips / TPV** (Séries OLED, The One, PUS équipées de VIDAA OS)
- 📺 **Metz, Schneider, Telefunken, Beko, Sharp, JVC** et autres marques sous licence
- 📽️ **TOPTRO** (Projecteurs intelligents portables sous VIDAA OS)

---

## ✨ Fonctionnalités Principales

- **Contrôle 100 % Local sur le LAN (`iot_class: local_push`)** : Zéro dépendance au cloud, fonctionne dans des VLANs IoT isolés.
- **Téléversement Facile des Certificats via le Navigateur** : Importez des paquets d'applications officiels (`.apk`/`.xapk`), des fichiers PKCS#12 (`.p12`/`.pfx`) ou des trousseaux `.pem` directement dans l'interface Home Assistant avec extraction en mémoire, déchiffrement du mot de passe et détection automatique de la marque, sans terminal ni partage Samba.
- **Lecteur Multimédia (`media_player`)** : Allumage/extinction, volume, sélection des sources, changement de chaîne, lancement d'applications, touches contextuelles, **Navigateur multimédia** avec préréglages de chaînes TV en direct, **Recherche multimédia** (`media_player.search_media`) et **diffusion UPnP `AVTransport`** (`play_media` pour URLs HTTP et `media-source://`).
- **Réglages Image & Son (`select` & `number`)** : Modes d'image (`Standard`, `Cinéma`, `Dynamique`, `Sport`, `Filmmaker`), luminosité, contraste et rétroéclairage ainsi que curseurs **Couleur**, **Netteté**, **Basses** et **Aigus** détectés dynamiquement ; modes audio et sortie sonore.
- **Télécommande Dédiée (`remote`)** : Flèches directionnelles, pavé numérique, menu, touches de couleur et répétition de touches configurable.
- **Déclencheurs d'Appareil (`device_trigger`)** : Prise en charge native de `vidaa.turn_on` (prises connectées / Wake-on-LAN) et déclencheurs UI pour **Application active modifiée**, **Source d'entrée modifiée**, **Connexion MQTT perdue** et **Connexion MQTT rétablie**.
- **Pont MQTT bidirectionnel optionnel** : Expose l’état et les informations normalisés du téléviseur, la **découverte automatique MQTT Home Assistant** (`mqtt_discovery`) ainsi que des commandes de contrôle à distance via l’intégration MQTT de Home Assistant ([Guide du pont MQTT](../mqtt_bridge.md)).

---

## 📚 Bibliothèque de Documentation

| Guide | Description |
| :--- | :--- |
| 🔰 **[Guide de démarrage pour débutants](../quick_start_beginners.md)** | Configuration en 2 minutes pour débutants par glisser-déposer dans le navigateur. |
| ⚙️ **[Configuration et Options](../parameters.md)** | Référence complète de tous les paramètres et menus de configuration. |
| ⚡ **[Paramètres d'Alimentation et de Veille](../power_and_standby_settings.md)** | Comportement de veille, démarrage rapide et préservation des jetons d'appairage. |
| 📱 **[Tableaux de Bord et Cartes Lovelace](../lovelace_cards.md)** | Cartes de télécommande, cartes à boutons et modèles d'interface. |
| 🛠️ **[Services et Automatisations](../services_and_automations.md)** | Exemples YAML pour soirées cinéma, sélection d'entrées et séquences de touches. |
| 🔒 **[Certificats SSL Avancés](../certificates.md)** | Emplacements des fichiers, certificats PEM personnalisés et commandes OpenSSL. |
| 🧪 **[Outils de Test et Diagnostic CLI](../cli_tools.md)** | Utilitaires autonomes (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Dépannage et Résolution de Problèmes](../troubleshooting.md)** | Diagnostic et solutions pour les erreurs de connexion et d'appairage. |
| 📡 **[Pont MQTT Home Assistant](../mqtt_bridge.md)** | Publication d’état MQTT bidirectionnelle optionnelle et contrôle à distance pour Node-RED et scripts. |
