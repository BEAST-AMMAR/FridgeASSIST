# 13. Risk Management Log: FridgeASSIST 2.0

Scoring and process identical to the shared standard (LaundryMann doc 13 §intro). Review weekly.

| ID | Risk | L | I | Score | Early-warning trigger | Mitigation (prevent) | Contingency (if it happens) | Status |
|---|---|---|---|---|---|---|---|---|
| R01 | Public datasets (studio, heavily augmented) don't match real fridge photos | 5 | 4 | 20 | Field accuracy > 10 pts below test | Field set early; domain-appropriate augmentation (backgrounds, lighting); fine-tune on field-train | Narrow supported produce list; raise abstention threshold | Open |
| R02 | Data leakage from augmented duplicates across splits (v1's exact failure mode) | 4 | 4 | 16 | Val/test accuracy implausibly high | Original-image-only, pHash dedup, group split, frozen manifests | Recompute and re-report metrics | Open |
| R03 | False "looks fresh" on spoiled produce reaches a user | 3 | 5 | 15 | Spoiled-recall test failure; user report | Asymmetric thresholds, "Not sure" band, produce-only scope | Raise τ_high, hotfix, notify affected users if identifiable | Open |
| R04 | Wording implies a food-safety guarantee ("safe to eat") | 2 | 5 | 10 | Copy-layer test failure; user report | Centralised `copy.py`, banned-phrase test, review | Hotfix copy, post-mortem | Open |
| R05 | Device secret compromise (cloned/stolen ESP32-CAM) | 2 | 4 | 8 | Anomalous capture pattern from one device | Per-device secret, replay/timestamp checks, rate limit, revoke capability | Revoke device, rotate secret, audit captures | Open |
| R06 | Public `/uploads` style exposure reintroduced | 2 | 5 | 10 | Any static mount serving user data | Private storage + signed URLs by design; code review checklist | Take mount down, rotate storage keys, notify users | Open |
| R07 | Dataset licence restrictions (scraped/competition sources) | 4 | 3 | 12 | Licence unclear | Registry + allowed-use column; model cards research-only where needed | Replace dataset; restrict redistribution | Open |
| R08 | AGPL-3.0 obligations if using Ultralytics detector | 3 | 3 | 9 | Plan to close-source | Detector behind interface (ADR-04) | Swap to RF-DETR (Apache-2.0) | Open |
| R09 | CPU latency exceeds budget for shelf photos with many items | 3 | 3 | 9 | p95 > 3 s in Phase 0/2 | Batch crops, quantise, downscale, cap items/photo | Async processing with progress UI | Open |
| R10 | FoodKeeper entries don't cover an item (esp. Indian staples) | 4 | 2 | 8 | "No guidance found" rate high | Alias mapping table, manual fallback, user-set dates | Crowd-source local additions with review | Open |
| R11 | Alert scheduler runs twice (multi-instance) causing duplicates | 2 | 3 | 6 | Duplicate alerts observed | DB advisory lock, UNIQUE constraint on alert key | Dedupe job, incident note | Open |
| R12 | Notification channel outage (push/SMTP) | 3 | 2 | 6 | Delivery failures spike | Retry w/ backoff, multi-channel, in-app always available | Fall back to in-app only; alert user of the outage | Open |
| R13 | Household data leaks across households (authZ bug) | 2 | 5 | 10 | IDOR test failure | Household-scoped repos + RLS | Patch, audit access logs, notify | Open |
| R14 | Vulnerable dependency (image/torch stack) | 3 | 4 | 12 | pip-audit/Trivy alert | Locks + Renovate + weekly audit | Patch/replace, rotate secrets if exposed | Open |
| R15 | Feedback poisoning via corrections | 2 | 3 | 6 | Contradictory correction bursts | Quarantine, review, rate limit | Reject/ban, retrain from clean set | Open |
| R16 | Scope creep (recipes, nutrition, ordering) | 4 | 3 | 12 | New feature not in PRD | MoSCoW freeze; "Won't" list | Backlog it | Open |
| R17 | Solo-developer schedule slip | 4 | 3 | 12 | Two missed weekly goals | Buffer, cut order, small PRs | Re-plan, cut scope | Open |
| R18 | Optional real hardware unavailable/broken | 2 | 2 | 4 | Board doesn't arrive/work | Simulator covers all tests; hardware optional | Demo with simulator only | Open |
| R19 | Privacy: images from someone else's fridge (shared household) shown without consent context | 2 | 3 | 6 | User complaint | Household consent at join; visible "who can see this" note | Add per-item visibility control (future) | Open |
| R20 | Dataset source disappears/changes (esp. Roboflow community sets) | 3 | 3 | 9 | Link 404 | Store hashes, mirror where licence allows, cite paper sources | Use alternative source | Open |

## Top-5 focus
R01 (20), R02 (16), R03 (15), then R07/R13/R14/R16/R17 (12 each). Phase 0/1 work directly reduces R01, R02, R06, R13.
