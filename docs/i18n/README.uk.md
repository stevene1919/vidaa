# Інтеграція VIDAA Smart TV для Home Assistant

<p align="center">
  <a href="../../README.md"><img src="https://img.shields.io/badge/🇬🇧_English-gray?style=flat-square" alt="English"></a>
  <a href="README.de.md"><img src="https://img.shields.io/badge/🇩🇪_Deutsch-gray?style=flat-square" alt="Deutsch"></a>
  <a href="README.it.md"><img src="https://img.shields.io/badge/🇮🇹_Italiano-gray?style=flat-square" alt="Italiano"></a>
  <a href="README.fr.md"><img src="https://img.shields.io/badge/🇫🇷_Français-gray?style=flat-square" alt="Français"></a>
  <a href="README.ru.md"><img src="https://img.shields.io/badge/🇷🇺_Русский-gray?style=flat-square" alt="Русский"></a>
  <a href="README.uk.md"><img src="https://img.shields.io/badge/🇺🇦_Українська-blue?style=flat-square" alt="Українська"></a>
  <a href="README.zh-CN.md"><img src="https://img.shields.io/badge/🇨🇳_简体中文-gray?style=flat-square" alt="简体中文"></a>
  <a href="README.es.md"><img src="https://img.shields.io/badge/🇪🇸_Español-gray?style=flat-square" alt="Español"></a>
  <a href="README.pl.md"><img src="https://img.shields.io/badge/🇵🇱_Polski-gray?style=flat-square" alt="Polski"></a>
</p>

