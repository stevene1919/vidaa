#!/usr/bin/env python3
"""
Build compiler for multi-page VIDAA TV documentation portal.
Compiles:
1. Localized landing pages: src/vidaa/template.html + src/vidaa/locales/*.json -> public/vidaa/ (en, de, es, fr, it, pt, pt-br)
2. Native documentation sub-pages across ALL 7 languages:
   src/vidaa/pages/{lang}/*.html + src/vidaa/doc_layout.html ->
   English: public/vidaa/{slug}/index.html
   Localized: public/vidaa/{subpath}{slug}/index.html
"""

import json
import os
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
SRC_DIR = BASE_DIR / "src"
PAGES_DIR = SRC_DIR / "pages"
TEMPLATE_PATH = SRC_DIR / "template.html"
DOC_LAYOUT_PATH = SRC_DIR / "doc_layout.html"
LOCALES_DIR = SRC_DIR / "locales"
OUT_BASE = BASE_DIR / "dist"

BASE_URL = "https://vidaa.enuff.com/"

LOCALES_CONFIG = [
    {"code": "en", "hreflang": "en", "subpath": "", "name": "English"},
    {"code": "de", "hreflang": "de", "subpath": "de/", "name": "Deutsch"},
    {"code": "es", "hreflang": "es", "subpath": "es/", "name": "Español"},
    {"code": "fr", "hreflang": "fr", "subpath": "fr/", "name": "Français"},
    {"code": "it", "hreflang": "it", "subpath": "it/", "name": "Italiano"},
    {"code": "pl", "hreflang": "pl", "subpath": "pl/", "name": "Polski"},
    {"code": "pt", "hreflang": "pt", "subpath": "pt/", "name": "Português"},
    {"code": "pt-br", "hreflang": "pt-BR", "subpath": "pt-br/", "name": "Português (Brasil)"},
    {"code": "ru", "hreflang": "ru", "subpath": "ru/", "name": "Русский"},
    {"code": "sr", "hreflang": "sr", "subpath": "sr/", "name": "Српски"},
    {"code": "sr-latn", "hreflang": "sr-Latn", "subpath": "sr-latn/", "name": "Srpski (Latinica)"},
    {"code": "uk", "hreflang": "uk", "subpath": "uk/", "name": "Українська"},
    {"code": "zh-hans", "hreflang": "zh-Hans", "subpath": "zh-hans/", "name": "简体中文"},
]

DOC_PAGES_ORDER = ["quick-start", "parameters", "network", "automations", "troubleshooting"]

DOC_PAGES_META = {
    "quick-start": {
        "file": "quick_start.html",
        "nav_key": "NAV_QUICK_START",
        "sidebar_key": "SIDEBAR_QUICK_START",
        "prev_slug": None,
        "next_slug": "parameters"
    },
    "parameters": {
        "file": "parameters.html",
        "nav_key": "NAV_PARAMETERS",
        "sidebar_key": "SIDEBAR_PARAMETERS",
        "prev_slug": "quick-start",
        "next_slug": "network"
    },
    "network": {
        "file": "network.html",
        "nav_key": "NAV_NETWORK",
        "sidebar_key": "SIDEBAR_NETWORK",
        "prev_slug": "parameters",
        "next_slug": "automations"
    },
    "automations": {
        "file": "automations.html",
        "nav_key": "NAV_AUTOMATIONS",
        "sidebar_key": "SIDEBAR_AUTOMATIONS",
        "prev_slug": "network",
        "next_slug": "troubleshooting"
    },
    "troubleshooting": {
        "file": "troubleshooting.html",
        "nav_key": "NAV_TROUBLESHOOTING",
        "sidebar_key": "SIDEBAR_TROUBLESHOOTING",
        "prev_slug": "automations",
        "next_slug": None
    }
}

