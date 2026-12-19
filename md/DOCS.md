# Documentation

Applies to **Consumable Manager 0.1.25** and later; minimum Home Assistant version **2026.1.0** (brand icon recommended on **2026.3+**).

## 📑 Table of Contents

- [Configuration](#configuration)
- [Entities](#entities)
- [Automation Rules](#automation-rules)
- [Services](#services)
- [Library & Data Contributions](#library--data-contributions)
- [Data Storage](#data-storage)
- [FAQ](#faq)

## ⚙️ Configuration

### 1. Add the integration

1. Go to **Settings → Devices & Services → Add Integration**.
2. Search for and select **Consumable Manager**.
3. Choose the entry type on the "Choose type" screen:

| Entry type | Description |
| :--- | :--- |
| ⏰ **Notification settings** | Global notification config (channels / style / mode / scheduled time); generates no entities. |
| 📦 **Stock management** | Stock ledger: add, edit, and remove stock items with quantities and thresholds; generates stock entities and purchase to-dos. |
| **Built-in consumable types** (battery / purifier filter / humidifier consumable / printer consumable / robot vacuum consumable / water purifier consumable) | Bind device entities, monitor consumable status, and generate replacement to-dos. |
| 🧩 **Custom type** | Type wizard: enter type key, name, icon, default threshold type / value / unit; written to the user library before creating the entry. |

> Only one entry per type is allowed (adding a duplicate shows "This type is already added").
> It is recommended to add "Notification settings" before business entries; entry names carry ⏰ / 📦 prefixes for easy distinction on the integration page.

### 2. Configure a consumable type entry

Click a consumable type entry to open its configuration screen. The menu contains: **Create group**, **Edit group**, **Remove group**, **Set threshold**, **Notification settings** (Edit / Remove group only appear when groups exist).

#### Create group (two kinds)

**① Binding-entity group** (linked sensors / groups, evaluated by entity values):

- **Entity multi-select**: directly tick the sensor entities to monitor (e.g. `sensor.air_purifier_filter_life`).
- **Regex batch matching**: enter a regular expression; at runtime it dynamically matches `sensor.*` entity IDs from the entity registry (disabled entities are excluded automatically), e.g. `sensor\..*filter.*`. Newly matching entities join the group automatically without reconfiguration.
- **Group binding**: pick a **group** helper (`group.xxx`); on every refresh its members are recursively expanded into actual entities and evaluated one by one; membership changes are followed automatically.
- Manual multi-select and regex matches are combined as a **union**.
- Tick **override entry-level threshold** to set a separate threshold type / value / unit / operator for this group.

**② Custom consumable entity** (self-built countdown data, no entity binding required):

- Enter a name, an optional bound consumable (only consumables of this entry's linked type are listed), the **added time**, and the **expected lifespan** (positive; days / hours / minutes).
- Threshold override is enabled by default: "remaining time < 0 (in lifespan unit)" triggers an alert on expiry; you can switch to another threshold type or operator.
- Generates a countdown data entity that evaluates "needs replacement" from elapsed usage time; checking off the replacement to-do resets the countdown start to the current time.

#### Threshold settings (entry level)

| Threshold type | Meaning | Default operator |
| :--- | :--- | :--- |
| Remaining life (%) | Entity value is remaining-life percentage | less than |
| Numeric | Raw entity value, no unit conversion | less than |
| Remaining time | Entity value is remaining time | less than |
| Elapsed usage time | Entity value is elapsed usage time | greater than |

- **Operator**: greater than / less than / equal; crossing the condition marks "needs replacement".
- **Unit dropdown**: `%` / numeric / minutes / hours / days (time types are converted by unit; usually chosen to match the threshold type).
- **Three-level default fallback**: stored entry config → library type metadata (default threshold in the built-in library or custom type wizard) → generic fallback (remaining life 20%). When a group overrides the threshold, the group value wins.

### 3. Configure the stock entry

The "Stock management" entry menu: **Add stock**, **Edit stock**, **Remove stock**, **Notification settings** (Edit / Remove stock only appear when stock items exist).

#### Add a stock item (two ways)

- **Common consumable**: choose the linked consumable type → select a consumable from the merged library dropdown → enter quantity and stock threshold. Name, type, and unit are inherited from the consumable definition.
- **Custom**: manually enter name, linked consumable type (required), model, unit, quantity, and stock threshold; on submit the consumable is written to the local user library so it can be picked directly as a "Common consumable" next time.

| Field | Description |
| :--- | :--- |
| **Name** | Display name of the stock item (also the stock sensor name). |
| **Linked consumable type** | Required (built-in or custom type); determines the icon and the deduction link on replacement. |
| **Model** | Custom flow only; must be ASCII letters / digits; used for consumable ID generation and user-library deduplication. |
| **Unit** | Selected from a dropdown of standard units (piece / pellet / slice / bottle / tube / bag / box / pack / set / group / cell / block / item / roll / ml / l / g / kg), translated automatically in the UI. |
| **Quantity** | May be negative (backorder; the stock entity switches to a warning icon). |
| **Stock threshold** | Quantity below this value triggers "low stock" and creates a purchase to-do. |

#### Edit / remove stock items

- Editing only allows adjusting **quantity** and **stock threshold**; to change name / model / unit, remove the item and add it again.
- Removal supports multi-select batch operations.

### 4. Configure notifications

#### Global notifications (⏰ Notification settings entry)

Click the "Notification settings" entry to go directly to the form:

| Field | Description |
| :--- | :--- |
| **HA system notification** | Push via persistent notifications (HA notification center). |
| **Notify entities** | Select notify-domain entities (mobile app, SMS gateway, etc.), multi-select, sent via `notify.send_message`. |
| **Message style** | `Human-friendly text` (e.g. "Study temp-humidity sensor battery is low, please replace.") / `State value` (e.g. "Study temp-humidity sensor 18%"). |
| **Push mode** | `Real-time`: push immediately on trigger / `Scheduled`: merge all pending items into one digest at a fixed time each day. |
| **Scheduled time** | Only effective in scheduled mode; the global entry must set a push time (leave empty to skip registering the scheduled digest); when left empty per entry it follows the global time (falls back to 20:00 if the global time is also empty). |

> At least one notification channel must be selected, otherwise the form cannot be saved.

#### Per-entry overrides ("Notification settings" menu item on business entries)

- Enable "Customize notifications for this entry" to configure channel / style / mode per entry, overriding the global settings; disabling it removes the entry-level config and falls back to global.
- Entries can also choose **independent scheduling** (pick a time, or leave empty to follow global): pushed on its own schedule and excluded from the global digest.
- Notifications are **edge-triggered**: sent only when the current trigger set gains new members relative to the last baseline; sustained anomalies are not re-sent; no backfill when the baseline is first created or restored after a restart.

## 🛠 Entities

### Stock management entry

| Entity | Description |
| :--- | :--- |
| Stock item sensor (name = stock item name) | **State**: stock quantity. **Attributes**: `item_id`, `consumable_type`, `unit`, `stock_threshold`, `low_stock`. **Icon**: from the linked type's library metadata icon; switches to a warning icon when quantity is negative. |
| Stock status sensor | **State**: `ok` / `low stock` (enum, diagnostic). **Attributes**: `item_count` (number of stock items), `low_items` (names of low-stock items). |
| To-do list entity | One purchase to-do per low-stock item; automatically marked complete when quantity rises back to or above the threshold (record kept, not deleted); checking it off manually does not increase stock. |

> An entry without stock items generates no entities.

### Consumable type entry

Each **group** generates a pair of entities (replacement status + data); the data entity of a custom consumable entity group is a countdown entity:

| Entity | Description |
| :--- | :--- |
| Replacement status sensor (entity name = group name) | **State**: `ok` / `needs replacement` (enum, diagnostic). **Attributes**: `group`, `consumable_type`, `threshold_type`, `threshold`, `threshold_unit`, `threshold_operator`, `source_entities`, `manual_entities`, `regex_matched`, `unknown_entities`, `unavailable_entities`, `triggered_entities`, `last_replaced`, plus the latest 5 replacement records `replace_history`. Custom groups additionally expose `custom_consumable_entity`, `binding_consumable`, `added_at`, `lifespan`, `lifespan_unit`, `remaining`, `elapsed`. |
| Group data sensor (name = group name + data suffix) | Binding-entity groups only. **State**: minimum current reading within the group (plain number, no unit, easy to compare in automations). **Attributes**: `group`, `consumable_type`, `bound_entity_data` (list of member names and raw values). If any member is `unknown` / `unavailable` or missing, the state becomes unavailable (fail-closed). |
| Countdown data sensor (entity ID: `sensor.consumable_manager_<entry>_<group>_custom`) | Custom consumable entity groups only. **State**: remaining life, unit `d` / `h` / `min` (`device_class: duration`). **Attributes**: `group`, `consumable_type`, `kind`. |
| To-do list entity | Replacement to-do: created automatically when an entity or custom group crosses its threshold; **checking it off = replaced** (records last replacement time and history, deducts stock when conditions match). |

> Notification settings entries and consumable type entries without groups generate no entities; stock entries without stock items generate no entities either.

## 🔁 Automation Rules

### Replacement confirmation (auto check-off)

A reading must return into the full-scale band to count as replacement evidence:

- **Remaining life (%)**: reading ≥ 95%.
- **Elapsed usage time**: reading ≤ 5% of the threshold.
- Numeric, remaining time, and custom countdown have no full-scale reference and can only be confirmed manually.

Auto confirmation requires both: the full-scale band held for **≥ 5 minutes**, and no classification jump during that period (at least **30 minutes** since the last classification change). Once met, the matching replacement to-do is completed automatically, a replacement record is written, and stock is deducted according to bindings. A "weak recovery" that merely rises back above the threshold without entering the full-scale band does not auto check off; it waits for manual confirmation.

### Stock deduction after replacement

When a replacement to-do is checked off (or auto-confirmed):

1. `last_replaced` is recorded along with a replacement history entry (latest 20 kept in a ring buffer).
2. If the entity (or custom group) is linked to a consumable ID through the binding layer, stock items in the stock entry whose linked type AND consumable ID both match are each reduced by 1.
3. A custom consumable group's countdown start resets to the current time.

If no consumable is bound, or no stock item is linked to the same consumable ID, the replacement is recorded only and no stock is deducted.

### Notification triggering

Notifications fire based on the non-empty result of "current trigger set − last baseline set": sustained anomalies are not re-sent; new trigger members push again. In scheduled mode only a pending flag is set, and the scheduled task merges and sends at the scheduled time (entries with independent scheduling push on their own time).

## 🧰 Services

All services can be called in **Developer Tools → Actions** (forms are driven by `services.yaml`) and in automations / scripts. `query_data` is response-only; all other services support optional responses (pass `response_variable` to get the return value).

### consumable_manager.adjust_stock — Adjust stock

Increase or decrease a stock item's quantity (entry point for automated restocking / post-replacement deduction).

```yaml
service: consumable_manager.adjust_stock
data:
  action: consume   # add / consume
  item: sensor.study_filter   # stock item sensor entity
  quantity: 1
```

### consumable_manager.query_data — Query data

Returns structured data from the integration (**response-only service**, must be used with `response_variable`). `data_type` is required:

| data_type | Returns |
| :--- | :--- |
| `stock` | Stock entries: status of each entry and item details (item_id / name / type / consumable ID / unit / quantity / threshold / low-stock flag). |
| `type_entry` | Consumable type entries: threshold, triggered entities, last replaced, group list. |
| `group_data` | Binding-entity group member data: minimum value, threshold, normal / triggered member details (including bound consumable name). |
| `types` | Consumable type metadata from the merged library (including default thresholds). |
| `consumables` | All consumables in the merged library (filterable by `consumable_type`). |

`group_data` accepts filters: `consumable_type` (by consumable type), `entry_id` (by integration entry), `group_entity` (select a group's diagnostic / data entity), `triggered_only` (only return groups with triggered members). `consumables` only supports `consumable_type`.

```yaml
service: consumable_manager.query_data
data:
  data_type: group_data
  triggered_only: true
response_variable: result
```

### consumable_manager.bind_entity — Bind an entity to a consumable

Binds a device consumable entity to a consumable in the library, writing to the independent binding layer (`.storage/consumable_manager.bindings`). It is only used for to-do / notification spec display and stock deduction on replacement; it does not affect group monitoring config. Either specify `consumable_id` explicitly, or pass only the linked stock item `item` (inherits the consumable linked to that stock item and links that item to the resolved consumable).

```yaml
service: consumable_manager.bind_entity
data:
  entity_id: sensor.air_purifier_filter_life
  consumable_id: filter_hepa13   # consumable ID typed manually
  # item: sensor.study_filter    # or pass only a stock item sensor to inherit its consumable
```

### consumable_manager.unbind_entity — Unbind an entity

Removes the entity ↔ consumable binding mapping (removes from the independent binding layer only; does not affect group monitoring config).

```yaml
service: consumable_manager.unbind_entity
data:
  entity_id: sensor.air_purifier_filter_life
```

### consumable_manager.query_binding — Query bindings

Query entity ↔ consumable bindings, filterable by `entity_id` / `consumable_id` / `item`. Returns a `bindings` list; each item contains `entity_id`, `consumable_id`, `consumable_model`, `consumable_name`, and `triggered` (whether the entity currently crosses any type entry's threshold).

### consumable_manager.add_consumable — Add a consumable to the user library

Adds a consumable from template fields and writes it to the local user library `config/.consumable_manager/user_library.json`. The consumable ID is generated automatically (`<type>_<model slug>`); if the same type and model already exists in the built-in / user library, it is reused idempotently or overwritten. Model allows ASCII only, and `unit` must be one of the 18 standard unit keys.

```yaml
service: consumable_manager.add_consumable
data:
  cons_type: filter
  model: HEPA-13
  name: HEPA 13 Filter
  unit: piece
  meta:
    grade: H13
```

### consumable_manager.add_type — Add a custom type

Adds a custom consumable type to the local user library (create-only; existing type keys cannot be overwritten). `type_key` allows lowercase letters, digits, and underscores only; `default_threshold` must be non-negative.

```yaml
service: consumable_manager.add_type
data:
  type_key: air_conditioner
  name: Air Conditioner Filter
  icon: mdi:air-conditioner
  default_threshold_type: lifetime_percent
  default_threshold: 20
  default_threshold_unit: "%"
```

## 📚 Library & Data Contributions

### Dual-library architecture and the binding layer

- **Built-in library** (`custom_components/consumable_manager/library/`): shipped with the integration — `index.json` (type metadata), `consumables.json` (consumables), `names.json` (multi-language mappings).
- **User library** (`config/.consumable_manager/user_library.json`): local data written by the config UI and services; manual editing is supported (takes effect after restart). Entries with the same anchor: the user library wins and replaces the whole entry; a corrupt file is ignored with a warning.
- **Binding layer** (`.storage/consumable_manager.bindings`): entity ↔ consumable binding mappings persisted independently of entry config, maintained by the "Bind Entity / Unbind Entity" services and the config UI.

### Contribute your consumable data

Your user library is your contribution draft:

1. Copy `config/.consumable_manager/user_library.json` to `contributions/<your-github-username>/user_library.json` in the repo (sanitize `name` / `meta` before submitting).
2. Open a PR against the **main** branch (only your own directory's `user_library.json`).
3. GitHub Actions runs the ingestion tool automatically: field validation (model / identifier fields must be ASCII), anchor deduplication, multi-language splitting, sorting, and assembly into the built-in library, then commits the result back to the PR branch and removes the draft.
4. Maintainers review and merge into main.

> Auto push-back only works for PRs from **same-repo branches**; validation still runs for fork PRs, but the assembled `library/` must be synced manually before merging. Do not edit `library/` directly — that directory is written exclusively by CI.

See the [Library Contribution Guide](../custom_components/consumable_manager/library/README.md) (bilingual, shipped with the library).

## 💾 Data Storage

| Content | Location | Notes |
| :--- | :--- | :--- |
| Entry config (stock items, groups, thresholds, notification overrides, `last_replaced`, trigger baseline) | HA config entry options (`.storage/core.config_entries`) | Saved and reloaded with the config entry. |
| User library | `config/.consumable_manager/user_library.json` | Atomic write; on corruption the whole file is ignored with a warning. |
| Entity ↔ consumable bindings | `.storage/consumable_manager.bindings` | Separate Store. |
| To-dos | `.storage/consumable_manager.todos` | Isolated per entry; corrupt items are discarded. |
| Replacement history | `.storage/consumable_manager.history` | Isolated per entry, up to 20 per entry; the status sensor exposes the latest 5. |

## 💡 FAQ

#### Q: After binding a group, why do I see the member entities instead of the group itself?
#### A: A group entity's state is an aggregate value and cannot be evaluated against a threshold directly. On every refresh the integration recursively expands group members into actual entities and evaluates them one by one; membership changes are followed automatically with no reconfiguration.

#### Q: Why didn't I receive an alert notification after a restart?
#### A: Notifications are edge-triggered by design — sent only when the trigger set gains new members. Entries already abnormal when the baseline is first created or restored after a restart are not backfilled, preventing restart floods.

#### Q: Why didn't stock decrease after I checked off a replacement to-do?
#### A: Deduction requires both: the replaced entity (or custom group) is linked to a consumable ID through the binding layer, and a stock item exists whose linked type and consumable ID both match. If unbound or unmatched, only the replacement is recorded and no stock is deducted; you can also adjust manually via `adjust_stock`.

#### Q: Why didn't it auto check off when the reading recovered?
#### A: Only remaining life (full-scale band ≥ 95%) and elapsed usage time (≤ 5% of the threshold) support auto confirmation, and the full-scale band must hold for ≥ 5 minutes with no classification jump within 30 minutes; numeric, remaining time, and custom countdown can only be checked off manually. A weak recovery that only returns above the threshold without entering the full-scale band does not auto check off either.

#### Q: Does checking off a purchase to-do add stock automatically?
#### A: No. The purchase to-do is only a checklist reminder; it is marked complete automatically when quantity rises back to or above the threshold. Use `adjust_stock` (`action: add`) for actual restocking.

#### Q: Why is the group data sensor unavailable?
#### A: The group data sensor is fail-closed: if any member in the group is `unknown` / `unavailable` or missing, the state is unavailable; the replacement status sensor stays available as long as any member is available and only becomes unavailable when all members are unavailable.

#### Q: What if the user library file is corrupt?
#### A: The integration degrades gracefully, ignores the whole file, and logs a warning; the built-in library is unaffected. Repair or delete the file and restart to recover.

#### Q: Why doesn't the service dropdown show my custom type?
#### A: `services.yaml` is a static file; the dropdown only lists built-in types. Type the type key directly for custom types (`custom_value` is enabled); the backend validates that it exists in the merged library.

#### Q: Where is data stored when I pick "Custom" when adding a stock item?
#### A: It is written to the local user library `config/.consumable_manager/user_library.json` (atomic write) and added to the stock entry; next time you add an item it can be picked directly as a "Common consumable", and that file doubles as the contribution draft.
