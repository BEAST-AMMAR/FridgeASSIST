# 07. Software Architecture Document (SAD): FridgeASSIST 2.0

## 1. Architectural drivers

| Driver | Consequence |
|---|---|
| Food-safety honesty | Vision output is an *indicator*; dates come from a separate engine; wording layer enforces rules |
| Machine identity for devices | Separate device gateway with HMAC auth, distinct from user auth |
| Timely, non-duplicated alerts | Scheduler with idempotent alert table |
| Solo maintainability | Modular monolith; one image, multiple roles (api, scheduler) |
| Privacy | Local inference; private storage; retention |

## 2. Context (C4 level 1)

```mermaid
flowchart LR
  U[Household members - PWA] -->|HTTPS| API[FridgeASSIST API]
  D[ESP32-CAM devices] -->|HTTPS + HMAC| GW[Device gateway]
  GW --> API
  API --> DB[(PostgreSQL)]
  API --> OBJ[(Object store)]
  API --> M[[ONNX models]]
  API --> REF[(FoodKeeper reference)]
  API -->|Web Push / SMTP / Telegram| N[Notification channels]
  Admin[Developer/Admin] --> ML[MLflow + Streamlit dev dashboard]
```

## 3. Container/component view

```mermaid
flowchart TB
  subgraph Client
    PWA[React PWA + service worker]
  end
  subgraph Server
    Caddy[Caddy: TLS, size limits]
    subgraph API[FastAPI app role=api]
      R[Routers: user API + device gateway]
      S[Services]
      Rep[Repositories: household-scoped]
      P[Perception: Detector, Classifier, Calibrator]
      SL[ShelfLifeEngine]
      Al[AlertEngine]
    end
    Sch[Scheduler role=scheduler]
    DB[(PostgreSQL)]
    OBJ[(MinIO)]
  end
  PWA --> Caddy --> R
  R --> S --> Rep --> DB
  S --> P
  S --> SL
  Sch --> Al --> Rep
  Al --> N[Channels]
  S --> OBJ
```

## 4. Components

| Component | Responsibility | Notes |
|---|---|---|
| Routers (user) | HTTP, auth dependency, validation | No business logic |
| DeviceGateway | HMAC verify, replay guard, rate limit, ingest | Machine identity; separate router `/iot/v1` |
| AuthService / HouseholdService | Sessions, membership, invites | Security S2, S3 |
| ImageService | Sanitise and store | Security S4 |
| ScanService | Orchestrate detect → identify → assess → propose | Returns proposals; user confirms |
| Detector / ProduceClassifier | ONNX inference | Interfaces for swapping |
| Calibrator | Temperature, thresholds, abstention | Versioned with model |
| ShelfLifeEngine | Reference match + date math | Pure and deterministic |
| InventoryService | CRUD + events + optimistic locking | Transactions |
| AlertEngine | Rules, dedupe, scheduling, delivery | Idempotent |
| NotificationService | Channels with retry | Web push, SMTP, Telegram |
| StatsService | Aggregates from events | No fabricated data |
| PrivacyService | Export, delete, retention | Scheduled |
| ModelRegistry | Load/verify/activate | Readiness gate |

## 5. Sequence: photo scan → inventory

```mermaid
sequenceDiagram
  participant U as User PWA
  participant R as Router
  participant Sc as ScanService
  participant I as ImageService
  participant P as Perception
  participant SL as ShelfLifeEngine
  participant DB as Postgres
  U->>R: POST /scans (image, household_id)
  R->>R: authn + membership check
  R->>Sc: scan(image)
  Sc->>I: sanitise + store
  Sc->>P: detect items
  loop each crop (batched)
    Sc->>P: identify + freshness (calibrated)
  end
  Sc->>SL: estimate expiry for each identified item
  Sc->>DB: save scan + proposals
  Sc-->>U: 201 proposals (items, state, confidence, dates)
  U->>R: POST /scans/{id}/confirm (edited list)
  R->>DB: create items, events, assessments (transaction)
  R-->>U: 201 items
```

## 6. Sequence: device capture → proposal

```mermaid
sequenceDiagram
  participant D as ESP32-CAM
  participant G as DeviceGateway
  participant Sc as ScanService
  participant DB as Postgres
  participant Al as AlertEngine
  D->>G: POST /iot/v1/captures + HMAC headers
  G->>G: verify device, time window, nonce, signature
  G->>Sc: ingest(image, device)
  Sc->>DB: store capture + assessments
  Sc->>Al: notify if spoiled-looking item matched/unmatched
  Al->>DB: insert alert (unique per item/rule/day)
  Al-->>D: (no callback; alert to users via channels)
  G-->>D: 202 Accepted
```

## 7. Deployment view
One host with compose: `caddy`, `api`, `scheduler` (same image, `ROLE=scheduler`), `db`, `minio`. Internal network for db/minio; non-root containers; read-only root FS with tmpfs. Scale path: more API replicas; single scheduler protected by advisory lock.

## 8. Quality tactics

| Attribute | Tactic |
|---|---|
| Safety | Wording/contract layer, asymmetric thresholds, produce-only, abstention |
| Security | Household scoping, HMAC for devices, ONNX only, private storage |
| Reliability | Idempotent alerts, transactions, optimistic locking, retries |
| Performance | ONNX, batching crops, downscale |
| Maintainability | Interfaces around models/channels, pure engines |
| Testability | Fake clock, fake channels, simulator |
| Observability | Metrics: scans, abstain rate, alert latency, device heartbeats |

## 9. Technical-debt map (v1 → v2)

| v1 | v2 |
|---|---|
| `inventory.json` + `NotificationManager` with `len+1` IDs | Postgres tables, UUIDs, events |
| Public `/uploads` static mount | Private storage, signed URLs |
| Unauthenticated `/api/*` and `/api/iot/upload` | JWT for users; HMAC gateway for devices |
| CORS `*` + credentials | Allow-list |
| `torch.load` pickle | ONNX |
| Flattened files + duplicate modules | Clean package layout |
| Simulator-only IoT | Firmware spec + simulator + tests |
| ImageNet MobileNetV3 item names | Produce classifier + manual/reference fallback |
