# 08. Technical Design Document (TDD): FridgeASSIST 2.0
*Includes the Test-Driven Development plan.*

## 1. Domain types

```python
class FreshLabel(str, Enum): FRESH="looks_fresh"; SPOILED="looks_spoiled"; UNSURE="not_sure"; NA="not_applicable"
class Location(str, Enum): FRIDGE="fridge"; FREEZER="freezer"; PANTRY="pantry"; OTHER="other"
class ItemStatus(str, Enum): OK="ok"; EXPIRING="expiring_soon"; EXPIRED="expired"; VISUAL_SPOILED="looks_spoiled"; CONSUMED="consumed"; DISCARDED="discarded"

class Assessment(BaseModel):
    label: FreshLabel
    p_spoiled: float | None          # calibrated; shown rounded to 5% only in "Why?"
    confidence_word: Literal["sure","likely","guess","not_sure"]
    model_version: str

class ShelfWindow(BaseModel):
    min_days: int | None; max_days: int | None; source: str; note: str | None
```

## 2. Freshness decision and calibration

```
def assess(logits_state, group, calib):
    T = calib.temperature[group]
    p = sigmoid(logits_state / T)
    hi, lo = calib.tau_high[group], calib.tau_low[group]
    if p >= hi: return SPOILED
    if p <= lo: return FRESH
    return UNSURE
```
Temperature per group is fit by minimising validation NLL; thresholds chosen on validation to satisfy spoiled-recall ≥ 0.95 (τ_high) and fresh-precision ≥ 0.90 (τ_low); bands frozen after tuning. Group = item class or class cluster when data is thin.

## 3. Shelf-life engine

```
def estimate_expiry(item, ref, today, tz):
    w = ref.window(location=item.location, opened=item.opened_at is not None, cooked=item.cooked)
    if w is None: return None, "no_guidance"
    anchor = item.purchase_date or item.added_at.date()
    days = w.min_days if w.min_days is not None else w.max_days   # conservative
    return anchor + timedelta(days=days), "foodkeeper"

def status_of(item, latest_assessment, today, horizon):
    if latest_assessment and latest_assessment.label == SPOILED: return VISUAL_SPOILED
    if item.expiry and today > item.expiry: return EXPIRED
    if item.expiry and today >= item.expiry - timedelta(days=horizon): return EXPIRING
    return OK
```
Aliases mapping (`reference/aliases.yaml`): "capsicum" → "bell pepper", "brinjal" → "eggplant", etc., so Indian usage matches FoodKeeper names.

## 4. Alert engine

```
def evaluate_household(h, now):
    for item in active_items(h):
        for rule in rules_for(item, now):                 # expiring_soon, expired, visual_spoiled
            key = (item.id, rule.name, local_date(now, h.tz))
            insert_alert_if_absent(key, payload)          # UNIQUE constraint = idempotency
    for alert in pending_alerts(h):
        deliver(alert, channels_for(alert, quiet_hours=h.quiet))   # retry w/ back-off
```
Delivery states: `pending → sent | failed(retry n) | suppressed(quiet)`; a failed channel never blocks others.

## 5. Device signature verification

```
def verify(req, now):
    d = devices.get(req.device_id); require d and d.active
    require abs(now - req.timestamp) <= TOL
    require nonce_cache.add_if_absent((d.id, req.nonce), ttl=600)
    body_hash = sha256(req.body)
    expected = hmac_sha256(d.secret, f"{d.id}|{req.timestamp}|{req.nonce}|{body_hash}")
    require hmac.compare_digest(expected, req.signature)
```
The device secret is stored **encrypted** (or as a derived key) server-side because HMAC needs the raw secret; use an envelope key from environment/KMS. All failures return the same `401` body.

## 6. Scan flow

`ScanService.scan(image, mode)` → detect → crops → batch classify → for each crop return `{item_guess (calibrated), state, alternatives, suggested_expiry}`; **nothing is written to inventory until `confirm`**. Low-confidence item → `unknown` with reference search box.

## 7. API design
Versioned `/api/v1`, cursor pagination, ETag/`version` for optimistic concurrency, `Idempotency-Key` on scan/confirm, problem+json, separate In/Out schemas. Core endpoints in `openapi.yaml`:

| Method | Path | Purpose |
|---|---|---|
| POST | /auth/register, /login, /refresh, /logout | Session |
| POST/GET | /households; POST /households/{id}/invites | Household |
| POST | /images | Upload |
| POST | /scans | Analyse image → proposals |
| POST | /scans/{id}/confirm | Create items from reviewed proposals |
| GET/POST/PATCH/DELETE | /households/{id}/items | Inventory |
| POST | /items/{id}/events | consume / discard / move |
| GET | /households/{id}/alerts; POST /alerts/{id}/ack | Alerts |
| POST | /devices/enroll-code; GET/DELETE /devices | Device admin |
| POST | /iot/v1/captures; /iot/v1/heartbeat | Device ingestion (HMAC) |
| GET | /reference/shelf-life | Reference search |
| GET | /households/{id}/stats | Real stats |
| GET | /me/export; DELETE /me | Privacy |
| GET | /health/live, /health/ready | Ops |

## 8. Concurrency and resource control
Optimistic locking (`version` int) on items; DB transactions for confirm; semaphore for inference; queue caps and `503 + Retry-After`; scheduler advisory lock (`pg_try_advisory_lock`).

## 9. Copy/wording layer
A single `copy.py` maps labels to user strings; tests fail if any string contains banned phrases (`safe to eat`, `safe`, `guaranteed`, `100%`). All UI strings come from it or from i18n files checked by the same test.

## 10. Test-Driven Development plan

| Step | First failing tests | Then implement |
|---|---|---|
| 1 | `test_copy_no_safe_claims` | Copy layer |
| 2 | `test_expiry_by_location`, `test_conservative_min`, `test_no_extension_from_fresh_photo`, timezone/boundary cases | ShelfLifeEngine |
| 3 | `test_alert_idempotent_rerun`, `test_quiet_hours_delay`, `test_channel_failure_does_not_block` | AlertEngine (fake clock/channels) |
| 4 | `test_concurrent_update_conflict`, `test_no_id_reuse` | InventoryService |
| 5 | HMAC suite: bad sig, stale, replay, revoked, tampered body | DeviceGateway |
| 6 | Calibration tests on synthetic logits (ECE, band assignment) | Calibrator |
| 7 | Upload abuse fixtures | ImageService |
| 8 | IDOR suite (household scoping), JWT tamper suite | Auth + repos |
| 9 | Contract tests (schemathesis) | Routers |
| 10 | Playwright: add by scan, low-confidence path, alert center | PWA |

Property tests (hypothesis): for any item/dates/location, `expiry_est ≥ anchor`; `status` monotonic as `today` increases; alerts never exceed one per key per day.
Mutation testing (`mutmut`) on `shelf_life`, `alerts`, `calibration`; survivors < 10%.

## 11. Extension design (not built now)
`assessments` are time-stamped rows per item, so any future time-series or trajectory work can read them without schema changes.
