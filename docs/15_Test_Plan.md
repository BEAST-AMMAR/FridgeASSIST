# 15. Test Plan: FridgeASSIST 2.0

## Part A. Scope and objectives
Verify every SRS requirement, prove safety-of-wording and shelf-life correctness, and measure ML honestly on unseen, de-duplicated data. Covers unit, integration, contract, E2E, ML evaluation, security, performance, accessibility, and device-protocol tests.

## Part B. FridgeASSIST-specific test design

### B1. Copy/wording safety
`UT-copy-01` scans every user-facing string constant for banned phrases (`safe to eat`, `guarantee`, `100%`, `no risk`); `UT-copy-02` API responses never include a bare "safe" field; `E2E-copy` Playwright asserts no banned phrase renders on any screen with a freshness result.

### B2. Shelf-life engine
`UT-shelf-01..09`: fridge/freezer/pantry windows; opened vs unopened; conservative-minimum default; missing reference → "no guidance" path; timezone-safe date math; boundary at exactly the expiry date; `today > expiry` → expired; visual-spoiled overrides date-status (never the reverse) — property test over random dates/labels confirms `status` is monotonic non-improving as `today` advances and as label worsens.

### B3. Alert engine
`IT-alert-idempotent`: run the evaluator twice for the same simulated "today" → exactly one alert per key. `IT-alert-quiet-hours`: alert generated at 23:00 local is delivered after 07:00. `IT-alert-channel-failure`: one channel failing does not block others; retried with back-off; `UT-alert-dedupe-key` uniqueness enforced at DB.

### B4. Device gateway (HMAC)
`IT-device-good-sig`, `IT-device-bad-sig`, `IT-device-stale-ts` (>300 s), `IT-device-replayed-nonce`, `IT-device-revoked`, `IT-device-tampered-body` (signature computed over original body must fail on modified body), `IT-device-rate-limit`. All failure cases must return the same generic 401 body (no information leakage about which check failed).

### B5. Inventory concurrency
`IT-concurrent-update-conflict` (two clients, stale `If-Match`), `IT-no-id-reuse` (add/delete/add cycle produces distinct UUIDs by construction, not by test), `IT-transactional-confirm` (confirming a scan either creates all items or none on failure).

### B6. Image intake / API
Same abuse suite as LaundryMann (bomb, polyglot, wrong magic, oversize, EXIF-strip) applied to both `/images` and `/iot/v1/captures` (with the 1 MB device cap); `IT-owner-scope-*` generalised to `IT-household-scope-*`; `IT-jwt-*`; `IT-rate-limit-login`.

### B7. End-to-end (Playwright)
`E2E-01` register → create household → scan sample shelf photo → review → confirm → item appears on Home. `E2A-02` low-confidence item → manual pick. `E2E-03` mark item consumed; stats update. `E2E-04` simulate device capture (via test hook) → alert appears with correct wording. `E2E-05` invite a second member, verify shared visibility. `E2E-06` delete account.

## Part C. ML evaluation protocol (FridgeASSIST)

| Model | Frozen test | Field set | Primary metrics | Acceptance (proposed) |
|---|---|---|---|---|
| Item detector | Held-out from fridge/shelf detection sources | 100 shelf photos | mAP@0.5, recall | ≥ 0.65 / ≥ 0.80 |
| Produce item ID | Group-split held-out (Fruits-360 style + real-world sets, de-duplicated) | 200 crops, ≥ 8 classes | Top-1, macro-F1 | ≥ 90% lab / ≥ 80% field |
| Freshness state | Same, per item-group thresholds | 200 crops across ripening/spoiling stages | Spoiled-recall @ precision ≥0.80, ECE, risk-coverage | ≥ 0.95 recall lab / ≥ 0.90 field; ECE ≤ 0.05 |