I18N_DOCS = {
    "en": {
        "ui": {
            "overview": "Overview",
            "quick_start": "Quick Start",
            "parameters": "Parameters",
            "network": "Network & Standby",
            "automations": "Automations",
            "troubleshooting": "Troubleshooting",
            "sidebar_getting_started": "Getting Started",
            "sidebar_overview": "Overview & Portal",
            "sidebar_quick_start": "Beginner's Quick Start",
            "sidebar_config": "Configuration & Core",
            "sidebar_parameters": "Parameters & Options Flow",
            "sidebar_network": "Network & Standby",
            "sidebar_automations_group": "Automations & Cards",
            "sidebar_services_cards": "Services & Lovelace Cards",
            "sidebar_help": "Help & Diagnostics",
            "sidebar_troubleshooting": "Troubleshooting & CLI",
            "sidebar_external": "External Links",
            "sidebar_github": "GitHub Repository ↗",
            "sidebar_releases": "Release Changelog ↗",
            "breadcrumb_home": "Home",
            "breadcrumb_guides": "Guides",
            "toc_title": "On This Page",
            "pagination_prev": "Previous",
            "pagination_next": "Next",
            "footer_maintained_by": "VIDAA Smart TV Integration maintained by",
            "footer_license_prefix": "Released under the",
            "footer_support": "Support on Ko-fi ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Beginner's Quick Start Guide",
                "subtitle": "Pair your VIDAA Smart TV or projector with Home Assistant in under 2 minutes with browser certificate upload.",
                "desc": "2-minute setup guide for VIDAA Smart TV integration in Home Assistant. Install via HACS, upload .apk/.p12 in browser, and pair with screen PIN.",
                "breadcrumb": "Quick Start",
                "toc": [
                    ("overview", "Overview"),
                    ("prerequisites", "Prerequisites"),
                    ("step-1", "Step 1: Install via Marketplace"),
                    ("step-2", "Step 2: Download App"),
                    ("step-3", "Step 3: Upload in HA"),
                    ("step-4", "Step 4: Screen PIN"),
                    ("next-steps", "Next Steps")
                ]
            },
            "parameters": {
                "title": "Configuration & Options Parameters",
                "subtitle": "Complete reference for initial setup parameters, tabbed options flow, supported entities, and known limitations.",
                "desc": "Reference guide for all parameters, 9 supported entity platforms, and tabbed options flow settings in the VIDAA Smart TV integration.",
                "breadcrumb": "Parameters & Options",
                "toc": [
                    ("architecture", "Local Push Architecture"),
                    ("entities-matrix", "Supported Entities"),
                    ("limitations", "Known Limitations"),
                    ("initial-setup", "Initial Setup Parameters"),
                    ("options-flow", "Tabbed Options Flow"),
                    ("diagnostics", "Diagnostics & Repair")
                ]
            },
            "network": {
                "title": "Network, Firewall & Standby Architecture",
                "subtitle": "Network port specifications, isolated IoT VLAN firewall rules, Wake-on-LAN, and two-tier standby power management.",
                "desc": "Network requirements, port matrix (36669/tcp, 38400/tcp, 9/udp), IoT VLAN isolation, and standby token lifecycles for VIDAA OS.",
                "breadcrumb": "Network & Standby",
                "toc": [
                    ("offline-lan", "100% Local LAN Control"),
                    ("port-matrix", "Port & Protocol Matrix"),
                    ("vlan-firewall", "IoT VLAN Firewall Rules"),
                    ("power-standby", "Power & Standby Architecture"),
                    ("standby-tokens", "Standby Token Lifecycle")
                ]
            },
            "automations": {
                "title": "Services, Automations & Lovelace Cards",
                "subtitle": "Action services reference (vidaa.*), copy-paste YAML automation recipes, and Australian 12-app Lovelace remote cards.",
                "desc": "Custom action services, YAML automation recipes (movie mode, power on trigger), and EN2G30H 12-app Lovelace remote card templates.",
                "breadcrumb": "Services & Automations",
                "toc": [
                    ("services", "Action Service Reference"),
                    ("automations", "Example YAML Automations"),
                    ("lovelace", "Lovelace Remote Cards")
                ]
            },
            "troubleshooting": {
                "title": "Troubleshooting & Diagnostic Procedures",
                "subtitle": "Diagnostic workflows, service action error lookup tables, Terms of Use PIN fixes, and standalone CLI testing tools.",
                "desc": "Troubleshooting guide for VIDAA Smart TV integration: error code table, Terms of Use PIN fix, standby sleep resolution, and CLI tools.",
                "breadcrumb": "Troubleshooting",
                "toc": [
                    ("diagnostic-flow", "Quick Diagnostic Flow"),
                    ("error-table", "Service Error Reference"),
                    ("pin-terms", "Issue: PIN Dialog Not Appearing"),
                    ("standby-sleep", "Issue: TV Shows Unavailable"),
                    ("reauth-repairs", "Issue: Re-authentication & Repairs"),
                    ("cli-tools", "Standalone CLI Tools")
                ]
            }
        }
    },
    "de": {
        "ui": {
            "overview": "Übersicht",
            "quick_start": "Schnellstart",
            "parameters": "Parameter",
            "network": "Netzwerk & Standby",
            "automations": "Automationen",
            "troubleshooting": "Fehlerbehebung",
            "sidebar_getting_started": "Erste Schritte",
            "sidebar_overview": "Übersicht & Portal",
            "sidebar_quick_start": "Schnellstart für Einsteiger",
            "sidebar_config": "Konfiguration & Basis",
            "sidebar_parameters": "Parameter & Optionen-Flow",
            "sidebar_network": "Netzwerk & Standby",
            "sidebar_automations_group": "Automatisierung & Karten",
            "sidebar_services_cards": "Dienste & Lovelace-Karten",
            "sidebar_help": "Hilfe & Diagnose",
            "sidebar_troubleshooting": "Fehlerbehebung & CLI",
            "sidebar_external": "Externe Links",
            "sidebar_github": "GitHub-Repository ↗",
            "sidebar_releases": "Release-Changelog ↗",
            "breadcrumb_home": "Startseite",
            "breadcrumb_guides": "Anleitungen",
            "toc_title": "Auf dieser Seite",
            "pagination_prev": "Vorherige",
            "pagination_next": "Nächste",
            "footer_maintained_by": "VIDAA Smart TV Integration gepflegt von",
            "footer_license_prefix": "Veröffentlicht unter der",
            "footer_support": "Auf Ko-fi unterstützen ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Schnellstartanleitung für Einsteiger",
                "subtitle": "Koppeln Sie Ihren VIDAA Smart TV oder Projektor in unter 3 Minuten mit Home Assistant – ohne Terminal.",
                "desc": "3-Minuten-Einrichtung für die VIDAA Smart TV-Integration in Home Assistant. El.p12-Schlüssel extrahieren, ablegen und per Bildschirm-PIN koppeln.",
                "breadcrumb": "Schnellstart",
                "toc": [
                    ("overview", "Übersicht"),
                    ("prerequisites", "Voraussetzungen"),
                    ("step-1", "Schritt 1: Marketplace-Installation"),
                    ("step-2", "Schritt 2: Schlüssel extrahieren"),
                    ("step-3", "Schritt 3: In HA ablegen"),
                    ("step-4", "Schritt 4: Bildschirm-PIN"),
                    ("next-steps", "Nächste Schritte")
                ]
            },
            "parameters": {
                "title": "Konfigurations- und Optionsparameter",
                "subtitle": "Vollständige Referenz für Einrichtungsparameter, Optionen-Flow, unterstützte Entitäten und bekannte Einschränkungen.",
                "desc": "Referenzhandbuch für alle Parameter, 9 Entitätsplattformen und Optionen-Flow-Einstellungen in der VIDAA-Integration.",
                "breadcrumb": "Parameter & Optionen",
                "toc": [
                    ("architecture", "Lokale Push-Architektur"),
                    ("entities-matrix", "Unterstützte Entitäten"),
                    ("limitations", "Bekannte Einschränkungen"),
                    ("initial-setup", "Einrichtungsparameter"),
                    ("options-flow", "Optionen-Flow mit Reitern"),
                    ("diagnostics", "Diagnose & Reparatur")
                ]
            },
            "network": {
                "title": "Netzwerk-, Firewall- & Standby-Architektur",
                "subtitle": "Port-Spezifikationen, IoT-VLAN-Firewall-Regeln, Wake-on-LAN und zweistufige Standby-Energieverwaltung.",
                "desc": "Netzwerkanforderungen, Port-Matrix (36669/tcp, 38400/tcp, 9/udp), IoT-VLAN-Isolation und Standby-Token für VIDAA OS.",
                "breadcrumb": "Netzwerk & Standby",
                "toc": [
                    ("offline-lan", "100% lokale LAN-Steuerung"),
                    ("port-matrix", "Port- & Protokoll-Matrix"),
                    ("vlan-firewall", "IoT-VLAN-Firewall-Regeln"),
                    ("power-standby", "Energie- & Standby-Architektur"),
                    ("standby-tokens", "Standby-Token-Lebenszyklus")
                ]
            },
            "automations": {
                "title": "Dienste, Automationen & Lovelace-Karten",
                "subtitle": "Aktionsdienste (vidaa.*), copy-paste YAML-Automationen und Lovelace-Fernbedienungskarten für 12 Apps.",
                "desc": "Aktionsdienste, YAML-Automationsrezepte und EN2G30H 12-App Lovelace-Fernbedienungsvorlagen.",
                "breadcrumb": "Dienste & Automationen",
                "toc": [
                    ("services", "Aktionsdienst-Referenz"),
                    ("automations", "YAML-Automationsbeispiele"),
                    ("lovelace", "Lovelace-Fernbedienungskarten")
                ]
            },
            "troubleshooting": {
                "title": "Fehlerbehebung & Diagnoseverfahren",
                "subtitle": "Diagnoseabläufe, Fehlercodetabellen, Nutzungsbedingungen-PIN-Lösung und Standalone-CLI-Tools.",
                "desc": "Fehlerbehebungshandbuch für die VIDAA Smart TV-Integration: Fehlercodes, PIN-Dialogbehebung und CLI-Tools.",
                "breadcrumb": "Fehlerbehebung",
                "toc": [
                    ("diagnostic-flow", "Schneller Diagnoseablauf"),
                    ("error-table", "Fehlercode-Referenz"),
                    ("pin-terms", "Problem: PIN-Dialog erscheint nicht"),
                    ("standby-sleep", "Problem: TV zeigt Nicht verfügbar"),
                    ("reauth-repairs", "Problem: Re-Authentifizierung & Reparaturen"),
                    ("cli-tools", "Standalone-CLI-Tools")
                ]
            }
        }
    },
    "es": {
        "ui": {
            "overview": "Visión general",
            "quick_start": "Inicio rápido",
            "parameters": "Parámetros",
            "network": "Red y modo de espera",
            "automations": "Automatizaciones",
            "troubleshooting": "Solución de problemas",
            "sidebar_getting_started": "Primeros pasos",
            "sidebar_overview": "Visión general y portal",
            "sidebar_quick_start": "Inicio rápido para principiantes",
            "sidebar_config": "Configuración y núcleo",
            "sidebar_parameters": "Parámetros y flujo de opciones",
            "sidebar_network": "Red y modo de espera",
            "sidebar_automations_group": "Automatizaciones y tarjetas",
            "sidebar_services_cards": "Servicios y tarjetas Lovelace",
            "sidebar_help": "Ayuda y diagnóstico",
            "sidebar_troubleshooting": "Solución de problemas y CLI",
            "sidebar_external": "Enlaces externos",
            "sidebar_github": "Repositorio GitHub ↗",
            "sidebar_releases": "Historial de versiones ↗",
            "breadcrumb_home": "Inicio",
            "breadcrumb_guides": "Guías",
            "toc_title": "En esta página",
            "pagination_prev": "Anterior",
            "pagination_next": "Siguiente",
            "footer_maintained_by": "Integración VIDAA Smart TV mantenida por",
            "footer_license_prefix": "Publicado bajo la",
            "footer_support": "Apoyar en Ko-fi ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Guía de inicio rápido para principiantes",
                "subtitle": "Vincule su Smart TV o proyector VIDAA con Home Assistant en menos de 3 minutos sin comandos.",
                "desc": "Guía de configuración en 3 minutos para VIDAA Smart TV en Home Assistant. Extraiga la clave El.p12 y vincule con PIN.",
                "breadcrumb": "Inicio rápido",
                "toc": [
                    ("overview", "Visión general"),
                    ("prerequisites", "Requisitos previos"),
                    ("step-1", "Paso 1: Instalar en Marketplace"),
                    ("step-2", "Paso 2: Descargar app"),
                    ("step-3", "Paso 3: Colocar en HA"),
                    ("step-4", "Paso 4: PIN en pantalla"),
                    ("next-steps", "Próximos pasos")
                ]
            },
            "parameters": {
                "title": "Parámetros de configuración y opciones",
                "subtitle": "Referencia completa de parámetros de instalación, flujo de opciones por pestañas y entidades compatibles.",
                "desc": "Guía de referencia de parámetros, 9 plataformas de entidades y ajustes de opciones en la integración VIDAA.",
                "breadcrumb": "Parámetros y opciones",
                "toc": [
                    ("architecture", "Arquitectura Local Push"),
                    ("entities-matrix", "Entidades compatibles"),
                    ("limitations", "Limitaciones conocidas"),
                    ("initial-setup", "Parámetros de instalación"),
                    ("options-flow", "Flujo de opciones con pestañas"),
                    ("diagnostics", "Diagnóstico y reparación")
                ]
            },
            "network": {
                "title": "Arquitectura de red, firewall y modo de espera",
                "subtitle": "Puertos de red, reglas de firewall para VLAN IoT, Wake-on-LAN y gestión de energía en espera.",
                "desc": "Requisitos de red, matriz de puertos (36669/tcp, 38400/tcp, 9/udp), aislamiento de VLAN y tokens de espera.",
                "breadcrumb": "Red y modo de espera",
                "toc": [
                    ("offline-lan", "Control 100% local sin internet"),
                    ("port-matrix", "Matriz de puertos y protocolos"),
                    ("vlan-firewall", "Reglas de firewall para VLAN IoT"),
                    ("power-standby", "Arquitectura de energía y espera"),
                    ("standby-tokens", "Ciclo de vida del token de espera")
                ]
            },
            "automations": {
                "title": "Servicios, automatizaciones y tarjetas Lovelace",
                "subtitle": "Servicios de acción (vidaa.*), recetas de automatización en YAML y plantillas de tarjetas para 12 apps.",
                "desc": "Servicios de acción, ejemplos de automatización en YAML y tarjetas de control remoto Lovelace para VIDAA.",
                "breadcrumb": "Servicios y automatizaciones",
                "toc": [
                    ("services", "Referencia de servicios"),
                    ("automations", "Ejemplos de automatizaciones"),
                    ("lovelace", "Tarjetas remotas Lovelace")
                ]
            },
            "troubleshooting": {
                "title": "Solución de problemas y procedimientos de diagnóstico",
                "subtitle": "Flujos de diagnóstico, tabla de códigos de error, solución para PIN de términos y herramientas CLI.",
                "desc": "Guía de solución de problemas para VIDAA Smart TV: tabla de errores, solución de PIN y herramientas de prueba CLI.",
                "breadcrumb": "Solución de problemas",
                "toc": [
                    ("diagnostic-flow", "Flujo rápido de diagnóstico"),
                    ("error-table", "Referencia de códigos de error"),
                    ("pin-terms", "Problema: El PIN no aparece"),
                    ("standby-sleep", "Problema: TV aparece No disponible"),
                    ("reauth-repairs", "Problema: Reautenticación y reparaciones"),
                    ("cli-tools", "Herramientas CLI independientes")
                ]
            }
        }
    },
    "fr": {
        "ui": {
            "overview": "Aperçu",
            "quick_start": "Démarrage rapide",
            "parameters": "Paramètres",
            "network": "Réseau & Veille",
            "automations": "Automatisations",
            "troubleshooting": "Dépannage",
            "sidebar_getting_started": "Pour commencer",
            "sidebar_overview": "Aperçu & Portail",
            "sidebar_quick_start": "Démarrage rapide débutant",
            "sidebar_config": "Configuration & Base",
            "sidebar_parameters": "Paramètres & Flux d'options",
            "sidebar_network": "Réseau & Mise en veille",
            "sidebar_automations_group": "Automatisations & Cartes",
            "sidebar_services_cards": "Services & Cartes Lovelace",
            "sidebar_help": "Aide & Diagnostics",
            "sidebar_troubleshooting": "Dépannage & CLI",
            "sidebar_external": "Liens externes",
            "sidebar_github": "Dépôt GitHub ↗",
            "sidebar_releases": "Notes de version ↗",
            "breadcrumb_home": "Accueil",
            "breadcrumb_guides": "Guides",
            "toc_title": "Sur cette page",
            "pagination_prev": "Précédent",
            "pagination_next": "Suivant",
            "footer_maintained_by": "Intégration VIDAA Smart TV maintenue par",
            "footer_license_prefix": "Publié sous la",
            "footer_support": "Soutenir sur Ko-fi ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Guide de démarrage rapide pour débutants",
                "subtitle": "Associez votre téléviseur ou projecteur VIDAA à Home Assistant en moins de 3 minutes sans ligne de commande.",
                "desc": "Configuration en 3 minutes pour l'intégration VIDAA Smart TV. Extrayez le certificat El.p12 et saisissez le code PIN.",
                "breadcrumb": "Démarrage rapide",
                "toc": [
                    ("overview", "Aperçu"),
                    ("prerequisites", "Prérequis"),
                    ("step-1", "Étape 1 : Installer sur Marketplace"),
                    ("step-2", "Étape 2 : Extraire la clé"),
                    ("step-3", "Étape 3 : Placer dans HA"),
                    ("step-4", "Étape 4 : Code PIN écran"),
                    ("next-steps", "Prochaines étapes")
                ]
            },
            "parameters": {
                "title": "Paramètres de configuration et d'options",
                "subtitle": "Référence complète des paramètres initiaux, flux d'options par onglets, entités supportées et limitations.",
                "desc": "Guide de référence de tous les paramètres, 9 plates-formes d'entités et options de l'intégration VIDAA.",
                "breadcrumb": "Paramètres & Options",
                "toc": [
                    ("architecture", "Architecture Local Push"),
                    ("entities-matrix", "Entités prises en charge"),
                    ("limitations", "Limitations connues"),
                    ("initial-setup", "Paramètres de configuration"),
                    ("options-flow", "Flux d'options à onglets"),
                    ("diagnostics", "Diagnostic & Réparation")
                ]
            },
            "network": {
                "title": "Architecture réseau, pare-feu et mise en veille",
                "subtitle": "Spécifications des ports, règles de pare-feu VLAN IoT, Wake-on-LAN et gestion de l'alimentation en veille.",
                "desc": "Exigences réseau, matrice des ports (36669/tcp, 38400/tcp, 9/udp), isolation VLAN IoT et jetons de veille.",
                "breadcrumb": "Réseau & Veille",
                "toc": [
                    ("offline-lan", "Contrôle 100% local hors ligne"),
                    ("port-matrix", "Matrice des ports et protocoles"),
                    ("vlan-firewall", "Règles pare-feu VLAN IoT"),
                    ("power-standby", "Architecture énergie et veille"),
                    ("standby-tokens", "Cycle de vie des jetons de veille")
                ]
            },
            "automations": {
                "title": "Services, automatisations et cartes Lovelace",
                "subtitle": "Services d'action (vidaa.*), recettes d'automatisation YAML prêtes à copier et cartes télécommande Lovelace.",
                "desc": "Services personnalisés, recettes d'automatisation YAML et modèles de télécommande Lovelace pour VIDAA.",
                "breadcrumb": "Automatisations & Cartes",
                "toc": [
                    ("services", "Référence des services d'action"),
                    ("automations", "Exemples d'automatisations YAML"),
                    ("lovelace", "Cartes télécommande Lovelace")
                ]
            },
            "troubleshooting": {
                "title": "Dépannage et procédures de diagnostic",
                "subtitle": "Procédure de diagnostic, tableau des codes d'erreur, solution au problème de PIN et outils CLI autonomes.",
                "desc": "Guide de dépannage pour l'intégration VIDAA Smart TV : table d'erreurs, résolution du code PIN et outils CLI.",
                "breadcrumb": "Dépannage",
                "toc": [
                    ("diagnostic-flow", "Procédure de diagnostic rapide"),
                    ("error-table", "Référence des codes d'erreur"),
                    ("pin-terms", "Problème : Le PIN n'apparaît pas"),
                    ("standby-sleep", "Problème : TV marquée Indisponible"),
                    ("reauth-repairs", "Problème : Réauthentification et réparations"),
                    ("cli-tools", "Outils CLI autonomes")
                ]
            }
        }
    },
    "it": {
        "ui": {
            "overview": "Panoramica",
            "quick_start": "Guida rapida",
            "parameters": "Parametri",
            "network": "Rete e standby",
            "automations": "Automazioni",
            "troubleshooting": "Risoluzione problemi",
            "sidebar_getting_started": "Primi passi",
            "sidebar_overview": "Panoramica e portale",
            "sidebar_quick_start": "Guida rapida per principianti",
            "sidebar_config": "Configurazione e base",
            "sidebar_parameters": "Parametri e flusso opzioni",
            "sidebar_network": "Rete e modalità standby",
            "sidebar_automations_group": "Automazioni e schede",
            "sidebar_services_cards": "Servizi e schede Lovelace",
            "sidebar_help": "Aiuto e diagnostica",
            "sidebar_troubleshooting": "Risoluzione problemi e CLI",
            "sidebar_external": "Collegamenti esterni",
            "sidebar_github": "Repository GitHub ↗",
            "sidebar_releases": "Registro versioni ↗",
            "breadcrumb_home": "Home",
            "breadcrumb_guides": "Guide",
            "toc_title": "In questa pagina",
            "pagination_prev": "Precedente",
            "pagination_next": "Successivo",
            "footer_maintained_by": "Integrazione VIDAA Smart TV gestita da",
            "footer_license_prefix": "Rilasciato sotto la",
            "footer_support": "Supporta su Ko-fi ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Guida rapida introduttiva per principianti",
                "subtitle": "Abbina la tua Smart TV o proiettore VIDAA a Home Assistant in meno di 3 minuti senza terminale.",
                "desc": "Guida rapida per integrare VIDAA Smart TV in Home Assistant. Estrai il certificato El.p12 e inserisci il PIN.",
                "breadcrumb": "Guida rapida",
                "toc": [
                    ("overview", "Panoramica"),
                    ("prerequisites", "Prerequisiti"),
                    ("step-1", "Passo 1: Installa su Marketplace"),
                    ("step-2", "Passo 2: Estrai chiave"),
                    ("step-3", "Passo 3: Inserisci in HA"),
                    ("step-4", "Passo 4: PIN a schermo"),
                    ("next-steps", "Passaggi successivi")
                ]
            },
            "parameters": {
                "title": "Parametri di configurazione e opzioni",
                "subtitle": "Riferimento completo per parametri di configurazione iniziale, flusso opzioni a schede ed entità supportate.",
                "desc": "Guida di riferimento a tutti i parametri, 9 piattaforme di entità e opzioni avanzate nell'integrazione VIDAA.",
                "breadcrumb": "Parametri e opzioni",
                "toc": [
                    ("architecture", "Architettura Local Push"),
                    ("entities-matrix", "Entità supportate"),
                    ("limitations", "Limitazioni note"),
                    ("initial-setup", "Parametri di installazione"),
                    ("options-flow", "Flusso opzioni a schede"),
                    ("diagnostics", "Diagnostica e ripristino")
                ]
            },
            "network": {
                "title": "Architettura di rete, firewall e modalità standby",
                "subtitle": "Specifiche porte di rete, regole firewall VLAN IoT, Wake-on-LAN e gestione dell'alimentazione in standby.",
                "desc": "Requisiti di rete, matrice delle porte (36669/tcp, 38400/tcp, 9/udp), isolamento VLAN IoT e token di standby.",
                "breadcrumb": "Rete e standby",
                "toc": [
                    ("offline-lan", "Controllo 100% locale offline"),
                    ("port-matrix", "Matrice porte e protocolli"),
                    ("vlan-firewall", "Regole firewall per VLAN IoT"),
                    ("power-standby", "Architettura standby ed energia"),
                    ("standby-tokens", "Ciclo di vita token di standby")
                ]
            },
            "automations": {
                "title": "Servizi, automazioni e schede Lovelace",
                "subtitle": "Servizi di azione (vidaa.*), ricette di automazione YAML pronte e schede telecomando Lovelace.",
                "desc": "Servizi di azione dedicati, esempi di automazioni YAML e schede Lovelace telecomando per VIDAA.",
                "breadcrumb": "Automazioni e schede",
                "toc": [
                    ("services", "Riferimento servizi di azione"),
                    ("automations", "Esempi di automazioni YAML"),
                    ("lovelace", "Schede telecomando Lovelace")
                ]
            },
            "troubleshooting": {
                "title": "Risoluzione problemi e procedure di diagnostica",
                "subtitle": "Flussi di diagnostica, tabella dei codici di errore, risoluzione PIN e strumenti CLI autonomi.",
                "desc": "Guida alla risoluzione dei problemi per VIDAA Smart TV: codici errore, risoluzione PIN e strumenti di test CLI.",
                "breadcrumb": "Risoluzione problemi",
                "toc": [
                    ("diagnostic-flow", "Flusso rapido di diagnostica"),
                    ("error-table", "Riferimento codici di errore"),
                    ("pin-terms", "Problema: Il PIN non appare"),
                    ("standby-sleep", "Problema: TV risulta Non disponibile"),
                    ("reauth-repairs", "Problema: Riconnessione e riparazioni"),
                    ("cli-tools", "Strumenti CLI autonomi")
                ]
            }
        }
    },
    "pt": {
        "ui": {
            "overview": "Visão geral",
            "quick_start": "Início rápido",
            "parameters": "Parâmetros",
            "network": "Rede e standby",
            "automations": "Automações",
            "troubleshooting": "Resolução de problemas",
            "sidebar_getting_started": "Primeiros passos",
            "sidebar_overview": "Visão geral e portal",
            "sidebar_quick_start": "Início rápido para iniciantes",
            "sidebar_config": "Configuração e base",
            "sidebar_parameters": "Parâmetros e fluxo de opções",
            "sidebar_network": "Rede e modo de espera",
            "sidebar_automations_group": "Automações e cartões",
            "sidebar_services_cards": "Serviços e cartões Lovelace",
            "sidebar_help": "Ajuda e diagnóstico",
            "sidebar_troubleshooting": "Resolução de problemas e CLI",
            "sidebar_external": "Links externos",
            "sidebar_github": "Repositório GitHub ↗",
            "sidebar_releases": "Notas de lançamento ↗",
            "breadcrumb_home": "Início",
            "breadcrumb_guides": "Guias",
            "toc_title": "Nesta página",
            "pagination_prev": "Anterior",
            "pagination_next": "Seguinte",
            "footer_maintained_by": "Integração VIDAA Smart TV mantida por",
            "footer_license_prefix": "Disponibilizado sob a",
            "footer_support": "Apoiar no Ko-fi ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Guia de início rápido para iniciantes",
                "subtitle": "Emparelhe a sua Smart TV ou projetor VIDAA com o Home Assistant em menos de 3 minutos sem terminal.",
                "desc": "Guia de instalação em 3 minutos para VIDAA Smart TV no Home Assistant. Extraia o ficheiro El.p12 e emparelhe por PIN.",
                "breadcrumb": "Início rápido",
                "toc": [
                    ("overview", "Visão geral"),
                    ("prerequisites", "Pré-requisitos"),
                    ("step-1", "Passo 1: Instalar no Marketplace"),
                    ("step-2", "Passo 2: Extrair a chave"),
                    ("step-3", "Passo 3: Colocar no HA"),
                    ("step-4", "Passo 4: PIN no ecrã"),
                    ("next-steps", "Passos seguintes")
                ]
            },
            "parameters": {
                "title": "Parâmetros de configuração e opções",
                "subtitle": "Referência completa de parâmetros de configuração inicial, fluxo de opções por separadores e entidades suportadas.",
                "desc": "Guia de referência de todos os parâmetros, 9 plataformas de entidades e opções na integração VIDAA.",
                "breadcrumb": "Parâmetros e opções",
                "toc": [
                    ("architecture", "Arquitetura Local Push"),
                    ("entities-matrix", "Entidades suportadas"),
                    ("limitations", "Limitações conhecidas"),
                    ("initial-setup", "Parâmetros de instalação"),
                    ("options-flow", "Fluxo de opções por separadores"),
                    ("diagnostics", "Diagnóstico e reparação")
                ]
            },
            "network": {
                "title": "Arquitetura de rede, firewall e modo de espera",
                "subtitle": "Especificações de portas de rede, regras de firewall para VLAN IoT, Wake-on-LAN e gestão de energia em espera.",
                "desc": "Requisitos de rede, matriz de portas (36669/tcp, 38400/tcp, 9/udp), isolamento de VLAN IoT e tokens de espera.",
                "breadcrumb": "Rede e modo de espera",
                "toc": [
                    ("offline-lan", "Controlo 100% local sem internet"),
                    ("port-matrix", "Matriz de portas e protocolos"),
                    ("vlan-firewall", "Regras de firewall para VLAN IoT"),
                    ("power-standby", "Arquitetura de energia e espera"),
                    ("standby-tokens", "Ciclo de vida do token de espera")
                ]
            },
            "automations": {
                "title": "Serviços, automações e cartões Lovelace",
                "subtitle": "Serviços de ação (vidaa.*), receitas de automação YAML prontas a usar e cartões de controlo remoto Lovelace.",
                "desc": "Serviços de ação personalizados, receitas de automação YAML e cartões de controlo remoto Lovelace para VIDAA.",
                "breadcrumb": "Automações e cartões",
                "toc": [
                    ("services", "Referência de serviços de ação"),
                    ("automations", "Exemplos de automações YAML"),
                    ("lovelace", "Cartões remotos Lovelace")
                ]
            },
            "troubleshooting": {
                "title": "Resolução de problemas e procedimentos de diagnóstico",
                "subtitle": "Fluxos de diagnóstico, tabela de códigos de erro, solução para PIN de termos de utilização e ferramentas CLI.",
                "desc": "Guia de resolução de problemas para VIDAA Smart TV: tabela de erros, resolução de PIN e ferramentas de teste CLI.",
                "breadcrumb": "Resolução de problemas",
                "toc": [
                    ("diagnostic-flow", "Fluxo de diagnóstico rápido"),
                    ("error-table", "Referência de códigos de erro"),
                    ("pin-terms", "Problema: O PIN não surge no ecrã"),
                    ("standby-sleep", "Problema: TV surge como Indisponível"),
                    ("reauth-repairs", "Problema: Reautenticação e reparações"),
                    ("cli-tools", "Ferramentas CLI autónomas")
                ]
            }
        }
    },
    "pt-br": {
        "ui": {
            "overview": "Visão geral",
            "quick_start": "Início rápido",
            "parameters": "Parâmetros",
            "network": "Rede e standby",
            "automations": "Automações",
            "troubleshooting": "Solução de problemas",
            "sidebar_getting_started": "Primeiros passos",
            "sidebar_overview": "Visão geral e portal",
            "sidebar_quick_start": "Início rápido para iniciantes",
            "sidebar_config": "Configuração e base",
            "sidebar_parameters": "Parâmetros e fluxo de opções",
            "sidebar_network": "Rede e modo de espera",
            "sidebar_automations_group": "Automações e cartões",
            "sidebar_services_cards": "Serviços e cartões Lovelace",
            "sidebar_help": "Ajuda e diagnóstico",
            "sidebar_troubleshooting": "Solução de problemas e CLI",
            "sidebar_external": "Links externos",
            "sidebar_github": "Repositório GitHub ↗",
            "sidebar_releases": "Histórico de versões ↗",
            "breadcrumb_home": "Início",
            "breadcrumb_guides": "Guias",
            "toc_title": "Nesta página",
            "pagination_prev": "Anterior",
            "pagination_next": "Próximo",
            "footer_maintained_by": "Integração VIDAA Smart TV mantida por",
            "footer_license_prefix": "Publicado sob a",
            "footer_support": "Apoiar no Ko-fi ☕"
        },
        "pages": {
            "quick-start": {
                "title": "Guia de início rápido para iniciantes",
                "subtitle": "Emparelhe sua Smart TV ou projetor VIDAA com o Home Assistant em menos de 3 minutos sem terminal.",
                "desc": "Guia de instalação em 3 minutos para VIDAA Smart TV no Home Assistant. Extraia o arquivo El.p12 e emparelhe por PIN.",
                "breadcrumb": "Início rápido",
                "toc": [
                    ("overview", "Visão geral"),
                    ("prerequisites", "Pré-requisitos"),
                    ("step-1", "Passo 1: Instalar no Marketplace"),
                    ("step-2", "Passo 2: Extrair a chave"),
                    ("step-3", "Passo 3: Colocar no HA"),
                    ("step-4", "Passo 4: PIN na tela"),
                    ("next-steps", "Próximos passos")
                ]
            },
            "parameters": {
                "title": "Parâmetros de configuração e opções",
                "subtitle": "Referência completa de parâmetros de configuração inicial, fluxo de opções por abas e entidades suportadas.",
                "desc": "Guia de referência de todos os parâmetros, 9 plataformas de entidades e opções na integração VIDAA.",
                "breadcrumb": "Parâmetros e opções",
                "toc": [
                    ("architecture", "Arquitetura Local Push"),
                    ("entities-matrix", "Entidades suportadas"),
                    ("limitations", "Limitações conhecidas"),
                    ("initial-setup", "Parâmetros de instalação"),
                    ("options-flow", "Fluxo de opções em abas"),
                    ("diagnostics", "Diagnóstico e reparo")
                ]
            },
            "network": {
                "title": "Arquitetura de rede, firewall e modo de espera",
                "subtitle": "Especificações de portas de rede, regras de firewall para VLAN IoT, Wake-on-LAN e gerenciamento de energia em espera.",
                "desc": "Requisitos de rede, matriz de portas (36669/tcp, 38400/tcp, 9/udp), isolamento de VLAN IoT e tokens de espera.",
                "breadcrumb": "Rede e modo de espera",
                "toc": [
                    ("offline-lan", "Controle 100% local sem internet"),
                    ("port-matrix", "Matriz de portas e protocolos"),
                    ("vlan-firewall", "Regras de firewall para VLAN IoT"),
                    ("power-standby", "Arquitetura de energia e espera"),
                    ("standby-tokens", "Ciclo de vida do token de espera")
                ]
            },
            "automations": {
                "title": "Serviços, automações e cartões Lovelace",
                "subtitle": "Serviços de ação (vidaa.*), receitas de automação YAML prontas para usar e cartões de controle remoto Lovelace.",
                "desc": "Serviços de ação personalizados, receitas de automação YAML e cartões de controle remoto Lovelace para VIDAA.",
                "breadcrumb": "Automações e cartões",
                "toc": [
                    ("services", "Referência de serviços de ação"),
                    ("automations", "Exemplos de automações YAML"),
                    ("lovelace", "Cartões remotos Lovelace")
                ]
            },
            "troubleshooting": {
                "title": "Solução de problemas e procedimentos de diagnóstico",
                "subtitle": "Fluxos de diagnóstico, tabela de códigos de erro, solução para PIN de termos de uso e ferramentas CLI.",
                "desc": "Guia de solução de problemas para VIDAA Smart TV: tabela de erros, resolução de PIN e ferramentas de teste CLI.",
                "breadcrumb": "Solução de problemas",
                "toc": [
                    ("diagnostic-flow", "Fluxo de diagnóstico rápido"),
                    ("error-table", "Referência de códigos de erro"),
                    ("pin-terms", "Problema: O PIN não aparece na tela"),
                    ("standby-sleep", "Problema: TV aparece como Indisponível"),
                    ("reauth-repairs", "Problema: Reautenticação e reparos"),
                    ("picture-sound-limits", "Limites imagem/som"),
                    ("cli-tools", "Ferramentas CLI autônomas")
                ]
            }
        }
    },
    "pl": {
        "ui": {
            "overview": "Przegląd",
            "quick_start": "Szybki start",
            "parameters": "Parametry",
            "network": "Sieć i czuwanie",
            "automations": "Automatyzacje",
            "troubleshooting": "Rozwiązywanie problemów",
            "sidebar_getting_started": "Pierwsze kroki",
            "sidebar_overview": "Przegląd i portal",
            "sidebar_quick_start": "Szybki start",
            "sidebar_config": "Konfiguracja",
            "sidebar_parameters": "Parametry i opcje",
            "sidebar_network": "Sieć i tryb czuwania",
            "sidebar_automations_group": "Automatyzacje i karty",
            "sidebar_services_cards": "Usługi i karty Lovelace",
            "sidebar_help": "Pomoc i diagnostyka",
            "sidebar_troubleshooting": "Diagnostyka i CLI",
            "sidebar_external": "Linki zewnętrzne",
            "sidebar_github": "Repozytorium GitHub ↗",
            "sidebar_releases": "Lista zmian ↗",
            "breadcrumb_home": "Strona główna",
            "breadcrumb_guides": "Poradniki",
            "toc_title": "Na tej stronie",
            "pagination_prev": "Poprzednia",
            "pagination_next": "Następna",
            "footer_maintained_by": "Integracja VIDAA Smart TV utrzymywana przez",
            "footer_license_prefix": "Wydano na licencji",
            "footer_support": "Wesprzyj na Ko-fi ☕",
        },
        "pages": {
            "quick-start": {
                "title": "Szybki start dla początkujących",
                "subtitle": "Sparuj swój telewizor lub projektor VIDAA z Home Assistant w 2 minuty dzięki przesyłaniu certyfikatu w przeglądarce.",
                "desc": "Poradnik konfiguracji VIDAA Smart TV w Home Assistant: instalacja HACS, przesłanie .apk/.p12 i parowanie PIN.",
                "breadcrumb": "Szybki start",
                "toc": [
                    ("overview", "Przegląd"),
                    ("prerequisites", "Wymagania"),
                    ("step-1", "Krok 1: HACS"),
                    ("step-2", "Krok 2: Pobierz aplikację"),
                    ("step-3", "Krok 3: Prześlij w HA"),
                    ("step-4", "Krok 4: IP i PIN"),
                    ("next-steps", "Następne kroki"),
                ],
            },
            "parameters": {
                "title": "Konfiguracja i parametry",
                "subtitle": "Pełna dokumentacja obsługiwanych encji, zakładek opcji i znanych ograniczeń.",
                "desc": "Dokumentacja parametrów integracji VIDAA Smart TV w Home Assistant.",
                "breadcrumb": "Parametry",
                "toc": [
                    ("architecture", "Lokalny Push"),
                    ("entities-matrix", "Obsługiwane encje"),
                    ("limitations", "Znane ograniczenia"),
                    ("initial-setup", "Konfiguracja wstępna"),
                    ("options-flow", "Zakładki opcji"),
                    ("diagnostics", "Diagnostyka i naprawa"),
                ],
            },
            "network": {
                "title": "Sieć i tryb czuwania",
                "subtitle": "Izolacja VLAN IoT, wymagane porty, dwustopniowe czuwanie i Wake-on-LAN.",
                "desc": "Przewodnik sieciowy i Wake-on-LAN dla telewizorów VIDAA OS w Home Assistant.",
                "breadcrumb": "Sieć i czuwanie",
                "toc": [
                    ("offline-lan", "100% LAN"),
                    ("port-matrix", "Porty i protokoły"),
                    ("vlan-firewall", "Zapora VLAN IoT"),
                    ("power-standby", "Zasilanie i czuwanie"),
                    ("standby-tokens", "Tokeny w czuwaniu"),
                ],
            },
            "automations": {
                "title": "Usługi i karty Lovelace",
                "subtitle": "Dokumentacja usług akcji, gotowe automatyzacje YAML i szablony kart pilota.",
                "desc": "Przykłady automatyzacji YAML i kart Lovelace dla VIDAA Smart TV.",
                "breadcrumb": "Automatyzacje",
                "toc": [
                    ("services", "Usługi akcji"),
                    ("automations", "Przykłady YAML"),
                    ("lovelace", "Karty Lovelace"),
                ],
            },
            "troubleshooting": {
                "title": "Rozwiązywanie problemów i CLI",
                "subtitle": "Diagnostyka błędów, brak PIN, tryb niedostępny i narzędzia CLI.",
                "desc": "Poradnik rozwiązywania problemów dla integracji VIDAA Smart TV w Home Assistant.",
                "breadcrumb": "Rozwiązywanie problemów",
                "toc": [
                    ("diagnostic-flow", "Szybka ścieżka"),
                    ("error-table", "Tabela błędów"),
                    ("pin-terms", "Brak PIN na ekranie"),
                    ("standby-sleep", "Status niedostępny"),
                    ("reauth-repairs", "Utrata tokenu i naprawa"),
                    ("picture-sound-limits", "Limity obrazu i dźwięku"),
                    ("cli-tools", "Narzędzia CLI"),
                ],
            },
        },
    },
    "ru": {
        "ui": {
            "overview": "Обзор",
            "quick_start": "Быстрый старт",
            "parameters": "Параметры",
            "network": "Сеть и ожидание",
            "automations": "Автоматизации",
            "troubleshooting": "Диагностика",
            "sidebar_getting_started": "Начало работы",
            "sidebar_overview": "Обзор и портал",
            "sidebar_quick_start": "Быстрый старт",
            "sidebar_config": "Конфигурация",
            "sidebar_parameters": "Параметры и опции",
            "sidebar_network": "Сеть и режим ожидания",
            "sidebar_automations_group": "Автоматизации и карточки",
            "sidebar_services_cards": "Сервисы и карточки Lovelace",
            "sidebar_help": "Помощь и диагностика",
            "sidebar_troubleshooting": "Диагностика и CLI",
            "sidebar_external": "Внешние ссылки",
            "sidebar_github": "Репозиторий GitHub ↗",
            "sidebar_releases": "Список изменений ↗",
            "breadcrumb_home": "Главная",
            "breadcrumb_guides": "Руководства",
            "toc_title": "На этой странице",
            "pagination_prev": "Назад",
            "pagination_next": "Далее",
            "footer_maintained_by": "Интеграция VIDAA Smart TV поддерживается",
            "footer_license_prefix": "Распространяется под лицензией",
            "footer_support": "Поддержать на Ko-fi ☕",
        },
        "pages": {
            "quick-start": {
                "title": "Быстрый старт для новичков",
                "subtitle": "Подключите телевизор или проектор VIDAA к Home Assistant за 2 минуты с загрузкой сертификата через браузер.",
                "desc": "Пошаговая настройка VIDAA Smart TV в Home Assistant: HACS, загрузка .apk/.p12 и ввод PIN.",
                "breadcrumb": "Быстрый старт",
                "toc": [
                    ("overview", "Обзор"),
                    ("prerequisites", "Что понадобится"),
                    ("step-1", "Шаг 1: HACS"),
                    ("step-2", "Шаг 2: Скачать файл"),
                    ("step-3", "Шаг 3: Загрузить в HA"),
                    ("step-4", "Шаг 4: IP и PIN"),
                    ("next-steps", "Следующие шаги"),
                ],
            },
            "parameters": {
                "title": "Конфигурация и параметры",
                "subtitle": "Полный справочник поддерживаемых сущностей, вкладок настроек и ограничений.",
                "desc": "Справочник параметров интеграции VIDAA Smart TV в Home Assistant.",
                "breadcrumb": "Параметры",
                "toc": [
                    ("architecture", "Локальный Push"),
                    ("entities-matrix", "Поддерживаемые сущности"),
                    ("limitations", "Ограничения"),
                    ("initial-setup", "Начальная настройка"),
                    ("options-flow", "Вкладки опций"),
                    ("diagnostics", "Диагностика и ремонт"),
                ],
            },
            "network": {
                "title": "Сеть и режим ожидания",
                "subtitle": "Изоляция IoT VLAN, порты, двухуровневый режим ожидания и Wake-on-LAN.",
                "desc": "Настройка сети, фаервола и Wake-on-LAN для ТВ VIDAA OS в Home Assistant.",
                "breadcrumb": "Сеть и ожидание",
                "toc": [
                    ("offline-lan", "100% локально"),
                    ("port-matrix", "Порты и протоколы"),
                    ("vlan-firewall", "Правила IoT VLAN"),
                    ("power-standby", "Питание и standby"),
                    ("standby-tokens", "Токены в standby"),
                ],
            },
            "automations": {
                "title": "Сервисы и карточки Lovelace",
                "subtitle": "Справочник сервисов, готовые YAML-автоматизации и шаблоны карточек пульта.",
                "desc": "Примеры YAML-автоматизаций и карточек Lovelace для VIDAA Smart TV.",
                "breadcrumb": "Автоматизации",
                "toc": [
                    ("services", "Сервисы действий"),
                    ("automations", "Примеры YAML"),
                    ("lovelace", "Карточки Lovelace"),
                ],
            },
            "troubleshooting": {
                "title": "Диагностика и CLI",
                "subtitle": "Решение проблем, отсутствие PIN, статус «недоступен» и CLI-инструменты.",
                "desc": "Руководство по решению проблем интеграции VIDAA Smart TV в Home Assistant.",
                "breadcrumb": "Диагностика",
                "toc": [
                    ("diagnostic-flow", "Быстрая проверка"),
                    ("error-table", "Таблица ошибок"),
                    ("pin-terms", "Нет PIN на экране"),
                    ("standby-sleep", "Статус недоступен"),
                    ("reauth-repairs", "Потеря токена и ремонт"),
                    ("picture-sound-limits", "Ограничения ТВ"),
                    ("cli-tools", "CLI-утилиты"),
                ],
            },
        },
    },
    "sr": {
        "ui": {
            "overview": "Преглед",
            "quick_start": "Брзи почетак",
            "parameters": "Параметри",
            "network": "Мрежа и приправност",
            "automations": "Аутоматизације",
            "troubleshooting": "Решавање проблема",
            "sidebar_getting_started": "Почетак",
            "sidebar_overview": "Преглед и портал",
            "sidebar_quick_start": "Брзи почетак",
            "sidebar_config": "Конфигурација",
            "sidebar_parameters": "Параметри и опције",
            "sidebar_network": "Мрежа и приправност",
            "sidebar_automations_group": "Аутоматизације и картице",
            "sidebar_services_cards": "Сервиси и Lovelace картице",
            "sidebar_help": "Помоћ и дијагностика",
            "sidebar_troubleshooting": "Дијагностика и CLI",
            "sidebar_external": "Спољни линкови",
            "sidebar_github": "GitHub репозиторијум ↗",
            "sidebar_releases": "Листа измена ↗",
            "breadcrumb_home": "Почетна",
            "breadcrumb_guides": "Водичи",
            "toc_title": "На овој страници",
            "pagination_prev": "Претходна",
            "pagination_next": "Следећа",
            "footer_maintained_by": "VIDAA Smart TV интеграцију одржава",
            "footer_license_prefix": "Објављено под лиценцом",
            "footer_support": "Подржите на Ko-fi ☕",
        },
        "pages": {
            "quick-start": {
                "title": "Брзи почетак за почетнике",
                "subtitle": "Повежите VIDAA Smart TV или пројектор са Home Assistant-ом за 2 минута отпремањем сертификата у прегледачу.",
                "desc": "Водич за подешавање VIDAA Smart TV интеграције у Home Assistant-у: HACS, отпремање у прегледачу и PIN.",
                "breadcrumb": "Брзи почетак",
                "toc": [
                    ("overview", "Преглед"),
                    ("prerequisites", "Шта вам је потребно"),
                    ("step-1", "Корак 1: HACS"),
                    ("step-2", "Корак 2: Преузмите апликацију"),
                    ("step-3", "Корак 3: Отпремите у HA"),
                    ("step-4", "Корак 4: IP и PIN"),
                    ("next-steps", "Следећи кораци"),
                ],
            },
            "parameters": {
                "title": "Конфигурација и параметри",
                "subtitle": "Детаљан преглед подржаних ентитета, картица опција и ограничења.",
                "desc": "Референца параметара за VIDAA Smart TV интеграцију у Home Assistant-у.",
                "breadcrumb": "Параметри",
                "toc": [
                    ("architecture", "Локални Push"),
                    ("entities-matrix", "Подржани ентитети"),
                    ("limitations", "Ограничења"),
                    ("initial-setup", "Почетно подешавање"),
                    ("options-flow", "Картице опција"),
                    ("diagnostics", "Дијагностика и поправка"),
                ],
            },
            "network": {
                "title": "Мрежа и режим приправности",
                "subtitle": "Изолација IoT VLAN-а, портови, двостепена приправност и Wake-on-LAN.",
                "desc": "Мрежни и Wake-on-LAN водич за VIDAA OS у Home Assistant-у.",
                "breadcrumb": "Мрежа и приправност",
                "toc": [
                    ("offline-lan", "100% локално"),
                    ("port-matrix", "Портови и протоколи"),
                    ("vlan-firewall", "IoT VLAN правила"),
                    ("power-standby", "Напајање и приправност"),
                    ("standby-tokens", "Токени у приправности"),
                ],
            },
            "automations": {
                "title": "Сервиси и Lovelace картице",
                "subtitle": "Референца сервиса, YAML аутоматизације и шаблони картица даљинског.",
                "desc": "YAML аутоматизације и Lovelace картице за VIDAA Smart TV.",
                "breadcrumb": "Аутоматизације",
                "toc": [
                    ("services", "Сервиси акција"),
                    ("automations", "YAML примери"),
                    ("lovelace", "Lovelace картице"),
                ],
            },
            "troubleshooting": {
                "title": "Решавање проблема и CLI",
                "subtitle": "Дијагностика грешака, изостанак PIN-а, недоступност и CLI алати.",
                "desc": "Водич за решавање проблема VIDAA Smart TV интеграције.",
                "breadcrumb": "Решавање проблема",
                "toc": [
                    ("diagnostic-flow", "Брза дијагностика"),
                    ("error-table", "Табела грешака"),
                    ("pin-terms", "Нема PIN-а на екрану"),
                    ("standby-sleep", "Статус недоступан"),
                    ("reauth-repairs", "Губитак токена и поправка"),
                    ("picture-sound-limits", "Ограничења слике/звука"),
                    ("cli-tools", "CLI алати"),
                ],
            },
        },
    },
    "sr-latn": {
        "ui": {
            "overview": "Pregled",
            "quick_start": "Brzi početak",
            "parameters": "Parametri",
            "network": "Mreža i pripravnost",
            "automations": "Automatizacije",
            "troubleshooting": "Rešavanje problema",
            "sidebar_getting_started": "Početak",
            "sidebar_overview": "Pregled i portal",
            "sidebar_quick_start": "Brzi početak",
            "sidebar_config": "Konfiguracija",
            "sidebar_parameters": "Parametri i opcije",
            "sidebar_network": "Mreža i pripravnost",
            "sidebar_automations_group": "Automatizacije i kartice",
            "sidebar_services_cards": "Servisi i Lovelace kartice",
            "sidebar_help": "Pomoć i dijagnostika",
            "sidebar_troubleshooting": "Dijagnostika i CLI",
            "sidebar_external": "Spoljni linkovi",
            "sidebar_github": "GitHub repozitorijum ↗",
            "sidebar_releases": "Lista izmena ↗",
            "breadcrumb_home": "Početna",
            "breadcrumb_guides": "Vodiči",
            "toc_title": "Na ovoj stranici",
            "pagination_prev": "Prethodna",
            "pagination_next": "Sledeća",
            "footer_maintained_by": "VIDAA Smart TV integraciju održava",
            "footer_license_prefix": "Objavljeno pod licencom",
            "footer_support": "Podržite na Ko-fi ☕",
        },
        "pages": {
            "quick-start": {
                "title": "Brzi početak za početnike",
                "subtitle": "Povežite VIDAA Smart TV ili projektor sa Home Assistant-om za 2 minuta otpremanjem sertifikata u pregledaču.",
                "desc": "Vodič za podešavanje VIDAA Smart TV integracije u Home Assistant-u: HACS, otpremanje u pregledaču i PIN.",
                "breadcrumb": "Brzi početak",
                "toc": [
                    ("overview", "Pregled"),
                    ("prerequisites", "Šta vam je potrebno"),
                    ("step-1", "Korak 1: HACS"),
                    ("step-2", "Korak 2: Preuzmite aplikaciju"),
                    ("step-3", "Korak 3: Otpremite u HA"),
                    ("step-4", "Korak 4: IP i PIN"),
                    ("next-steps", "Sledeći koraci"),
                ],
            },
            "parameters": {
                "title": "Konfiguracija i parametri",
                "subtitle": "Detaljan pregled podržanih entiteta, kartica opcija i ograničenja.",
                "desc": "Referenca parametara za VIDAA Smart TV integraciju u Home Assistant-u.",
                "breadcrumb": "Parametri",
                "toc": [
                    ("architecture", "Lokalni Push"),
                    ("entities-matrix", "Podržani entiteti"),
                    ("limitations", "Ograničenja"),
                    ("initial-setup", "Početno podešavanje"),
                    ("options-flow", "Kartice opcija"),
                    ("diagnostics", "Dijagnostika i popravka"),
                ],
            },
            "network": {
                "title": "Mreža i režim pripravnosti",
                "subtitle": "Izolacija IoT VLAN-a, portovi, dvostepena pripravnost i Wake-on-LAN.",
                "desc": "Mrežni i Wake-on-LAN vodič za VIDAA OS u Home Assistant-u.",
                "breadcrumb": "Mreža i pripravnost",
                "toc": [
                    ("offline-lan", "100% lokalno"),
                    ("port-matrix", "Portovi i protokoli"),
                    ("vlan-firewall", "IoT VLAN pravila"),
                    ("power-standby", "Napajanje i pripravnost"),
                    ("standby-tokens", "Tokeni u pripravnosti"),
                ],
            },
            "automations": {
                "title": "Servisi i Lovelace kartice",
                "subtitle": "Referenca servisa, YAML automatizacije i šabloni kartica daljinskog.",
                "desc": "YAML automatizacije i Lovelace kartice za VIDAA Smart TV.",
                "breadcrumb": "Automatizacije",
                "toc": [
                    ("services", "Servisi akcija"),
                    ("automations", "YAML primeri"),
                    ("lovelace", "Lovelace kartice"),
                ],
            },
            "troubleshooting": {
                "title": "Rešavanje problema i CLI",
                "subtitle": "Dijagnostika grešaka, izostanak PIN-a, nedostupnost i CLI alati.",
                "desc": "Vodič za rešavanje problema VIDAA Smart TV integracije.",
                "breadcrumb": "Rešavanje problema",
                "toc": [
                    ("diagnostic-flow", "Brza dijagnostika"),
                    ("error-table", "Tabela grešaka"),
                    ("pin-terms", "Nema PIN-a na ekranu"),
                    ("standby-sleep", "Status nedostupan"),
                    ("reauth-repairs", "Gubitak tokena i popravka"),
                    ("picture-sound-limits", "Ograničenja slike/zvuka"),
                    ("cli-tools", "CLI alati"),
                ],
            },
        },
    },
    "uk": {
        "ui": {
            "overview": "Огляд",
            "quick_start": "Швидкий старт",
            "parameters": "Параметри",
            "network": "Мережа та очікування",
            "automations": "Автоматизації",
            "troubleshooting": "Діагностика",
            "sidebar_getting_started": "Початок роботи",
            "sidebar_overview": "Огляд і портал",
            "sidebar_quick_start": "Швидкий старт",
            "sidebar_config": "Конфігурація",
            "sidebar_parameters": "Параметри та опції",
            "sidebar_network": "Мережа та режим очікування",
            "sidebar_automations_group": "Автоматизації та картки",
            "sidebar_services_cards": "Сервіси та картки Lovelace",
            "sidebar_help": "Допомога та діагностика",
            "sidebar_troubleshooting": "Діагностика та CLI",
            "sidebar_external": "Зовнішні посилання",
            "sidebar_github": "Репозиторій GitHub ↗",
            "sidebar_releases": "Список змін ↗",
            "breadcrumb_home": "Головна",
            "breadcrumb_guides": "Посібники",
            "toc_title": "На цій сторінці",
            "pagination_prev": "Назад",
            "pagination_next": "Далі",
            "footer_maintained_by": "Інтеграція VIDAA Smart TV підтримується",
            "footer_license_prefix": "Поширюється за ліцензією",
            "footer_support": "Підтримати на Ko-fi ☕",
        },
        "pages": {
            "quick-start": {
                "title": "Швидкий старт для початківців",
                "subtitle": "Підключіть телевізор або проєктор VIDAA до Home Assistant за 2 хвилини із завантаженням сертифіката у браузері.",
                "desc": "Покрокове налаштування VIDAA Smart TV у Home Assistant: HACS, завантаження .apk/.p12 та введення PIN.",
                "breadcrumb": "Швидкий старт",
                "toc": [
                    ("overview", "Огляд"),
                    ("prerequisites", "Що знадобиться"),
                    ("step-1", "Крок 1: HACS"),
                    ("step-2", "Крок 2: Завантажити файл"),
                    ("step-3", "Крок 3: Завантажити в HA"),
                    ("step-4", "Крок 4: IP та PIN"),
                    ("next-steps", "Наступні кроки"),
                ],
            },
            "parameters": {
                "title": "Конфігурація та параметри",
                "subtitle": "Повний довідник підтримуваних сутностей, вкладок налаштувань і обмежень.",
                "desc": "Довідник параметрів інтеграції VIDAA Smart TV у Home Assistant.",
                "breadcrumb": "Параметри",
                "toc": [
                    ("architecture", "Локальний Push"),
                    ("entities-matrix", "Підтримувані сутності"),
                    ("limitations", "Обмеження"),
                    ("initial-setup", "Початкове налаштування"),
                    ("options-flow", "Вкладки опцій"),
                    ("diagnostics", "Діагностика та ремонт"),
                ],
            },
            "network": {
                "title": "Мережа та режим очікування",
                "subtitle": "Ізоляція IoT VLAN, порти, дворівневий режим очікування та Wake-on-LAN.",
                "desc": "Налаштування мережі, фаєрвола та Wake-on-LAN для ТВ VIDAA OS у Home Assistant.",
                "breadcrumb": "Мережа та очікування",
                "toc": [
                    ("offline-lan", "100% локально"),
                    ("port-matrix", "Порти та протоколи"),
                    ("vlan-firewall", "Правила IoT VLAN"),
                    ("power-standby", "Живлення та standby"),
                    ("standby-tokens", "Токени в standby"),
                ],
            },
            "automations": {
                "title": "Сервіси та картки Lovelace",
                "subtitle": "Довідник сервісів, готові YAML-автоматизації та шаблони карток пульта.",
                "desc": "Приклади YAML-автоматизацій та карток Lovelace для VIDAA Smart TV.",
                "breadcrumb": "Автоматизації",
                "toc": [
                    ("services", "Сервіси дій"),
                    ("automations", "Приклади YAML"),
                    ("lovelace", "Картки Lovelace"),
                ],
            },
            "troubleshooting": {
                "title": "Діагностика та CLI",
                "subtitle": "Вирішення проблем, відсутність PIN, статус «недоступний» та CLI-інструменти.",
                "desc": "Посібник із вирішення проблем інтеграції VIDAA Smart TV у Home Assistant.",
                "breadcrumb": "Діагностика",
                "toc": [
                    ("diagnostic-flow", "Швидка перевірка"),
                    ("error-table", "Таблиця помилок"),
                    ("pin-terms", "Немає PIN на екрані"),
                    ("standby-sleep", "Статус недоступний"),
                    ("reauth-repairs", "Втрата токена та ремонт"),
                    ("picture-sound-limits", "Обмеження ТВ"),
                    ("cli-tools", "CLI-утиліти"),
                ],
            },
        },
    },
    "zh-hans": {
        "ui": {
            "overview": "概览",
            "quick_start": "快速入门",
            "parameters": "参数配置",
            "network": "网络与待机",
            "automations": "自动化",
            "troubleshooting": "故障排查",
            "sidebar_getting_started": "开始使用",
            "sidebar_overview": "概览与门户",
            "sidebar_quick_start": "新手快速入门",
            "sidebar_config": "配置与核心",
            "sidebar_parameters": "参数与选项流",
            "sidebar_network": "网络与待机设置",
            "sidebar_automations_group": "自动化与卡片",
            "sidebar_services_cards": "服务与 Lovelace 卡片",
            "sidebar_help": "帮助与诊断",
            "sidebar_troubleshooting": "故障排查与 CLI",
            "sidebar_external": "外部链接",
            "sidebar_github": "GitHub 仓库 ↗",
            "sidebar_releases": "发布日志 ↗",
            "breadcrumb_home": "首页",
            "breadcrumb_guides": "指南",
            "toc_title": "本页目录",
            "pagination_prev": "上一页",
            "pagination_next": "下一页",
            "footer_maintained_by": "VIDAA Smart TV 集成维护者：",
            "footer_license_prefix": "基于以下许可发布：",
            "footer_support": "在 Ko-fi 上支持 ☕",
        },
        "pages": {
            "quick-start": {
                "title": "新手快速入门指南",
                "subtitle": "通过浏览器上传证书，2 分钟内将您的 VIDAA 智能电视或投影仪接入 Home Assistant。",
                "desc": "Home Assistant VIDAA Smart TV 集成 2 分钟配置指南：HACS 安装、浏览器上传证书与 PIN 配对。",
                "breadcrumb": "快速入门",
                "toc": [
                    ("overview", "概览"),
                    ("prerequisites", "准备工作"),
                    ("step-1", "第 1 步：HACS 安装"),
                    ("step-2", "第 2 步：下载应用"),
                    ("step-3", "第 3 步：浏览器上传"),
                    ("step-4", "第 4 步：IP 与 PIN"),
                    ("next-steps", "后续步骤"),
                ],
            },
            "parameters": {
                "title": "配置与参数参考",
                "subtitle": "支持实体、分标签选项流及已知固件限制的完整说明。",
                "desc": "Home Assistant VIDAA Smart TV 集成完整参数参考文档。",
                "breadcrumb": "参数配置",
                "toc": [
                    ("architecture", "本地推送架构"),
                    ("entities-matrix", "支持实体与平台"),
                    ("limitations", "已知硬件限制"),
                    ("initial-setup", "初始配置参数"),
                    ("options-flow", "分标签选项流"),
                    ("diagnostics", "诊断与修复按钮"),
                ],
            },
            "network": {
                "title": "网络与待机设置",
                "subtitle": "IoT VLAN 隔离规则、端口矩阵、双层待机架构与 Wake-on-LAN。",
                "desc": "VIDAA OS 智能电视在 Home Assistant 中的网络与 Wake-on-LAN 指南。",
                "breadcrumb": "网络与待机",
                "toc": [
                    ("offline-lan", "100% 本地控制"),
                    ("port-matrix", "端口与协议矩阵"),
                    ("vlan-firewall", "IoT VLAN 防火墙"),
                    ("power-standby", "电源与待机架构"),
                    ("standby-tokens", "待机令牌续期"),
                ],
            },
            "automations": {
                "title": "服务与 Lovelace 卡片",
                "subtitle": "动作服务参考、YAML 自动化示例与遥控器卡片模板。",
                "desc": "VIDAA Smart TV 集成的 YAML 自动化示例与 Lovelace 遥控器卡片。",
                "breadcrumb": "自动化",
                "toc": [
                    ("services", "动作服务参考"),
                    ("automations", "YAML 自动化示例"),
                    ("lovelace", "Lovelace 遥控卡片"),
                ],
            },
            "troubleshooting": {
                "title": "故障排查与 CLI 工具",
                "subtitle": "错误代码对照、PIN 弹窗修复、离线排查与独立 CLI 诊断工具。",
                "desc": "Home Assistant VIDAA Smart TV 集成故障排查指南。",
                "breadcrumb": "故障排查",
                "toc": [
                    ("diagnostic-flow", "快速排查流程"),
                    ("error-table", "服务错误参考"),
                    ("pin-terms", "未弹出 4 位 PIN"),
                    ("standby-sleep", "关机显示不可用"),
                    ("reauth-repairs", "令牌失效与修复"),
                    ("picture-sound-limits", "画质/音效限制"),
                    ("cli-tools", "CLI 诊断工具"),
                ],
            },
        },
    },
}

