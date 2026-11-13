# 04. Software Requirements Specification (SRS): FridgeASSIST 2.0
*(Structured after IEEE 29148 / 830 practice.)*

## 1. Introduction
**Purpose:** testable requirements for FridgeASSIST 2.0. **Scope:** API + PWA + ML inference + scheduler + device ingestion. **References:** docs 01-18; USDA FoodKeeper data; OWASP ASVS / API Top 10 (2023).

## 2. Overall description
**Perspective:** React PWA ↔ FastAPI ↔ PostgreSQL + object store; ONNX inference in-process; scheduler for alerts; optional ESP32-CAM devices posting signed captures.
**User classes:** Household owner, Household member, Device (machine identity), Admin.
**Operating environment:** Linux server (Docker), Python 3.12, 4+ vCPU, 8 GB RAM; modern browsers; ESP32-CAM (Wi-Fi, HTTPS).
**Assumptions:** phone photos taken within 20-60 cm; fridge camera has a fixed view.

## 3. Functional requirements

| ID | Requirement (shall) | Pri | Verification |
|---|---|---|---|
| FR-01 | Register/login/refresh/logout (Security S2); create households; invite/remove members; roles owner/member | M | Test |
| FR-02 | Accept image ≤ 8 MB (JPEG/PNG/WebP), sanitise, re-encode, strip EXIF | M | Test |
| FR-03 | Identify item(s): shelf photo → boxes; each crop → item class (produce list + "other/unknown") | M | Test (ML) |
| FR-04 | For supported produce, output `looks_fresh` / `looks_spoiled` / `not_sure` with calibrated P(spoiled) and confidence words; asymmetric threshold favouring spoiled recall | M | Test (ML) |
| FR-05 | Estimate shelf life: map item → FoodKeeper entry; compute `estimated_expiry` from anchor date, location, opened/cooked flags; conservative default | M | Test |
| FR-06 | Inventory CRUD with locations, quantities, dates; event log (added, moved, consumed, discarded_spoiled, discarded_other); household-scoped | M | Test |
| FR-07 | Alert engine: rules expiring_soon, expired, visual_spoiled, device_offline; dedupe (item, rule, day); quiet hours; channels in-app, web push, email (Telegram optional) | M | Test |
| FR-08 | Device enrollment via one-time code; signed capture ingestion (HMAC, timestamp, nonce); heartbeat; revoke | S | Test |
| FR-09 | Accept user corrections (item class, state, dates); quarantine; opt-in flag | S | Test |
| FR-10 | Statistics computed only from stored events | S | Inspection/Test |
| FR-11 | Reference lookup endpoint `/reference/shelf-life?q=` | C | Test |
| FR-12 | `GET /me/export`, `DELETE /me`; household deletion rules | M | Test |
| FR-13 | Admin: model versions and activation with hash check; health/metrics | S | Test |

## 4. External interfaces
**UI:** doc 10. **API:** `openapi.yaml` (`/api/v1`; separate `/iot/v1` for devices). **Device:** HTTPS POST `multipart/form-data` with headers `X-Device-Id`, `X-Timestamp`, `X-Nonce`, `X-Signature`. **Notifications:** Web Push (VAPID), SMTP, Telegram Bot API (optional). **Data:** USDA FoodKeeper import (JSON/XLS), read-only.

## 5. Non-functional requirements

| ID | Category | Requirement | Measure |
|---|---|---|---|
| NFR-P1 | Performance | Single-crop analysis p95 ≤ 0.8 s; shelf photo (≤ 15 items) p95 ≤ 3 s (CPU 8 vCPU) *(proposed)* | Locust |
| NFR-P2 | Capacity | 20 concurrent users, 20 devices posting every 15 min | Locust |
| NFR-R1 | Reliability | Readiness false until models load; no defaults on model failure | Test |
| NFR-R2 | Reliability | Scheduler is idempotent; restart never duplicates alerts | Test |
| NFR-R3 | Reliability | Concurrent writes never produce duplicate IDs or lost updates | Test |
| NFR-SEC1 | Security | Security Plan; ASVS L1 complete, L2 for V2-V5, V8 | Audit |
| NFR-SEC2 | Security | 0 High/Critical at release (ZAP, Bandit, pip-audit, Trivy) | CI |
| NFR-SEC3 | Security | Device requests rejected on bad signature, stale timestamp, replayed nonce | Test |
| NFR-A1 | Accuracy | Meets PD §7 on frozen and field sets | Eval harness |
| NFR-A2 | Calibration | ECE ≤ 0.05 | Eval harness |
| NFR-S1 | Safety | Zero outputs containing "safe to eat"/"safe" claims | Test (string/contract) |
| NFR-U1 | Usability | WCAG 2.2 AA; add-item ≤ 30 s | axe + user test |
| NFR-M1 | Maintainability | Clean clone → running ≤ 15 min; coverage ≥ 85% core | CI |
| NFR-O1 | Observability | JSON logs, request IDs, metrics, model version headers | Test |
| NFR-D1 | Data | Images retained ≤ 90 days default; deletion cascades to files | Test |
| NFR-L1 | Legal | Dataset registry complete; licences recorded | Inspection |

## 6. Data requirements
Doc 09. UUID keys; UTC timestamps; images in object store; reference data versioned.

## 7. Traceability (excerpt; full RTM in `docs/qa/rtm.csv`)

| Business req | SRS req | Design | Test |
|---|---|---|---|
| BR-01 | FR-06 | InventoryService | IT-inventory-* |
| BR-02 | FR-05 | ShelfLifeEngine | UT-shelf-* |
| BR-03 | FR-04 | Calibrator, FreshnessClassifier | ML-fresh-*, UT-abstain |
| BR-04 | FR-07 | AlertEngine | IT-alert-*, UT-dedupe |
| BR-06 | FR-08 | DeviceGateway | IT-device-* |
| BR-07 | FR-12, NFR-D1 | PrivacyService | IT-export, IT-delete |
| BR-10 | NFR-S1 | Copy/contract layer | UT-copy-no-safe-claims |

## 8. Acceptance
All Must requirements verified; no S1/S2 open; RTM has no orphan.
