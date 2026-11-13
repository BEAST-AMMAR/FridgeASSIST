# 02. Business Requirements Document (BRD): FridgeASSIST 2.0

## 1. Business context
Open-source, self-hosted consumer application and portfolio asset. Value = (a) reduces household food waste, (b) demonstrates rigorous ML + backend + IoT security engineering, (c) a base for future ideas.

## 2. Business objectives

| ID | Objective | KPI | Target |
|---|---|---|---|
| BO-1 | Credibility | README claims reproducible | 100% |
| BO-2 | Reduce waste (for testers) | Items discarded as spoiled per week vs baseline over 4 weeks (self-reported + events) | Directional decrease; measured, not promised |
| BO-3 | Trust and safety | Unsafe statements ("safe to eat") shipped | 0 |
| BO-4 | Production engineering | CI, SBOM, threat model, RTM present | All at v1.0 |
| BO-5 | Device realism | Signed device ingestion works end-to-end | Demonstrated with simulator + one real board (optional) |

## 3. Business requirements

| ID | Requirement | Pri | Traces to |
|---|---|---|---|
| BR-01 | The system shall let a household maintain an inventory of food items | Must | FR-06 |
| BR-02 | The system shall estimate item shelf life from published guidance | Must | FR-05 |
| BR-03 | The system shall flag items that appear spoiled, with uncertainty | Must | FR-04 |
| BR-04 | The system shall notify users of expiring/spoiled items | Must | FR-07 |
| BR-05 | The system shall support several users per household | Should | FR-01 |
| BR-06 | The system shall accept images from an enrolled camera device securely | Should | FR-08 |
| BR-07 | User data shall be private, exportable, deletable | Must | FR-12, SEC |
| BR-08 | Model performance claims shall come from held-out real data | Must | Test Plan |
| BR-09 | The project shall be reproducible in ≤ 15 min | Must | NFR-M1 |
| BR-10 | The system shall never claim food is safe to eat | Must | BRL-1 |

## 4. Business rules

| ID | Rule |
|---|---|
| BRL-1 | Output wording is "looks fresh / looks spoiled / not sure", never "safe/unsafe to eat". |
| BRL-2 | Image-based freshness is offered only for supported produce classes; other foods use date guidance only. |
| BRL-3 | A visual "spoiled" signal with sufficient probability overrides a date-based "still fine" status; a visual "fresh" signal never extends the date-based expiry. |
| BRL-4 | Shelf-life estimates use the **conservative** end of the published range by default. |
| BRL-5 | Low-confidence results are shown as "Not sure" and never trigger an automatic discard status. |
| BRL-6 | User corrections are used to improve models only with explicit opt-in and after review. |
| BRL-7 | An alert is sent at most once per (item, rule, day) and respects quiet hours. |

## 5. Stakeholder needs

| Stakeholder | Need | Requirement |
|---|---|---|
| Household user | Simple add + timely nudges | BR-01, BR-04 |
| Privacy-conscious user | Photos private | BR-07 |
| Reviewer | Honest, tested system | BR-08, BR-09 |

## 6. Cost-benefit (student project)

| Item | Estimate |
|---|---|
| Developer time | ~16 weeks × 12 h ≈ 190 h |
| Training compute | Free GPU tiers or ≈ USD 20-40 |
| Hosting demo | ≈ USD 5-10/month VPS |
| Optional hardware | One ESP32-CAM class board plus optional gas sensor (low cost) |
| Field data | ~15 h of photography over 2-3 weeks |

## 7. Constraints
Solo capacity; public-dataset licences; produce-only vision; ESP32-CAM image quality/lighting limits; privacy law compliance.

## 8. Compliance
DPDP Act 2023 (India) / GDPR principles; food-safety disclaimer; dataset licence compliance; email/push consent for notifications.

## 9. Acceptance
All Must requirements verified in the traceability matrix; BO-1..BO-4 met at v1.0.