DOC_ICONS = {
    "zap": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polygon points="13 2 3 14 12 14 11 22 21 10 12 10 13 2"/></svg>',
    "sliders": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><line x1="4" y1="21" x2="4" y2="14"/><line x1="4" y1="10" x2="4" y2="3"/><line x1="12" y1="21" x2="12" y2="12"/><line x1="12" y1="8" x2="12" y2="3"/><line x1="20" y1="21" x2="20" y2="16"/><line x1="20" y1="12" x2="20" y2="3"/><line x1="1" y1="14" x2="7" y2="14"/><line x1="9" y1="8" x2="15" y2="8"/><line x1="17" y1="16" x2="23" y2="16"/></svg>',
    "power": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M18.36 6.64a9 9 0 1 1-12.73 0"/><line x1="12" y1="2" x2="12" y2="12"/></svg>',
    "layout": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="3" width="18" height="18" rx="2" ry="2"/><line x1="3" y1="9" x2="21" y2="9"/><line x1="9" y1="21" x2="9" y2="9"/></svg>',
    "code": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>',
    "lock": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="3" y="11" width="18" height="11" rx="2" ry="2"/><path d="M7 11V7a5 5 0 0 1 10 0v4"/></svg>',
    "shield": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="2" width="20" height="8" rx="2" ry="2"/><rect x="2" y="14" width="20" height="8" rx="2" ry="2"/><line x1="6" y1="6" x2="6.01" y2="6"/><line x1="6" y1="18" x2="6.01" y2="18"/></svg>',
    "terminal": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>',
    "cpu": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></svg>',
    "box": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z"/><polyline points="3.27 6.96 12 12.01 20.73 6.96"/><line x1="12" y1="22.08" x2="12" y2="12"/></svg>',
    "activity": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M22 12h-4l-3 9L9 3l-3 9H2"/></svg>',
    "github": '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 19c-5 1.5-5-2.5-7-3m14 6v-3.87a3.37 3.37 0 0 0-.94-2.61c3.14-.35 6.44-1.54 6.44-7A5.44 5.44 0 0 0 20 4.77 5.07 5.07 0 0 0 19.91 1S18.73.65 16 2.48a13.38 13.38 0 0 0-7 0C6.27.65 5.09 1 5.09 1A5.07 5.07 0 0 0 5 4.77a5.44 5.44 0 0 0-1.5 3.78c0 5.42 3.3 6.61 6.44 7A3.37 3.37 0 0 0 9 18.13V22"/></svg>'
}

