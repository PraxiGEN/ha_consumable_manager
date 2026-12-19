<div align="right">
  <strong>English</strong> | <a href="./README_CN.md">中文版</a>
</div>

# <img src="custom_components/consumable_manager/brand/icon.png" width="64"> Consumable Manager

[![Release](https://img.shields.io/github/v/release/PraxiGEN/ha_consumable_manager)](https://github.com/PraxiGEN/ha_consumable_manager/releases)
[![License](https://img.shields.io/badge/License-MIT-yellow.svg)](https://github.com/PraxiGEN/ha_consumable_manager/blob/main/LICENSE)
[![Marketplace](https://img.shields.io/badge/Marketplace-Available-blue.svg)](https://www.hacs.xyz/docs/marketplace/)
[![Home Assistant 2026.1.0 or newer](https://img.shields.io/badge/Home%20Assistant-2026.1.0%2B-41bdf5.svg)](https://www.home-assistant.io/)

**Consumable Manager** is more than an inventory counter — it combines device consumable status monitoring, stock management, replacement to-dos, due-date reminder notifications, and automation services into one complete household consumable lifecycle management system. All data is processed locally and offline, with no dependency on any cloud service.

## ✨ Core Features

- 🗂️ **Consumable Type Monitoring**: six built-in types — batteries, purifier filters, humidifier consumables, printer consumables, robot vacuum consumables, and water purifier consumables; plus a custom type wizard (key, icon, and default threshold in one go). Four threshold types — remaining life (%), remaining time, elapsed usage time, and numeric — with three trigger modes (greater than / less than / equal); time units support minutes / hours / days.
- 🔭 **Batch Binding & Groups**: match entities with a regular expression or pick them manually (union of both); **group entities (`group.xxx`) are supported — members are automatically expanded for monitoring and dynamically followed as they change**.
- 🧮 **Group Monitoring**: create multiple groups within one entry — binding-entity groups (with optional per-group threshold override) and custom consumable entities (self-built countdown, evaluated by elapsed usage). Each group gets its own diagnostic and data sensors.
- 📦 **Stock Management**: one stock item per consumable — name, linked type, model, unit, quantity, and stock threshold. Common consumables can be filled from the built-in library dropdown; checking a "Replace" to-do records the replacement time and automatically deducts stock; quantity may go negative (backorder) and switches to a warning icon.
- ✅ **To-do Integration**: crossing a threshold automatically creates a "Replace XX" to-do (checking it off means replaced); stock below threshold creates a "Purchase" to-do; built on the HA native to-do platform with home-screen widgets, due dates, and manual add/remove.
- 🔔 **Notifications**: real-time push / daily scheduled digest; human-friendly text or state values; multiple channels — HA system notification and notify entities; per-entry overrides of channel, style, mode, and independent schedule; edge-triggered to avoid repeated alerts.
- 📚 **Dual-Library Architecture**: the built-in library ships with the integration (Chinese & English); the user library is a local `config/.consumable_manager/user_library.json`, writable from the config UI and services and editable by hand. The user library doubles as a contribution draft — PR it to `contributions/<your-github-username>/` and GitHub Actions validates and assembles it into the built-in library automatically.
- 🔌 **Automation Services**: 7 native services — bind entity, unbind entity, query binding, add consumable, add type, query data, and adjust stock — accessible from both the config UI and automations/scripts.
- 🌍 **Multi-language**: built-in library type / consumable / device names switch automatically with the HA interface language; Chinese and English included.

## 📦 Installation

Requires **Home Assistant 2026.1.0** or newer (**HA 2026.3+** recommended for correct brand icon display).

### Via Marketplace (Recommended)

> Since Home Assistant **2026.11**, HACS has been built into Home Assistant as the native **Marketplace**, found under **Settings > Marketplace**; earlier versions require installing [HACS](https://www.hacs.xyz/) separately first.

[![Open Consumable Manager in the Home Assistant Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=PraxiGEN&repository=ha_consumable_manager&category=integration)

**Or manually:**

1. Open Home Assistant and go to **Settings > Marketplace**.
2. Search for **"Consumable Manager"** (or 耗材管理器).
3. Open the details page and click **Install**.
4. After installation you'll go straight to the setup wizard — just follow the prompts.

> Restart after installation or update only when Home Assistant prompts you to.

## 🔗 More

- **Documentation:** [Configuration & Usage Guide](md/DOCS.md) | [Changelog](md/CHANGELOG.md) | [Library Structure & Contribution Guide](custom_components/consumable_manager/library/README.md)
- **Contributing:** Issues and Pull Requests are welcome; please read [CONTRIBUTING.md](https://github.com/PraxiGEN/.github/blob/main/CONTRIBUTING.md) before participating. For consumable data contributions, see the [library contribution guide](custom_components/consumable_manager/library/README.md).
- **AI Assistance:** Developed with the help of AI coding assistants.
- **License:** [MIT](LICENSE).

## ⭐ Support

If this project helps you, please give it a Star — and feel free to share it with anyone who might need it.
