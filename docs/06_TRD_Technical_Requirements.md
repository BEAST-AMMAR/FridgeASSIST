# 06. Technical Requirements Document (TRD): FridgeASSIST 2.0

## 1. Stack and reasons

| Layer | Choice | Why (and what it replaces) |
|---|---|---|
| Language/env | Python 3.12, `uv` + lockfile with hashes | v1 pinned torch 2.1.2 and had inconsistent layout |
| API | FastAPI + Pydantic v2 | Typed contracts, OpenAPI |
| DB | PostgreSQL 16 + SQLAlchemy 2 + Alembic | Replaces `inventory.json` (races, duplicate IDs, single-user) |
| Scheduler | APScheduler in-process + Postgres advisory lock (Arq + Redis if scaling) | Alerts need a real scheduler |
| Inference | ONNX Runtime CPU | No pickle risk; fast |
| Training | PyTorch 2.x + timm (classifiers), Ultralytics YOLO26 or RF-DETR (detector) | Transfer learning |
| Classifier backbone | EfficientNet-B0 / MobileNetV3-Large / ConvNeXt-tiny (benchmarked) | Pretrained backbones replace the 26M-parameter scratch CNN |
| Calibration | Temperature scaling + threshold tuning (+ optional conformal) | Honest probabilities, abstention |
| Notifications | `pywebpush` (VAPID), SMTP, Telegram Bot API | Real channels; v1 only stored alerts in a list |
| Front-end | React + Vite + TypeScript + Tailwind, TanStack Query, PWA | Replaces `innerHTML`-based vanilla JS |
| Storage | MinIO/S3-compatible or local volume | Private images, signed URLs |
| Observability | structlog, Prometheus client | NFR-O1 |
| CI/CD | GitHub Actions; ruff, mypy, pytest, hypothesis, schemathesis, Playwright, Locust, bandit, pip-audit, gitleaks, trivy | Test Plan |
| Device | ESP32-CAM (Arduino/ESP-IDF) reference firmware; HTTPS + HMAC | Replaces the random-image simulator |

Detector licence note: Ultralytics YOLO26 is AGPL-3.0; RF-DETR (Apache-2.0) is the swap (ADR-04).

## 2. Model specifications

| Model | Task | Input | Output | Training data | Format |
|---|---|---|---|---|---|
| I-Det | Shelf/fridge item detection | 640 px | boxes + coarse class | Roboflow fridge sets + own field boxes | ONNX |
| P-Cls | Produce item ID + freshness state (two heads, shared backbone) | 224-256 px crop | item probs (14 + other) and P(spoiled) | FVD + Sultana originals + sriramr (dedup) + field-train; pretrain on Fruits-360 | ONNX |
| Calib | Temperature + thresholds per group | logits | calibrated probs, label | Validation split | JSON params |
| Shelf | (no ML) | item + dates + location | expiry estimate | FoodKeeper | Python |

Model cards required (`docs/model_cards/`).

## 3. Training specification
* **Splits:** original images only, pHash dedup, group split; frozen test manifest; field set held out (Dataset Plan C3/C4).
* **Recipe:** linear probe → unfreeze last stages, layer-wise LR decay, label smoothing 0.05, AdamW + cosine schedule, mixed precision; augmentation: random resized crop, colour jitter (moderate: colour is a *signal* for ripeness/spoilage, so avoid extreme hue shifts), blur, JPEG, random background paste for robustness (studio → kitchen), CutMix optional.
* **Class imbalance:** weighted sampling; report per-class recall.
* **Multi-task loss:** CE(item) + BCE(state) with state weight tuned; evaluate each head separately.
* **Threshold tuning:** on validation; pick τ_high to hit spoiled-recall ≥ 0.95, τ_low for fresh precision ≥ 0.90; freeze; report on test/field once.
* **Export:** ONNX parity < 1e-3; int8/fp16 variants benchmarked.
* **Budget:** ≤ 2 GPU-hours per run; MLflow tracking.

## 4. Performance budget (proposed)

| Stage | CPU 8 vCPU |
|---|---|
| Upload/sanitise | ≤ 120 ms |
| Detection (shelf) | ≤ 400 ms |
| Per-crop classification | ≤ 60 ms each (batched) |
| Shelf-life + DB write | ≤ 50 ms |
| **Single item p95** | **≤ 0.8 s** |
| **Shelf photo (≤ 15 items) p95** | **≤ 3 s** |

## 5. Infrastructure

```
docker-compose.yml
  web (Caddy + PWA build)     api (FastAPI + ONNX)     scheduler (same image, role=scheduler)
  db (postgres:16)            minio                    mailhog (dev)      mlflow (dev)
```
Config via env; health `/health/live`, `/health/ready`; nightly `pg_dump` + object snapshot; restore drill before v1.0.

## 6. Repository layout

```
fridgeassist/
  apps/api/        (routers, services, repositories, schemas, scheduler)
  apps/web/        (React PWA)
  packages/ml/     (inference, calibration, shelf-life engine)
  training/        (dataset builders, train, eval, export)
  datasets/        (REGISTRY.md, manifests, scripts)
  reference/       (FoodKeeper import script + mapping YAML for aliases)
  firmware/esp32cam/ (reference firmware + README)
  simulator/       (device simulator for tests)
  docs/  tests/  deploy/  Makefile  pyproject.toml  uv.lock
```
(v1's flattened files such as `models __init__.py` and duplicate root/`src/` modules are deleted.)

## 7. Device technical spec (ESP32-CAM class)
* Capture: 1280×720 JPEG quality 10-12, flash off, auto-exposure; trigger on door-open (reed switch) with 5 s delay + on schedule (every 15 min) with jitter.
* Transport: HTTPS with server certificate pinning; signed request (FRD M8); retry with exponential back-off; time from NTP.
* Secrets: device secret in NVS flash; enable flash encryption/secure boot where the board supports it (documented as a hardening step).
* Optional sensors: BME680/688-class gas/temperature/humidity → heartbeat only (adapter interface; no spoilage claims from gas in v2).
* Power/latency: deep sleep between captures.

## 8. ADRs

| ADR | Decision | Reason |
|---|---|---|
| 01 | Produce-only vision | Datasets and safety limits |
| 02 | Pretrained backbone, two heads | Data-efficient, one forward pass |
| 03 | Asymmetric thresholds, "Not sure" band | Safety over convenience |
| 04 | Detector behind an interface (YOLO26 or RF-DETR) | AGPL vs Apache-2.0 |
| 05 | FoodKeeper as shelf-life source, conservative default | Authoritative, open data |
| 06 | Postgres over JSON file | Integrity, concurrency |
| 07 | HMAC-signed device requests | Machine identity without user login |
| 08 | ONNX only for serving | Security and speed |

## 9. Configuration (selected)

| Key | Default |
|---|---|
| `MAX_UPLOAD_MB` | 8 (device 1) |
| `TAU_SPOILED_HIGH` / `TAU_FRESH_LOW` | tuned, frozen in `calib.json` |
| `ALERT_EXPIRING_DAYS` | 2 |
| `QUIET_HOURS` | 22:00-07:00 |
| `DEVICE_TS_TOLERANCE_S` | 300 |
| `IMAGE_RETENTION_DAYS` | 90 |