def generate_hreflang_tags() -> str:
    lines = []
    for cfg in LOCALES_CONFIG:
        url = f"{BASE_URL}{cfg['subpath']}"
        lines.append(f'  <link rel="alternate" hreflang="{cfg["hreflang"]}" href="{url}" />')
    lines.append(f'  <link rel="alternate" hreflang="x-default" href="{BASE_URL}" />')
    return "\n".join(lines)

def generate_lang_options(current_code: str) -> str:
    lines = []
    for cfg in LOCALES_CONFIG:
        url = f"/{cfg['subpath']}"
        is_active = (cfg["code"] == current_code)
        active_cls = ' class="active"' if is_active else ''
        check_mark = " ✓" if is_active else ""
        lines.append(f'            <a href="{url}"{active_cls} role="menuitem"><span>{cfg["name"]}</span><span>{check_mark}</span></a>')
    return "\n".join(lines)

def generate_doc_hreflang_tags(slug: str) -> str:
    lines = []
    for cfg in LOCALES_CONFIG:
        url = f"{BASE_URL}{cfg['subpath']}{slug}/"
        lines.append(f'  <link rel="alternate" hreflang="{cfg["hreflang"]}" href="{url}" />')
    lines.append(f'  <link rel="alternate" hreflang="x-default" href="{BASE_URL}{slug}/" />')
    return "\n".join(lines)