[![HACS](https://img.shields.io/badge/HACS-Default-orange.svg)](https://github.com/hacs/default)
[![Documentation](https://img.shields.io/badge/docs-stevene.enuff.com-blue.svg)](https://stevene.enuff.com/vidaa)
[![GitHub Release](https://img.shields.io/github/v/release/stevene1919/vidaa)](https://github.com/stevene1919/vidaa/releases)
[![Support on Ko-fi](https://img.shields.io/badge/Support%20on-Ko--fi-FF5E5B?style=flat&logo=ko-fi&logoColor=white)](https://ko-fi.com/stevene_)

[![Відкрийте Home Assistant і перейдіть до репозиторію в HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

Офіційна інтеграція Home Assistant для смарт-телевізорів і проекторів на базі **VIDAA OS** (Hisense, Toshiba, Loewe, Philips, Sharp, JVC, TOPTRO та партнерських брендів).

Підключається **безпосередньо** до внутрішнього MQTT-брокера телевізора (порт TLS `36669`) за допомогою клієнтських сертифікатів. Забезпечує миттєві локальні push-оновлення, керування мультимедіа, запуск застосунків, Wake-on-LAN та віртуальний пульт керування без хмарних сервісів чи зовнішніх мостів.

---

## 🔰 Швидкий старт (Посібник для початківців)

Налаштування займає менше 3 хвилин у 3 простих кроки:

### 1️⃣ Встановлення через Marketplace (HACS)
Натисніть кнопку нижче (або знайдіть **VIDAA Smart TV** у Marketplace (HACS) → Інтеграції → Завантажити):

[![Відкрити Marketplace (HACS)](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=stevene1919&repository=vidaa&category=integration)

### 2️⃣ Клієнтські сертифікати (Завантаження в 1 клік через браузер або ручне розміщення)
Телевізорам VIDAA потрібне взаємне шифрування TLS на порту 36669.
- **✨ Завантаження в 1 клік через браузер (Рекомендовано):** Під час налаштування Home Assistant автоматично перевіряє наявність сертифікатів. Якщо вони відсутні, просто завантажте файл офіційного застосунку (`.apk` або `.xapk`), сховище PKCS#12 (`client_mobile_android.p12`, `El.p12`, `3R.p12`, `toshiba.p12`) або комбінований файл `.pem` прямо через браузер! Home Assistant автоматично видобуде, розшифрує та збереже сертифікати.
- **Ручне розміщення та власні шляхи:** Ви також можете скопіювати `client_mobile_android.p12`, `El.p12`, `3R.p12` або `hisense.crt` + `hisense.key` у `/config/ssl/` (автоматичне виявлення) або вказати шляхи вручну у діалозі налаштування.

> [!TIP]
> **Потрібна детальна покрокова інструкція?**  
> Див. **[Посібник для початківців](../quick_start_beginners.md)** зі скріншотами (для PEM-сертифікатів і команд OpenSSL див. [Сертифікати SSL](../certificates.md)).

### 3️⃣ З'єднання за допомогою PIN-коду на екрані
1. Перезапустіть Home Assistant (`Налаштування` → `Система` → `Перезапустити`).
2. Перейдіть до **Налаштування → Пристрої та служби → Додати інтеграцію** і знайдіть **VIDAA Smart TV**.
3. Введіть локальну IP-адресу телевізора та натисніть **Надіслати**.
4. Введіть **4-значний PIN-код**, показаний на екрані телевізора. Готово!

> [!IMPORTANT]
> **Вимога телевізора — Увімкніть розумні / підключені служби**:  
> На телевізорі мають бути увімкнені **Розумні / підключені служби** та прийняті умови використання (`Налаштування → Підтримка / Система → Умови та положення / Розумні служби`). Якщо вони вимкнені, VIDAA OS блокує появу вікна з 4-значним PIN-кодом на екрані.  
> *(Порада щодо конфіденційності: після з'єднання можна безпечно заблокувати телевізору доступ до інтернету/WAN на роутері; локальне керування через Home Assistant працює на 100% офлайн).*

> [!TIP]
> **Діагностичний тест — Перевірка через офіційний додаток**:  
> Якщо 4-значний PIN-код не з'являється або з'єднання не вдається, перевірте зв'язок через офіційний додаток **VIDAA** ([Apple App Store для iOS](https://apps.apple.com/us/app/vidaa/id1526408639) або [Google Play Store для Android](https://play.google.com/store/apps/details?id=com.universal.remote.multi)). Якщо офіційний додаток також не може підключитися, перевірте згоду з розумними службами на ТБ. *Обов'язково примусово закрийте мобільний додаток перед з'єднанням у Home Assistant для уникнення конфлікту сесій!*

---

## 📺 Підтримувані бренди та моделі телевізорів

Офіційна підтримка **всіх смарт-телевізорів на VIDAA OS** (з'єднання через **4-значний PIN-код на екрані**):

- 📺 **Hisense** (Серії U6, U7, U8, UX, A6, A7 — U4 - U8, модельні роки з 2018 по 2026+)
- 📺 **Loewe** (Серії We. SEE, stellar на базі VIDAA OS)
- 📺 **Toshiba** (Моделі C350, M550, Z670 на VIDAA)
- 📺 **Philips / TPV** (Серії OLED, The One, PUS на базі VIDAA OS)
- 📺 **Metz, Schneider, Telefunken, Beko, Sharp, JVC** та інші партнери за ліцензією
- 📽️ **TOPTRO** (Портативні смарт-проектори на базі VIDAA OS)

---

## ✨ Основні можливості

- **100% локальне керування по LAN (`iot_class: local_push`)**: Повна автономність без хмари, підтримка ізольованих IoT VLAN.
- **Зручне завантаження сертифікатів через вебінтерфейс**: Завантажуйте файли застосунків (`.apk`/`.xapk`), ключі PKCS#12 (`.p12`/`.pfx`) або зв'язки `.pem` безпосередньо в Home Assistant з автоматичним видобуванням в оперативній пам'яті, дешифруванням пароля та визначенням бренду без потреби у терміналі чи Samba.
- **Медіаплеєр (`media_player`)**: Увімкнення/вимкнення, гучність, джерела входу, перемикання каналів, запуск застосунків, контекстні кнопки, **Медіабраузер** із попередньо налаштованими телеканалами, **Пошук медіа** (`media_player.search_media`) і **трансляція UPnP `AVTransport`** (`play_media` для HTTP-URL та `media-source://`).
- **Налаштування зображення та звуку (`select` і `number`)**: Режими зображення (`Стандартний`, `Кіно`, `Динамічний`, `Спорт`, `Filmmaker`), яскравість, контраст, підсвічування та динамічні повзунки **Насиченість кольору**, **Різкість**, **Низькі частоти** й **Високі частоти**; звукові режими та аудіовихід.
- **Віртуальний пульт (`remote`)**: Стрілки навігації, цифрові кнопки, меню, кольорові клавіші та налаштовуваний повтор натискань.
- **Тригери пристрою (`device_trigger`)**: Вбудована підтримка `vidaa.turn_on` (розумні розетки / Wake-on-LAN), а також тригери зміни активного додатка, зміни джерела входу, втрати й відновлення з'єднання MQTT.
- **Додатковий двосторонній MQTT-міст**: Публікує нормалізований стан і дані ТБ, підтримує опціональне **автовиявлення MQTT Home Assistant** (`mqtt_discovery`) та приймає команди керування через вбудовану інтеграцію MQTT Home Assistant ([Посібник з MQTT-моста](../mqtt_bridge.md)).

---

## 📚 Бібліотека документації

| Посібник | Опис |
| :--- | :--- |
| 🔰 **[Швидкий старт для початківців](../quick_start_beginners.md)** | Посібник із налаштування за 2 хвилини через перетягування файлу в браузері. |
| ⚙️ **[Конфігурація та параметри](../parameters.md)** | Повний довідник з усіх параметрів та меню налаштувань. |
| ⚡ **[Параметри живлення та режиму очікування](../power_and_standby_settings.md)** | Режим очікування, швидкий старт і захист від втрати токенів. |
| 📱 **[Панелі Lovelace та картки](../lovelace_cards.md)** | Картки пультів, кнопкові картки та шаблони інтерфейсу. |
| 🛠️ **[Служби та автоматизації](../services_and_automations.md)** | Приклади YAML для режиму кіно, вибору входів і послідовностей команд. |
| 🔒 **[Сертифікати SSL](../certificates.md)** | Шляхи до файлів, власні PEM-сертифікати та команди OpenSSL. |
| 🧪 **[CLI-утиліти тестування та діагностики](../cli_tools.md)** | Автономні інструменти (`scripts/test_client.py`, `scripts/diag.sh`). |
| 🩺 **[Виправлення неполадок](../troubleshooting.md)** | Діагностика та вирішення помилок підключення і з'єднання. |
| 📡 **[MQTT-міст Home Assistant](../mqtt_bridge.md)** | Додаткова двостороння публікація стану через MQTT та віддалене керування для Node-RED і скриптів. |
