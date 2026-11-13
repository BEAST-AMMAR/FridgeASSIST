# 18. Remediation Backlog: every v1 issue → fix → proof (FridgeASSIST)

Severity per QAP Q4. "Evidence" refers to files in the uploaded v1 repo. **Phase** refers to the Roadmap. Each item is done only when its acceptance test exists and passes.

## A. Security

| ID | Sev | Issue and evidence | Root cause | Fix | Docs | Acceptance test | Phase |
|---|---|---|---|---|---|---|---|
| FA-01 | S1 | `src/main.py` mounts `/uploads` as a public static directory serving every uploaded fridge photo with no auth | Prototype convenience | Private object storage; short-lived signed URLs only; no static mount of user data | 14 T1 | `test_uploads_not_public` | P0 (quick-fix) → P1 |
| FA-02 | S1 | `CORSMiddleware(allow_origins=["*"], allow_credentials=True)` | Copy-pasted permissive default | Explicit origin allow-list; credentials only with a specific origin | 14 T2 | `test_cors_denies_wildcard_with_credentials` | P0/P1 |
| FA-03 | S1 | `/api/predict`, `/api/inventory`, `/api/iot/upload` and friends have no authentication or device verification | Prototype | JWT for user routes; separate HMAC-signed `/iot/v1/*` gateway for devices | 07, 14 T3/T4 | `test_all_user_routes_require_auth`, HMAC suite | P1/P3 |
| FA-04 | S2 | `data/inventory.json` IDs assigned as `len(list)+1`; concurrent writes race on the same file | No real datastore | PostgreSQL with UUID PKs, transactions, optimistic locking (`version`) | 09, 08 §3 | `test_no_id_reuse`, `test_concurrent_update_conflict` | P1 |
| FA-05 | S2 | `torch.load(...)` used directly on checkpoint files (torch 2.1.2 pinned); no source verification | Convenience loading | Serve ONNX only; if PyTorch load is ever needed, `weights_only=True`/safetensors; SHA-256-verified `ModelRegistry` | 14 T7 | `test_model_hash_mismatch_refused` | P1/P2a |
| FA-06 | S2 | `src/static/script.js` builds item rows with `innerHTML` from item names (no server-side sanitisation of names either) | Prototype UI | React with default escaping; ban `dangerouslySetInnerHTML`; CSP | 10, 14 T10 | Lint rule + ZAP + CSP test | P3 |
| FA-07 | S2 | Simulator (`scripts/simulate_iot.py`) posts arbitrary local files to the upload endpoint with no signing at all | No device identity model | Real device-identity spec (M8): enrollment, per-device secret, HMAC, replay/timestamp checks | 06 §7, 14 T4/T5 | HMAC tamper/replay/stale suite | P3 |
| FA-08 | S3 | No upload size/type/pixel limits on any endpoint | No validation layer | Shared image-intake pipeline (Security S4) applied to both user and device paths | 14 S4 | Upload abuse suite | P1 |
| FA-09 | S3 | No secrets/config hygiene review; SMTP-style notification stubs would need credentials with no guidance | Not considered | `.env.example`, gitleaks, encrypted device secrets, encrypted notification endpoints | 14 S6 | CI gitleaks; `test_secrets_encrypted_at_rest` | P1/P3 |

## B. Machine learning

| ID | Sev | Issue and evidence | Root cause | Fix | Docs | Acceptance test | Phase |
|---|---|---|---|---|---|---|---|
| FA-10 | S1 | `data/seed` has 10 images; `scripts/generate_synthetic_data.py` augments to 1,000; split is random over augmented copies → near-duplicate leakage between train/val/test; README's "92.3% accuracy" is computed on this leaked split | Tiny seed set + naive splitting | Real datasets (D1/D2), original-image-only splits, pHash dedup, group split, frozen test manifest; re-measure and publish honest numbers | 05 M4, 15 Part C, 17 | ML-fresh leakage-check CI job; `test_no_augmented_duplicate_across_splits` | P0/P2a |
| FA-11 | S2 | `cnn_model.py` FreshnessCNN has ≈26.2M parameters (the `fc1` layer alone ≈25.7M for a 4-block conv stack feeding a 512-unit dense layer on a 14×14 feature map) though the README states "2,889,154 parameters" and "~15 MB" | Miscounted/aspirational doc, never verified against `sum(p.numel())` | Pretrained compact backbone (EfficientNet-B0/MobileNetV3); `make print-model-summary` script that regenerates the README's parameter/size table automatically | 06 §2, 01 §3 | CI check: README table == script output | P2a |
| FA-12 | S2 | Item identification uses a stock ImageNet MobileNetV3; only apple/banana/orange labels are normalised, everything else surfaces a raw ImageNet class name (e.g. "Granny Smith") | No food-specific classifier | Dedicated produce classifier (D1-D4 in Dataset Plan) with an explicit `other/unknown` class; ImageNet labels never reach the user | 05 M3, 17 | `test_no_imagenet_label_leaks_to_ui` | P2a |
| FA-13 | S1 | `rotten_percent` is literally `softmax_prob * 100`, displayed as if it measured *how rotten* the item is | Conflates model confidence with a physical quantity | Calibrated `P(spoiled)` shown only as a confidence word (Sure/Likely/Guess/Not sure) in the main UI; raw calibrated probability shown only in an optional "Why?" detail, rounded to 5% | 05 M4, 10 | UT-copy tests; `E2E-copy` | P2a/P3 |
| FA-14 | S1 | No calibration; no abstention band; a single hard 0.8 threshold used for "rotten" alerts regardless of item type | Missing capability | Temperature scaling per item-group; asymmetric τ_high/τ_low tuned for spoiled-recall ≥ 0.95; `not_sure` band | 08 §2, 15 Part C | ML-fresh calibration report; ECE ≤ 0.05 | P2a |
| FA-15 | S2 | No shelf-life logic exists at all in v1 — "expiry" is not modeled | Feature absent | ShelfLifeEngine backed by USDA FoodKeeper (D6), conservative-minimum default | 05 M5, 09, 17 | UT-shelf-* suite | P2b |
| FA-16 | S3 | IoT alert logic (`src/notifications.py`) fires on a single frame crossing a probability threshold with no item identity, no dedupe, and no persistence beyond an in-memory list | No scheduler, no real alert model | AlertEngine with idempotent DB-backed alerts, item matching, quiet hours, multi-channel delivery with retries | 05 M7, 09 | `IT-alert-idempotent`, `IT-alert-quiet-hours` | P2b |
| FA-17 | S3 | `debug_torch.py`, `create_dummy_model.py`, `test_predictor_direct.py` at repo root generate throwaway/dummy weights used interchangeably with "real" model paths in docs | Scratch files elevated to load-bearing | Remove from root; real training pipeline in `training/`; `ModelRegistry` distinguishes dummy/dev models from released ones via explicit tags | 06 §6 | Repo layout check; `test_dummy_models_not_activatable_in_prod` | P0/P1 |