def generate_doc_lang_options(current_code: str, slug: str) -> str:
    lines = []
    for cfg in LOCALES_CONFIG:
        url = f"/{cfg['subpath']}{slug}/"
        is_active = (cfg["code"] == current_code)
        active_cls = ' class="active"' if is_active else ''
        check_mark = " ✓" if is_active else ""
        lines.append(f'        <a href="{url}"{active_cls} role="menuitem"><span>{cfg["name"]}</span><span>{check_mark}</span></a>')
    return "\n".join(lines)

def generate_schema_json(data: dict, canonical_url: str) -> str:
    faq_items = data.get("faq", {}).get("items", [])
    main_entities = []
    for item in faq_items:
        clean_ans = item["a"].replace("<code>", "").replace("</code>", "")
        main_entities.append({
            "@type": "Question",
            "name": item["q"],
            "acceptedAnswer": {
                "@type": "Answer",
                "text": clean_ans
            }
        })

    schema = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "SoftwareApplication",
                "name": data.get("meta", {}).get("title", "VIDAA Smart TV Integration"),
                "operatingSystem": "Home Assistant OS, Linux, Docker, Supervised, Core",
                "applicationCategory": "HomeAutomationApplication",
                "offers": {
                    "@type": "Offer",
                    "price": "0",
                    "priceCurrency": "USD"
                },
                "description": data.get("meta", {}).get("description", ""),
                "url": canonical_url,
                "downloadUrl": "https://github.com/stevene1919/vidaa",
                "license": "https://opensource.org/licenses/MIT"
            },
            {
                "@type": "FAQPage",
                "mainEntity": main_entities
            }
        ]
    }
    raw_json = json.dumps(schema, indent=2, ensure_ascii=False)
    indented = "\n".join(f"  {line}" for line in raw_json.splitlines())
    return f'  <script type="application/ld+json">\n{indented}\n  </script>'

