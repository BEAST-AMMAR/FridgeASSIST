# 12. Roadmap: FridgeASSIST 2.0

Assumptions: 1 developer, ~12 h/week, 16 weeks, free GPU tiers. Estimates include a 25% buffer.

## 1. Phase overview

```mermaid
gantt
  title FridgeASSIST 2.0 (relative weeks)
  dateFormat  YYYY-MM-DD
  axisFormat  W%W
  section P0 Stop the bleeding
  Repo cleanup, close public /uploads and open CORS, honest README     :p0a, 2026-10-05, 7d
  Baselines + eval harness + dataset registry + FoodKeeper import      :p0b, after p0a, 14d
  section P1 Foundation
  API skeleton, auth, households, DB, CI, containers                  :p1, after p0b, 21d
  section P2 Perception
  Detector + produce classifier + calibration                         :p2a, after p1, 21d
  Shelf-life engine + alert engine                                    :p2b, after p2a, 14d
  section P3 Product and devices
  PWA, scans/confirm flow, device gateway + firmware/simulator         :p3, after p2b, 28d
  section P4 Hardening
  Security, load, a11y, field test, docs, release                     :p4, after p3, 14d
```

## 2. Phases, deliverables, exit criteria

| Phase | Weeks | Deliverables | Exit criteria |
|---|---|---|---|
| **P0** | 1-3 | Take down or firewall the public `/uploads` mount and `*` CORS if v1 is deployed anywhere; delete dead files (`models __init__.py`, duplicate `src/`); honest README; dataset registry; FoodKeeper import script + sanity check; field set v0 (100 photos across ≥ 8 produce types); baseline latency/accuracy report | No public unauthenticated image access anywhere; README claims reproducible or removed; FoodKeeper import produces ≥ 300 rows |
| **P1** | 4-6 | FastAPI skeleton, Argon2id+JWT+refresh, households/membership, Postgres+Alembic, image sanitiser, OpenAPI, Docker compose, CI, IDOR/JWT/upload suites | CI green; clean-clone ≤ 15 min; security suites pass |
| **P2a** | 7-9 | Item detector fine-tuned, produce classifier (two heads) trained on deduped/grouped data, ONNX export, calibration + thresholds | Meets §7 targets on frozen+field sets; ONNX parity; latency budget met |
| **P2b** | 10-11 | ShelfLifeEngine (FoodKeeper-driven), AlertEngine with idempotent scheduling, notification channels (in-app, web push, email) | Property tests green; no duplicate alerts across restarts |
| **P3** | 12-15 | React PWA (all wireframes), scans/confirm flow, device gateway (HMAC), reference ESP32-CAM firmware + simulator | E2E happy + low-confidence paths pass; simulator drives real end-to-end demo |
| **P4** | 16 | ZAP scan, load test, axe audit, field test v1 (300 photos, ≥ 8 produce types incl. Indian staples), model cards, SBOM, v1.0 tag | Release checklist complete |

## 3. Milestones

| ID | Milestone | Week |
|---|---|---|
| M0 | v1 exposure closed, honest docs | 3 |
| M1 | Secure multi-user API | 6 |
| M2 | Produce ID + freshness pipeline validated | 9 |
| M3 | Real shelf-life + non-duplicating alerts | 11 |
| M4 | Feature-complete PWA + device path | 15 |
| M5 | v1.0 release | 16 |

## 4. Dependencies and critical path
FoodKeeper import (P0) blocks the shelf-life engine; field-set collection (2-3 weeks of photographing real produce as it ages) is the long pole and should start in week 1 in parallel with coding; GPU quota blocks P2a; ESP32-CAM hardware (optional) should be ordered in week 1 if used.

## 5. Capacity and contingency
Cut in this order if time is short: Telegram channel → package-label OCR → real hardware device (keep simulator only) → shelf photo multi-item (keep single-item scan) → stats dashboard polish. **Never cut:** security (HMAC, auth, household scoping), calibration/abstention, the "never claim safe to eat" copy layer, honest README.

## 6. Post-v1.0 backlog (parked)
Package barcode/OCR expiry dates, more produce classes (Indian regional produce with own field data), optional gas sensor adapter, native wrapper, and the separate flagship idea to be discussed later.

## 7. Weekly cadence
Same as LaundryMann: Monday plan, Wednesday risk review, Friday demo + RTM/risk update; monthly dependency/licence review.
