# 01. Project Document (PD): FridgeASSIST 2.0

## 1. Vision and purpose
FridgeASSIST helps a household **waste less food** by tracking what is in the fridge/kitchen, estimating how long each item should last from authoritative storage guidance, and flagging items that *look* spoiled, with honest uncertainty. Photos come from a phone or an optional low-cost camera in the fridge.

**Role of each part:** the *vision model* provides a visual freshness indicator (produce only); the *shelf-life engine* provides dates from published storage data (USDA FoodKeeper) adjusted for storage location and purchase/open date; the *alert engine* tells the right person at the right time; the *inventory* is the system of record.

## 2. Problem statement
Households throw away food they forgot about or misjudged. Commercial smart fridges now recognise food with large multimodal models (e.g. a 2026 flagship fridge that identifies foods without a fixed item list), but they are tied to expensive appliances. A phone-first, self-hosted, privacy-respecting alternative that works with any fridge is a real niche. A small binary "fresh/rotten" CNN is not that alternative; v1 stops there.

## 3. Baseline: what v1 actually is (audit summary)

| Area | v1 reality | Consequence |
|---|---|---|
| Freshness model | Custom 4-block CNN, ~26M parameters (`fc1` alone ≈ 25.7M); README says 2.89M / 15 MB; no weights shipped | Numbers false; heavy overfit risk |
| Data | 10 seed images → augmented into 1,000 synthetic images → random split | Val/test leak; the "92.3%" claim is meaningless |
| Output | Fresh/Rotten + `rotten_percent` = softmax×100 | Misread as degree of rot |
| Item ID | ImageNet MobileNetV3; only apple/banana/orange normalised | Inventory names unreliable |
| IoT | Simulator posts random images; endpoint has no auth; alert = one frame "rotten" > 0.8 with no item identity | Not a real system; injectable |
| Storage | `data/inventory.json`; IDs = `len(list)+1` | Duplicate IDs after deletes; no concurrency |
| Security | No auth; CORS `*` with credentials; `/uploads` publicly served; unsafe `torch.load` | Data exposure, RCE risk |
| Repo | Flattened file names (`models __init__.py`), imports point to missing `src/models/`; duplicate modules; compose runs a non-existent `api_server.py` | Clean clone doesn't run |
| Docs | "100% complete, production ready" | Credibility loss |

Full list with fixes: **18_Remediation_Backlog.md**.

## 4. Objectives (SMART)

| ID | Objective | Measure | Target |
|---|---|---|---|
| O1 | Replace unvalidated model with a validated one | Metrics on de-duplicated test + field set | Meet §7 by end of Phase 3 |
| O2 | Add real shelf-life logic | Items with estimated dates from FoodKeeper mapping | ≥ 90% of common produce/dairy/egg items mapped |
| O3 | Secure by default | ZAP/Bandit/pip-audit/IDOR/device-signature suites | 0 High/Critical at v1.0 |
| O4 | Real multi-user data model | Households, roles, DB constraints | Implemented and tested |
| O5 | Real device path | Signed ESP32-CAM ingestion + simulator | Spec + reference firmware + tests |
| O6 | Reproducible | Clean clone → running | ≤ 15 min |
| O7 | Honest documentation | README claims reproducible | 100% |

## 5. Scope

**In scope:** produce identification and freshness assessment; multi-item shelf photo scan; inventory with locations and events; shelf-life engine; alerts (in-app, web push, email, optional Telegram); households; device enrollment and signed uploads; feedback/corrections; real waste statistics; privacy export/delete; CI/CD.

**Explicitly limited:** image-based freshness is **produce only** (datasets cover fruit and vegetables). Meat, fish, dairy, cooked food rely on dates and guidance, not vision.

**Out of scope (deferred):** recipe generation, nutrition analysis, barcode/product database, grocery ordering, native apps, real gas sensing (adapter interface only), the separate flagship idea.

**Extension points kept:** an `assessments` table storing time-stamped observations per item (useful for any later time-series work) and pluggable detector/classifier interfaces.

## 6. Stakeholders

| Stakeholder | Interest |
|---|---|
| Owner/developer | Learning, portfolio, working product |
| Household users | Less waste, less effort |
| Reviewers/recruiters | Evidence of rigor |
| Household members (shared fridge) | Shared visibility, fair alerts |

## 7. Success criteria (proposed; re-baseline in Phase 0)

| Capability | Metric | Target |
|---|---|---|
| Item identification (14+ produce classes) | Top-1 | ≥ 90% lab test, ≥ 80% field |
| Spoiled detection | Recall at precision ≥ 0.80 | ≥ 0.95 lab, ≥ 0.90 field |
| Calibration | ECE | ≤ 0.05 |
| Abstention | Rate on field set | ≤ 20% |
| Latency (CPU 8 vCPU) | Single crop / shelf photo p95 | ≤ 0.8 s / ≤ 3 s |
| Alerts | Delivery after evaluation | ≤ 60 s, no duplicates |
| Shelf-life coverage | Items with mapped guidance | ≥ 90% |

Rationale for asymmetric spoiled-recall target: telling a user "fresh" about spoiled produce costs more than a false "check this".

## 8. Constraints and assumptions
Solo developer (~10-15 h/week); CPU laptop → train on free GPU tiers (quotas change), serve on CPU with ONNX; Kaggle-style datasets are studio-like and heavily augmented, so a **self-collected field set** is mandatory; ESP32-CAM hardware optional (≈ low cost) and simulator used in CI.

## 9. Deliverables
API + PWA + models with model cards + dataset registry + reference firmware/spec + tests/CI + docs.

## 10. Glossary

| Term | Meaning |
|---|---|
| ECE | Expected Calibration Error |
| Abstain | Return "Not sure" instead of a guess |
| FoodKeeper | USDA FSIS open dataset of food storage timelines |
| Household | Group of users sharing one inventory |
| Assessment | One time-stamped visual freshness observation of an item |
| HMAC | Keyed hash used to sign device requests |
