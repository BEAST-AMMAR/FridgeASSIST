# 05. Functional Requirements Document (FRD): FridgeASSIST 2.0

## M1. Accounts and households (FR-01, FR-12)
* **Inputs:** email, password, display name; household name; invite email.
* **Processing:** Argon2id; JWT + rotating refresh (Security S2); household created with creator as `owner`; invite = single-use token (24 h) sent by email; members can be removed by owner.
* **Rules:** every inventory query is scoped by `household_id` membership; user may belong to multiple households; last owner cannot leave without transferring or deleting.
* **Acceptance:** non-member gets 404 on any household resource; invite token single-use; deletion of owner account transfers or deletes household with explicit confirmation.

## M2. Image intake (FR-02)
Same pipeline as Security S4: size cap, magic bytes, pixel cap, orient, strip EXIF, resize long edge to 1280, re-encode, UUID storage. Output: `image_id`, size, blur/exposure scores (low quality → hint to retake). Errors: 413/415/422 as problem+json.

## M3. Detection and identification (FR-03)
* **Shelf photo:** detector proposes boxes and coarse categories (fruit, vegetable, package, container, egg carton, bottle). Crops ≥ 64 px continue to identification.
* **Item ID:** classifier over supported produce (initial list: apple, banana, orange, grape, guava, jujube, mango, pomegranate, strawberry, bell pepper, carrot, cucumber, potato, tomato) plus `other`. Calibrated; if confidence low → `unknown` and user picks from list or free text.
* **Rule:** the system never invents an item name; unsupported items are added manually or via the reference search.
* **Acceptance:** item top-1 ≥ target; `other`/unknown path tested; no ImageNet label ever surfaces.

## M4. Freshness assessment (FR-04)
* **Applies only** to supported produce classes (BRL-2). Others return `not_applicable` with date guidance.
* **Model:** backbone shared with item ID; state head outputs P(spoiled); **temperature-scaled**; decision bands (tuned on validation, frozen):

| P(spoiled) | Label | UI wording |
|---|---|---|
| ≥ τ_high (e.g. 0.70, tuned so spoiled-recall ≥ 0.95) | `looks_spoiled` | "Looks spoiled: check before using" |
| ≤ τ_low (e.g. 0.15) | `looks_fresh` | "Looks fresh" |
| between | `not_sure` | "Not sure: check it yourself" |

Thresholds are **per item-group** if validation shows large differences (e.g. banana vs pomegranate).
* **Never** displays "rotten %". It shows the label and (in the "Why?" detail) the calibrated probability rounded to 5%.
* **Acceptance:** spoiled-recall and ECE meet targets; UT-copy test bans "safe to eat".

## M5. Shelf-life engine (FR-05)
* **Reference:** FoodKeeper entries imported to `shelf_life_reference` (name, category, keywords, min/max days for pantry/refrigerator/freezer, opened/cooked variants where present, tips, source version).
* **Matching:** item name → normalised keywords → best entry (fuzzy match with threshold; user can pick another); unmatched → "No guidance found" and user sets a date manually.
* **Computation:**

```
anchor = purchase_date or added_at
window = reference.days(location, state=opened/cooked/whole)
expiry_est = anchor + window.min           # BRL-4 conservative default
if user_expiry provided: expiry = user_expiry (source=user)
if package_date_ocr provided: expiry = ocr_date (source=label)
status = expired if today > expiry else expiring_soon if today >= expiry - N else ok
if latest_assessment == looks_spoiled: status = looks_spoiled   # BRL-3
```
* **Never** lengthens expiry because the photo looks fresh.
* **Acceptance:** unit tests for each location and state; boundary dates; timezone (user tz) handling.

## M6. Inventory and events (FR-06)
* Items: name, category, quantity + unit, location (fridge/freezer/pantry/other), purchase/opened/cooked dates, expiry (est/user/label), status, notes.
* Events append-only: `added, moved, opened, consumed, discarded_spoiled, discarded_other, assessment`.
* Concurrency: optimistic locking (`version` column); IDs are UUIDs; writes in DB transactions (fixes v1 duplicate `len+1` IDs and file races).
* **Acceptance:** concurrent update test produces `409` for stale version; deleting then adding never reuses an ID.

## M7. Alert engine (FR-07)
* **Scheduler:** every 15 min per household (APScheduler, DB advisory lock so only one instance runs).
* **Rules:** `expiring_soon` (≤ N days, default 2), `expired`, `visual_spoiled` (from latest assessment), `device_offline` (no heartbeat > 24 h).
* **Dedupe key:** `(item_id, rule, local_date)`; `alerts` unique constraint enforces idempotency.
* **Channels:** in-app always; web push/email/Telegram per user preference; quiet hours (default 22:00-07:00 local) delay non-critical alerts.
* **Wording:** BRL-1 compliant; includes item, reason, and suggested action ("Use today", "Check it").
* **Acceptance:** duplicate run creates no new alerts; retry on channel failure with back-off; delivery logged in `alert_deliveries`.

## M8. Devices (FR-08)
* **Enrollment:** user requests a one-time code (10 min); the device (or provisioning tool) exchanges code + device public info for `device_id` and a 256-bit secret shown once.
* **Ingestion request:** `POST /iot/v1/captures` with headers `X-Device-Id`, `X-Timestamp` (UTC epoch), `X-Nonce` (random 128-bit), `X-Signature` = HMAC-SHA256(secret, `device_id|timestamp|nonce|sha256(body)`); body = JPEG ≤ 1 MB.
* **Server checks:** device active; |now − timestamp| ≤ 300 s; nonce unused (cache/DB, 10-min TTL); signature constant-time compare; rate limit per device.
* **Processing:** sanitise image → shelf detection → assessments; **no alert without item identity**: detected items are matched to inventory by category/location/recency; unmatched spoiled-looking items produce a *proposal* the user must confirm ("Something in the fridge looks spoiled: which item?").
* **Heartbeat:** `POST /iot/v1/heartbeat` (status, Wi-Fi RSSI, optional temp/humidity).
* **Acceptance:** bad signature/stale/replay → 401 with generic error; revoked device → 403; simulator passes all.

## M9. Corrections and feedback (FR-09)
User can fix item class, state, or dates from any scan result; stored `quarantined`; opt-in default off; never auto-trained.

## M10. Statistics (FR-10)
Computed from `inventory_events`: consumed vs discarded (spoiled/other) counts, top wasted items, estimated waste rate. No fabricated numbers.

## M11. Privacy (FR-12)
Export (JSON + images ZIP) and delete as in Security S9; household deletion cascades after confirmation.

## Global error/wording rules
problem+json; user-facing copy reviewed for BRL-1; UI never shows raw model class names or ImageNet labels.