def generate_landing_toc_items(code: str) -> str:
    toc_labels = {
        "en": [
            ("overview", "Overview"),
            ("device-preview", "Dashboard Preview"),
            ("quick-start", "Quick Start Guide"),
            ("features", "Key Features"),
            ("brands", "Supported Brands"),
            ("compatibility", "OS Generations"),
            ("faq", "FAQ"),
            ("support", "Support & Coffee"),
        ],
        "de": [
            ("overview", "Übersicht"),
            ("device-preview", "Dashboard-Vorschau"),
            ("quick-start", "Schnellstart"),
            ("features", "Hauptmerkmale"),
            ("brands", "Unterstützte Marken"),
            ("compatibility", "Betriebssystem-Generationen"),
            ("faq", "FAQ"),
            ("support", "Unterstützung"),
        ],
        "es": [
            ("overview", "Resumen"),
            ("device-preview", "Vista del Panel"),
            ("quick-start", "Inicio Rápido"),
            ("features", "Características"),
            ("brands", "Marcas Compatibles"),
            ("compatibility", "Generaciones del SO"),
            ("faq", "Preguntas Frecuentes"),
            ("support", "Soporte"),
        ],
        "fr": [
            ("overview", "Aperçu"),
            ("device-preview", "Aperçu du Tableau de Bord"),
            ("quick-start", "Démarrage Rapide"),
            ("features", "Fonctionnalités"),
            ("brands", "Marques Compatibles"),
            ("compatibility", "Générations d'OS"),
            ("faq", "FAQ"),
            ("support", "Soutien"),
        ],
        "it": [
            ("overview", "Panoramica"),
            ("device-preview", "Anteprima Dashboard"),
            ("quick-start", "Avvio Rapido"),
            ("features", "Caratteristiche"),
            ("brands", "Marchi Compatibili"),
            ("compatibility", "Generazioni SO"),
            ("faq", "FAQ"),
            ("support", "Supporto"),
        ],
        "pt": [
            ("overview", "Visão Geral"),
            ("device-preview", "Prévia do Painel"),
            ("quick-start", "Início Rápido"),
            ("features", "Recursos Principais"),
            ("brands", "Marcas Compatíveis"),
            ("compatibility", "Gerações do SO"),
            ("faq", "Perguntas Frequentes"),
            ("support", "Apoio"),
        ],
        "pt-br": [
            ("overview", "Visão Geral"),
            ("device-preview", "Prévia do Painel"),
            ("quick-start", "Início Rápido"),
            ("features", "Recursos Principais"),
            ("brands", "Marcas Compatíveis"),
            ("compatibility", "Gerações do SO"),
            ("faq", "Perguntas Frequentes"),
            ("support", "Apoio"),
        ],
        "pl": [
            ("overview", "Przegląd"),
            ("device-preview", "Podgląd panelu"),
            ("quick-start", "Szybki start"),
            ("features", "Funkcje"),
            ("brands", "Obsługiwane marki"),
            ("compatibility", "Generacje OS"),
            ("faq", "FAQ"),
            ("support", "Wsparcie"),
        ],
        "ru": [
            ("overview", "Обзор"),
            ("device-preview", "Панель HA"),
            ("quick-start", "Быстрый старт"),
            ("features", "Возможности"),
            ("brands", "Бренды"),
            ("compatibility", "Поколения ОС"),
            ("faq", "FAQ"),
            ("support", "Поддержка"),
        ],
        "sr": [
            ("overview", "Преглед"),
            ("device-preview", "Изглед панела"),
            ("quick-start", "Брзи почетак"),
            ("features", "Могућности"),
            ("brands", "Брендови"),
            ("compatibility", "Генерације ОС"),
            ("faq", "FAQ"),
            ("support", "Подршка"),
        ],
        "sr-latn": [
            ("overview", "Pregled"),
            ("device-preview", "Izgled panela"),
            ("quick-start", "Brzi početak"),
            ("features", "Mogućnosti"),
            ("brands", "Brendovi"),
            ("compatibility", "Generacije OS"),
            ("faq", "FAQ"),
            ("support", "Podrška"),
        ],
        "uk": [
            ("overview", "Огляд"),
            ("device-preview", "Панель HA"),
            ("quick-start", "Швидкий старт"),
            ("features", "Можливості"),
            ("brands", "Бренди"),
            ("compatibility", "Покоління ОС"),
            ("faq", "FAQ"),
            ("support", "Підтримка"),
        ],
        "zh-hans": [
            ("overview", "概览"),
            ("device-preview", "面板预览"),
            ("quick-start", "快速入门"),
            ("features", "核心功能"),
            ("brands", "支持品牌"),
            ("compatibility", "固件代数"),
            ("faq", "常见问题"),
            ("support", "支持项目"),
        ],
    }
    items = toc_labels.get(code, toc_labels["en"])
    return "\n".join(f'        <li><a href="#{tid}">{title}</a></li>' for tid, title in items)

