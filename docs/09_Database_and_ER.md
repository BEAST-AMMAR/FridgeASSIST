# 09. Database Schema and ER: FridgeASSIST 2.0

Engine: PostgreSQL 16; DDL in **`schema.sql`**; Alembic migrations.

## 1. ER diagram

```mermaid
erDiagram
  USERS ||--o{ REFRESH_TOKENS : has
  USERS ||--o{ HOUSEHOLD_MEMBERS : joins
  HOUSEHOLDS ||--o{ HOUSEHOLD_MEMBERS : has
  HOUSEHOLDS ||--o{ STORAGE_LOCATIONS : defines
  HOUSEHOLDS ||--o{ FOOD_ITEMS : holds
  HOUSEHOLDS ||--o{ DEVICES : owns
  HOUSEHOLDS ||--o{ ALERTS : receives
  FOOD_ITEMS ||--o{ ITEM_EVENTS : logs
  FOOD_ITEMS ||--o{ ASSESSMENTS : observed_by
  FOOD_ITEMS }o--o| SHELF_LIFE_REFERENCE : guided_by
  IMAGES ||--o{ ASSESSMENTS : evidence
  DEVICES ||--o{ DEVICE_CAPTURES : sends
  DEVICE_CAPTURES }o--|| IMAGES : stores
  ALERTS ||--o{ ALERT_DELIVERIES : delivered_via
  USERS ||--o{ NOTIFICATION_CHANNELS : configures
  SCANS ||--o{ SCAN_PROPOSALS : proposes
  ASSESSMENTS }o--|| MODEL_VERSIONS : made_with
  FOOD_ITEMS ||--o{ CORRECTIONS : corrected
```

## 2. Data dictionary (summary)

| Table | Purpose | Key columns / notes |
|---|---|---|
| `users` | Accounts | uuid, `email citext unique`, `password_hash`, `display_name`, `tz`, `share_for_training` |
| `refresh_tokens` | Rotating tokens | hash, `family_id`, expiry, revoked |
| `households` | Sharing unit | name, `tz`, `quiet_start/quiet_end`, `expiring_days` |
| `household_members` | Membership | `(household_id, user_id)` PK, `role` owner/member |
| `storage_locations` | Fridge/freezer/pantry zones | `kind`, `name` |
| `shelf_life_reference` | FoodKeeper import | `source_id`, `name`, `category`, `keywords[]`, day windows per location/state (min/max), `tips`, `source_version` |
| `food_items` | Inventory | `household_id`, `name`, `category`, `qty`, `unit`, `location`, `purchase_date`, `opened_at`, `cooked`, `expiry_date`, `expiry_source` (foodkeeper/user/label), `reference_id`, `status`, `version` |
| `item_events` | Append-only log | `item_id`, `type`, `actor_user_id`, `meta`, `ts` |
| `images` | Sanitised uploads | owner/household, `storage_key`, `sha256`, `expires_at` |
| `scans`, `scan_proposals` | Analysis result before confirmation | proposals hold item guess, state, alternatives, suggested dates |
| `assessments` | Time-stamped visual observations | `item_id`, `image_id`, `label`, `p_spoiled`, `model_version_id`, `ts` |
| `alerts` | Generated alerts | `(item_id, rule, local_date)` UNIQUE, `level`, `message`, `ack_at` |
| `alert_deliveries` | Per-channel delivery | `channel`, `status`, `attempts`, `last_error` |
| `notification_channels` | User prefs | kind (push/email/telegram), endpoint (encrypted), verified |
| `devices` | Enrolled cameras | `household_id`, `name`, `secret_enc`, `active`, `last_seen_at`, `enroll_code_hash` |
| `device_captures` | Ingested frames | `device_id`, `image_id`, `received_at`, `nonce` (unique with device) |
| `corrections` | User fixes | status quarantined/approved/rejected, `share_ok` |
| `model_versions` | Registry | name, version, sha256, metrics, active |
| `audit_log` | Security events | event, meta, ts |

## 3. Integrity rules
* Cascade deletes from `users`/`households` support full erasure; `model_versions` and `shelf_life_reference` are `RESTRICT`/`SET NULL` as appropriate.
* `food_items.version` increments on update (optimistic locking); updates require `WHERE version = :v`.
* `alerts` UNIQUE `(item_id, rule, local_date)` gives idempotent scheduling.
* `device_captures` UNIQUE `(device_id, nonce)` supports replay protection at DB level (plus a short-TTL cache).
* Check constraints for enums, quantities > 0, date sanity (`expiry_date ≥ purchase_date - interval '1 year'`).
* Household scoping enforced in repositories and by Row-Level Security policies.

## 4. Indexing

| Index | Reason |
|---|---|
| `food_items (household_id, status)` | Dashboard |
| `food_items (household_id, expiry_date) WHERE status IN ('ok','expiring_soon')` | Alert scan |
| `assessments (item_id, ts desc)` | Timeline |
| `alerts (household_id, created_at desc)` | Alert center |
| `device_captures (device_id, received_at desc)` | Device health |
| `shelf_life_reference USING gin (keywords)` | Lookup |

## 5. Reference data import
Script `reference/import_foodkeeper.py` loads the FoodKeeper JSON (or XLS), normalises units (days/weeks/months → days), records `source_version` and download date, and fails the build if parsing yields < 300 rows (sanity check against the published ~400-item scope).

## 6. Retention and deletion
Retention job deletes expired images and rows referencing them; `DELETE /me` cascades. Events and assessments are anonymised (user id nulled) when a member leaves a household that continues.

## 7. v1 → v2 notes
v1 `data/inventory.json` items may be imported once into a chosen household (names, status, timestamps); v1 image files should be discarded (unknown provenance, publicly served).