## C. Backend and engineering

| ID | Sev | Issue and evidence | Root cause | Fix | Docs | Acceptance test | Phase |
|---|---|---|---|---|---|---|---|
| FA-18 | S1 | Code imports `from src.models...` / `from src.dataset...` but the repo has no `src/models/` directory (flattened files like `models __init__.py` at root instead); `docker-compose.yml` runs a command referencing `api_server.py`, which does not exist anywhere in the repo | Repo reorganised without updating imports/compose | Clean package layout (`apps/api`, `packages/ml`); CI job that does a clean clone + `docker compose up` end to end | 06 §6, 07 §9 | CI clean-clone job | P0/P1 |
| FA-19 | S2 | `tests/test_hub.py` asserts the page title is "Smart Fridge Hub", but `src/static/index.html`'s title is "FridgeGuard Pro" — the test suite doesn't match the shipped app, and neither name matches the README's "FridgeASSIST" | Project renamed at least three times without updating all references | Pick one name ("FridgeASSIST"); grep-based consistency check in CI across README, HTML title, and package metadata | 01 §1 | `test_name_consistency` (CI) | P0 |
| FA-20 | S2 | No ownership/multi-user model at all: `inventory.json` is a single global list shared by every caller | Single-household prototype | `households`, `household_members`, household-scoped repositories, RLS | 09, 07 | IDOR/household-scope suite | P1 |
| FA-21 | S3 | No tests beyond a couple of smoke tests (`tests/test_hub.py`); no CI | Prototype | Full test pyramid + GitHub Actions per Test Plan | 15, 16 | CI green; coverage gates | P1 |
| FA-22 | S3 | No structured logging/metrics; errors surface as raw tracebacks in some routes | Missing | structlog, Prometheus, problem+json everywhere | 08, 14 S10 | `test_error_shape`; log redaction test | P1 |
| FA-23 | S3 | `requirements.txt` pins an old `torch==2.1.2` with no lockfile/hash pinning; other deps loosely specified | No lockfile discipline | `uv.lock` with hashes; Renovate | 06 | CI lock check; pip-audit | P1 |

## D. Data, privacy, documentation

| ID | Sev | Issue and evidence | Root cause | Fix | Docs | Acceptance test | Phase |
|---|---|---|---|---|---|---|---|
| FA-24 | S2 | No privacy features: images kept indefinitely, EXIF untouched, no export/delete | Not considered | PrivacyService, retention job, EXIF strip (shared image-intake pipeline) | 14 S9, 09 | IT-export/delete/retention | P1/P3 |
| FA-25 | S1 | `PROJECT_SUMMARY.md` states the project is "100% complete" and "production ready" while shipping no auth, a public uploads folder, and a leaked-split accuracy number | Aspirational documentation | Replace with a measured, versioned status; CI check that bans specific overclaim phrases in committed docs | 01, 16 | Docs claim check in CI (grep for banned phrases + "reproduce-metrics" check) | P0 |
| FA-26 | S3 | No dataset registry; v1's only "dataset" is 10 self-taken seed photos with unclear provenance | Ad hoc data handling | Dataset registry (D1-D7); field-set protocol; leakage-guarded splits | 17 | CI leakage check | P0 |
| FA-27 | S3 | Root clutter: `debug_torch.py`, `test_predictor_direct.py`, `verify_iot.py`, duplicate `train.py`/`utils.py`/`predict.py` at both repo root and `src/` with unclear which is authoritative | Iterative development, no cleanup | Single canonical package layout; delete duplicates; one `Makefile` entry point | 06 §6 | Repo layout check; no duplicate-module lint rule | P0 |

## Order of attack (first 10 working days)
1. FA-01, FA-02 (close the public exposure immediately if v1 is deployed anywhere) → 2. FA-18, FA-27 (fix the broken layout so a clean clone even runs) → 3. FA-25, FA-19 (make docs and naming truthful) → 4. FA-10, FA-26 (registry + honest baseline + field set v0) → 5. reproduce v1's real (non-leaked) accuracy as the true baseline → then Phase 1.

## Verification of closure
`docs/qa/remediation_status.csv` lists each ID, PR link, test id, and date closed. The release checklist (QAP Q8) requires every S1/S2 item closed before v1.0.