**Baselines always reported:** v1 CNN (retrained honestly on de-duplicated splits for a fair comparison), majority class, "always fresh" and "always spoiled" trivial baselines (these expose whether spoiled-recall is being gamed).
**Leakage check specific to v1's failure:** CI asserts that no augmented-copy hash appears in a different split than its original — this is the exact bug that produced v1's "92.3%".
**Slice report:** lighting, background, item type, ripeness stage, camera (phone vs ESP32-CAM if used). **Field test protocol:** photograph the *same* piece of produce daily for 5-7 days to capture the fresh→spoiling continuum (see Dataset Plan §4).

## Part D. Non-functional tests
Performance (Locust) per NFR-P1/P2; accessibility (axe + manual); security per Security Plan S13 plus device-protocol suite; compatibility (Chromium/WebKit/Firefox; Android/iOS); device simulator runs in CI as a scheduled job to catch protocol drift.

## Part E. Traceability
`docs/qa/rtm.csv`; CI fails if any Must requirement lacks a passing test id.

## Part F. Common testing standard
## T1. Test pyramid and scope

| Level | Share of tests | Tools | What it proves |
|---|---|---|---|
| Unit | ~70% | pytest, hypothesis, Vitest | Pure logic (decision engine, grouping, shelf-life math, validators) |
| Integration | ~20% | pytest + Testcontainers/PostgreSQL, httpx `AsyncClient` | Routes ↔ DB ↔ storage ↔ inference wrapper |
| Contract | CI job | schemathesis against OpenAPI | API matches its spec, no 500s on fuzzed input |
| End-to-end | ~5% | Playwright | Real user journeys in a browser |
| ML evaluation | Scheduled + on model change | Eval harness, `pytest -m ml` | Model quality, calibration, slice performance |
| Non-functional | Pre-release | locust, axe-core, ZAP | Performance, accessibility, security |

## T2. ML test protocol (applies to every model)

1. **Frozen test sets**: stored as manifest files with per-file SHA-256; a CI check fails if a test file appears in any training manifest.
2. **Leakage guards**: (a) split by *source image*, never by augmented copy; (b) near-duplicate removal with perceptual hashing (pHash Hamming distance ≤ 6) across splits; (c) group-aware split where a group = same product/scene/photographer session.
3. **Baselines**: majority-class, a trivial heuristic, and the **legacy model** are always reported next to the new model.
4. **Metrics**: per-class precision/recall/F1, confusion matrix, macro-F1, calibration (ECE, reliability diagram), selective accuracy vs coverage (risk–coverage curve), abstention rate.
5. **Slices**: lighting (bright/dim/warm), background (studio/cluttered), camera (2+ phones), resolution, item/fabric/colour class. A slice more than 10 points below average is a release blocker or a documented limitation.
6. **Invariance and directional tests** (behavioural testing): brightness ±20%, small rotation, JPEG quality 60–95 must not change the top prediction on ≥ 95% of clean samples; adding an obvious stain/rot region must not *reduce* the stain/spoiled score.
7. **Field test set**: a small, real, phone-photo set collected by you (protocol in the Dataset Plan). Never used for training or threshold tuning except the final one-time calibration split described there.
8. **Regression**: every model release must not be worse than the previous on any *safety* metric (spoiled-recall, hard-constraint violations).
9. **Reproducibility**: seed, library versions, dataset manifest hash, and git commit stored with each run (MLflow).

## T3. Test data management

Fixtures under `tests/fixtures/` (tiny, synthetic, licence-clean). Real dataset images are never committed. Golden JSON outputs for the decision engine are versioned and reviewed like code.

## T4. Performance test approach

Locust scenarios: (1) 10 concurrent users analysing images for 5 min; (2) spike to 50 users for 1 min; (3) soak 30 min. Record p50/p95/p99, error rate, CPU/RAM. Baseline measured **before** SLOs are finalised in Phase 0.

## T5. Accessibility and usability testing

axe-core in Playwright for every page; manual keyboard-only run; screen-reader smoke test (NVDA/VoiceOver) for the scan flow; 5-person hallway usability test per major release with the task list in the UX doc.

## T6. Exit criteria (per release)

No open S1/S2; ≥ 95% of planned tests executed and passing; coverage targets met; ML acceptance table met (or documented waiver); security gates clean; traceability matrix has no requirement without a passing test.