def build_landing_pages():
    if not TEMPLATE_PATH.exists():
        print(f"Error: Template not found at {TEMPLATE_PATH}", file=sys.stderr)
        sys.exit(1)

    with open(TEMPLATE_PATH, "r", encoding="utf-8") as f:
        template = f.read()

    hreflang_tags = generate_hreflang_tags()

    for cfg in LOCALES_CONFIG:
        code = cfg["code"]
        locale_path = LOCALES_DIR / f"{code}.json"
        if not locale_path.exists():
            print(f"Warning: locale file missing: {locale_path}", file=sys.stderr)
            continue

        with open(locale_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        canonical_url = f"{BASE_URL}{cfg['subpath']}"
        lang_options_html = generate_lang_options(code)
        schema_json_ld = generate_schema_json(data, canonical_url)
        i18n = I18N_DOCS.get(code, I18N_DOCS["en"])
        ui = i18n.get("ui", I18N_DOCS["en"]["ui"])
        lang_root = f"/{cfg['subpath']}"
        toc_items_html = generate_landing_toc_items(code)

        # Build Feature Items HTML
        features_items = "\n".join(f"        <li>{item}</li>" for item in data.get("features", {}).get("items", []))

        # Build Brands Cards HTML
        brand_cards = []
        for card in data.get("brands", {}).get("cards", []):
            brand_cards.append(
                f'        <div class="brand-card">\n'
                f'          <div class="brand-card-header"><span>{card["title"]}</span></div>\n'
                f'          <div class="brand-card-desc">{card["desc"]}</div>\n'
                f'        </div>'
            )
        brands_cards_html = "\n".join(brand_cards)

        # Build Generations Table
        gen_headers = "".join(f"              <th>{h}</th>\n" for h in data.get("generations", {}).get("headers", []))
        gen_rows = []
        for row in data.get("generations", {}).get("rows", []):
            cells = "".join(f"              <td>{c}</td>\n" for c in row)
            gen_rows.append(f"            <tr>\n{cells}            </tr>")
        generations_rows_html = "\n".join(gen_rows)

        # Build Docs Cards HTML
        doc_cards = []
        for card in data.get("docs", {}).get("cards", []):
            icon_svg = DOC_ICONS.get(card.get("icon", "zap"), DOC_ICONS["zap"])
            target_attr = ' target="_blank" rel="noopener noreferrer"' if card["url"].startswith("http") else ''
            desc_html = f'<div style="font-size:0.84rem; color:var(--text-muted); margin-top:0.35rem;">{card["desc"]}</div>' if "desc" in card else ''
            doc_cards.append(
                f'        <a href="{card["url"]}" class="link-card"{target_attr}>\n'
                f'          {icon_svg}\n'
                f'          <div><strong>{card["title"]}</strong>{desc_html}</div>\n'
                f'        </a>'
            )
        docs_cards_html = "\n".join(doc_cards)

        # Build FAQ Items HTML
        faq_items = []
        for item in data.get("faq", {}).get("items", []):
            faq_items.append(
                f'        <div class="faq-item">\n'
                f'          <div class="faq-question">{item["q"]}</div>\n'
                f'          <div class="faq-answer">{item["a"]}</div>\n'
                f'        </div>'
            )
        faq_items_html = "\n".join(faq_items)

        # Replace placeholders
        replacements = {
            "{{ LANG_CODE }}": code,
            "{{ PAGE_SLUG }}": "landing",
            "{{ CANONICAL_URL }}": canonical_url,
            "{{ HREFLANG_TAGS }}": hreflang_tags,
            "{{ META_TITLE }}": data.get("meta", {}).get("title", ""),
            "{{ META_DESCRIPTION }}": data.get("meta", {}).get("description", ""),
            "{{ META_KEYWORDS }}": data.get("meta", {}).get("keywords", ""),
            "{{ SCHEMA_JSON_LD }}": schema_json_ld,
            "{{ CURRENT_LANG_NAME }}": cfg["name"],
            "{{ LANG_OPTIONS_HTML }}": lang_options_html,
            "{{ LANG_ROOT }}": lang_root,
            "{{ NAV_BRAND }}": data.get("nav", {}).get("brand", "VIDAA Smart TV"),
            "{{ NAV_KOFI }}": data.get("nav", {}).get("kofi", "Support on Ko-fi"),
            "{{ NAV_GITHUB }}": data.get("nav", {}).get("github", "GitHub"),
            "{{ HERO_TITLE }}": data.get("hero", {}).get("title", ""),
            "{{ HERO_SUBTITLE }}": data.get("hero", {}).get("subtitle", ""),
            "{{ HERO_INTRO }}": data.get("hero", {}).get("intro", ""),
            "{{ FEATURES_HEADING }}": data.get("features", {}).get("heading", ""),
            "{{ FEATURES_ITEMS_HTML }}": features_items,
            "{{ BRANDS_HEADING }}": data.get("brands", {}).get("heading", ""),
            "{{ BRANDS_INTRO }}": data.get("brands", {}).get("intro", ""),
            "{{ BRANDS_CARDS_HTML }}": brands_cards_html,
            "{{ BRANDS_CALLOUT }}": data.get("brands", {}).get("callout", ""),
            "{{ GENERATIONS_HEADING }}": data.get("generations", {}).get("heading", ""),
            "{{ GENERATIONS_HEADERS_HTML }}": gen_headers,
            "{{ GENERATIONS_ROWS_HTML }}": generations_rows_html,
            "{{ DOCS_HEADING }}": data.get("docs", {}).get("heading", ""),
            "{{ DOCS_CARDS_HTML }}": docs_cards_html,
            "{{ SUPPORT_TITLE }}": data.get("support", {}).get("title", ""),
            "{{ SUPPORT_DESC }}": data.get("support", {}).get("desc", ""),
            "{{ SUPPORT_CTA }}": data.get("support", {}).get("cta", "☕ Buy me a coffee on Ko-fi"),
            "{{ FAQ_HEADING }}": data.get("faq", {}).get("heading", ""),
            "{{ FAQ_ITEMS_HTML }}": faq_items_html,
            "{{ FOOTER_MAINTAINED_BY }}": data.get("footer", {}).get("maintained_by", ""),
            "{{ FOOTER_AUTHOR }}": data.get("footer", {}).get("author", "Steven (stevene1919)"),
            "{{ FOOTER_LICENSE_PREFIX }}": data.get("footer", {}).get("license_prefix", ""),
            "{{ FOOTER_LICENSE }}": data.get("footer", {}).get("license", "MIT License"),
            "{{ FOOTER_KOFI }}": data.get("footer", {}).get("kofi_support", "☕ Support on Ko-fi"),
            "{{ BANNER_TEXT }}": data.get("banner", {}).get("text", ""),
            "{{ BANNER_SWITCH }}": data.get("banner", {}).get("switch", "Switch"),
            "{{ BANNER_DISMISS }}": data.get("banner", {}).get("dismiss", "Dismiss"),

            "{{ TOC_ITEMS_HTML }}": toc_items_html,
            "{{ UI_TOC_TITLE }}": ui["toc_title"],
            "{{ UI_SIDEBAR_GETTING_STARTED }}": ui["sidebar_getting_started"],
            "{{ UI_SIDEBAR_OVERVIEW }}": ui["sidebar_overview"],
            "{{ UI_SIDEBAR_QUICK_START }}": ui["sidebar_quick_start"],
            "{{ UI_SIDEBAR_CONFIG }}": ui["sidebar_config"],
            "{{ UI_SIDEBAR_PARAMETERS }}": ui["sidebar_parameters"],
            "{{ UI_SIDEBAR_NETWORK }}": ui["sidebar_network"],
            "{{ UI_SIDEBAR_AUTOMATIONS_GROUP }}": ui["sidebar_automations_group"],
            "{{ UI_SIDEBAR_SERVICES_CARDS }}": ui["sidebar_services_cards"],
            "{{ UI_SIDEBAR_HELP }}": ui["sidebar_help"],
            "{{ UI_SIDEBAR_TROUBLESHOOTING }}": ui["sidebar_troubleshooting"],
            "{{ UI_SIDEBAR_EXTERNAL }}": ui["sidebar_external"],
            "{{ UI_SIDEBAR_GITHUB }}": ui["sidebar_github"],
            "{{ UI_SIDEBAR_RELEASES }}": ui["sidebar_releases"],

            "{{ SIDEBAR_OVERVIEW }}": 'class="active"',
            "{{ SIDEBAR_QUICK_START }}": "",
            "{{ SIDEBAR_PARAMETERS }}": "",
            "{{ SIDEBAR_NETWORK }}": "",
            "{{ SIDEBAR_AUTOMATIONS }}": "",
            "{{ SIDEBAR_TROUBLESHOOTING }}": "",
        }

        rendered = template
        for key, val in replacements.items():
            rendered = rendered.replace(key, val)

        out_dir = OUT_BASE / cfg["subpath"]
        out_dir.mkdir(parents=True, exist_ok=True)
        out_file = out_dir / "index.html"

        with open(out_file, "w", encoding="utf-8") as f:
            f.write(rendered)

        print(f"✓ Built [{code}] -> {out_file.relative_to(BASE_DIR)} ({len(rendered.encode('utf-8'))} bytes)")

def build_subpages():
    if not DOC_LAYOUT_PATH.exists():
        print(f"Error: Doc layout not found at {DOC_LAYOUT_PATH}", file=sys.stderr)
        sys.exit(1)

    with open(DOC_LAYOUT_PATH, "r", encoding="utf-8") as f:
        layout_html = f.read()

    # Iterate over all languages and build all 5 subpages
    for cfg in LOCALES_CONFIG:
        code = cfg["code"]
        subpath = cfg["subpath"]
        lang_name = cfg["name"]
        lang_root = f"/{subpath}"

        i18n = I18N_DOCS.get(code, I18N_DOCS["en"])
        ui = i18n.get("ui", I18N_DOCS["en"]["ui"])
        pages_dict = i18n.get("pages", I18N_DOCS["en"]["pages"])

        for slug in DOC_PAGES_ORDER:
            meta = DOC_PAGES_META[slug]
            page_info = pages_dict.get(slug, I18N_DOCS["en"]["pages"][slug])

            # Resolve localized page content file: src/vidaa/pages/{code}/{meta['file']}
            page_file = PAGES_DIR / code / meta["file"]
            if not page_file.exists():
                # Fallback to en
                page_file = PAGES_DIR / "en" / meta["file"]
            if not page_file.exists():
                print(f"Warning: page source file missing: {page_file}", file=sys.stderr)
                continue

            with open(page_file, "r", encoding="utf-8") as f:
                content_html = f.read()

            # URLs
            canonical_url = f"{BASE_URL}{subpath}{slug}/"
            hreflang_tags = generate_doc_hreflang_tags(slug)
            lang_options_html = generate_doc_lang_options(code, slug)

            # Output path
            if subpath:
                out_dir = OUT_BASE / subpath / slug
            else:
                out_dir = OUT_BASE / slug
            out_dir.mkdir(parents=True, exist_ok=True)
            out_file = out_dir / "index.html"

            # Build TOC HTML
            toc_items = []
            for toc_id, toc_title in page_info.get("toc", []):
                toc_items.append(f'        <li><a href="#{toc_id}">{toc_title}</a></li>')
            toc_html = "\n".join(toc_items)

            # Build Pagination HTML
            pagination_items = []
            prev_slug = meta["prev_slug"]
            next_slug = meta["next_slug"]

            if prev_slug:
                prev_info = pages_dict.get(prev_slug, I18N_DOCS["en"]["pages"][prev_slug])
                prev_url = f"{lang_root}{prev_slug}/"
                prev_title = prev_info.get("breadcrumb", prev_info["title"])
                pagination_items.append(
                    f'        <a href="{prev_url}" class="pagination-btn prev">\n'
                    f'          <span class="sub">&larr; {ui["pagination_prev"]}</span>\n'
                    f'          <span class="title">{prev_title}</span>\n'
                    f'        </a>'
                )

            if next_slug:
                next_info = pages_dict.get(next_slug, I18N_DOCS["en"]["pages"][next_slug])
                next_url = f"{lang_root}{next_slug}/"
                next_title = next_info.get("breadcrumb", next_info["title"])
                pagination_items.append(
                    f'        <a href="{next_url}" class="pagination-btn next">\n'
                    f'          <span class="sub">{ui["pagination_next"]} &rarr;</span>\n'
                    f'          <span class="title">{next_title}</span>\n'
                    f'        </a>'
                )
            elif slug == "troubleshooting":
                # Final page links back to Overview / Home
                pagination_items.append(
                    f'        <a href="{lang_root}" class="pagination-btn next">\n'
                    f'          <span class="sub">{ui["pagination_next"]} &rarr;</span>\n'
                    f'          <span class="title">{ui["overview"]} &amp; Portal</span>\n'
                    f'        </a>'
                )

            pagination_html = "\n".join(pagination_items)

            replacements = {
                "{{ LANG_CODE }}": code,
                "{{ PAGE_SLUG }}": slug,
                "{{ CANONICAL_URL }}": canonical_url,
                "{{ HREFLANG_TAGS }}": hreflang_tags,
                "{{ CURRENT_LANG_NAME }}": lang_name,
                "{{ LANG_OPTIONS_HTML }}": lang_options_html,
                "{{ LANG_ROOT }}": lang_root,

                "{{ PAGE_TITLE }}": page_info["title"],
                "{{ PAGE_SUBTITLE }}": page_info["subtitle"],
                "{{ PAGE_DESCRIPTION }}": page_info["desc"],
                "{{ BREADCRUMB_TITLE }}": page_info["breadcrumb"],
                "{{ CONTENT_HTML }}": content_html,
                "{{ TOC_ITEMS_HTML }}": toc_html,
                "{{ PAGINATION_HTML }}": pagination_html,

                "{{ UI_NAV_OVERVIEW }}": ui["overview"],
                "{{ UI_NAV_QUICK_START }}": ui["quick_start"],
                "{{ UI_NAV_PARAMETERS }}": ui["parameters"],
                "{{ UI_NAV_NETWORK }}": ui["network"],
                "{{ UI_NAV_AUTOMATIONS }}": ui["automations"],
                "{{ UI_NAV_TROUBLESHOOTING }}": ui["troubleshooting"],

                "{{ UI_SIDEBAR_GETTING_STARTED }}": ui["sidebar_getting_started"],
                "{{ UI_SIDEBAR_OVERVIEW }}": ui["sidebar_overview"],
                "{{ UI_SIDEBAR_QUICK_START }}": ui["sidebar_quick_start"],
                "{{ UI_SIDEBAR_CONFIG }}": ui["sidebar_config"],
                "{{ UI_SIDEBAR_PARAMETERS }}": ui["sidebar_parameters"],
                "{{ UI_SIDEBAR_NETWORK }}": ui["sidebar_network"],
                "{{ UI_SIDEBAR_AUTOMATIONS_GROUP }}": ui["sidebar_automations_group"],
                "{{ UI_SIDEBAR_SERVICES_CARDS }}": ui["sidebar_services_cards"],
                "{{ UI_SIDEBAR_HELP }}": ui["sidebar_help"],
                "{{ UI_SIDEBAR_TROUBLESHOOTING }}": ui["sidebar_troubleshooting"],
                "{{ UI_SIDEBAR_EXTERNAL }}": ui["sidebar_external"],
                "{{ UI_SIDEBAR_GITHUB }}": ui["sidebar_github"],
                "{{ UI_SIDEBAR_RELEASES }}": ui["sidebar_releases"],

                "{{ UI_BREADCRUMB_HOME }}": ui["breadcrumb_home"],
                "{{ UI_BREADCRUMB_GUIDES }}": ui["breadcrumb_guides"],
                "{{ UI_TOC_TITLE }}": ui["toc_title"],

                "{{ UI_FOOTER_MAINTAINED_BY }}": ui["footer_maintained_by"],
                "{{ UI_FOOTER_LICENSE_PREFIX }}": ui["footer_license_prefix"],
                "{{ UI_FOOTER_SUPPORT }}": ui["footer_support"],

                "{{ SIDEBAR_OVERVIEW }}": "",
                f"{{{{ {meta['nav_key']} }}}}": 'class="active"',
                f"{{{{ {meta['sidebar_key']} }}}}": 'class="active"',
            }

            # Clear unused nav/sidebar tokens
            for other_slug in DOC_PAGES_ORDER:
                other_meta = DOC_PAGES_META[other_slug]
                if other_meta["nav_key"] != meta["nav_key"]:
                    replacements[f"{{{{ {other_meta['nav_key']} }}}}"] = ""
                if other_meta["sidebar_key"] != meta["sidebar_key"]:
                    replacements[f"{{{{ {other_meta['sidebar_key']} }}}}"] = ""

            rendered = layout_html
            for key, val in replacements.items():
                rendered = rendered.replace(key, val)

            with open(out_file, "w", encoding="utf-8") as f:
                f.write(rendered)

            print(f"✓ Built [{code}:{slug}] -> {out_file.relative_to(BASE_DIR)} ({len(rendered.encode('utf-8'))} bytes)")

def build_all():
    print("--- 1. Building Localized Landing Pages ---")
    build_landing_pages()
    print("\n--- 2. Building Dedicated Multi-Language Documentation Sub-Pages ---")
    build_subpages()
    cname_src = BASE_DIR / "CNAME"
    if cname_src.exists():
        OUT_BASE.mkdir(parents=True, exist_ok=True)
        (OUT_BASE / "CNAME").write_text(cname_src.read_text(encoding="utf-8"), encoding="utf-8")
        print(f"✓ Copied CNAME -> {(OUT_BASE / 'CNAME').relative_to(BASE_DIR)}")
    print("\n🎉 Build Complete! All pages compiled into website/dist/")

if __name__ == "__main__":
    build_all()
