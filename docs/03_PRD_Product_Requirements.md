# 03. Product Requirements Document (PRD): FridgeASSIST 2.0

## 1. Product summary
A mobile-first PWA with an optional fridge camera. Add items by photo (single item or a whole shelf), see a "use soon" dashboard, and get timely alerts. Every freshness statement carries honest confidence.

## 2. Personas

| Persona | Profile | Goals | Frustrations |
|---|---|---|---|
| **Neha, 30, working professional** | Buys weekly veg/fruit, forgets items | Know what to use first | Finds spoiled produce at the back |
| **The Sharma family (4)** | Shared fridge, multiple shoppers | One shared list, no duplicates | Buying what is already there |
| **Karan, 22, hostel/flat** | Small fridge, tight budget | Waste less money | No time to track |
| **Dev (you)** | Maintainer | Testable, secure system | Legacy tangle |

## 3. Goals and non-goals
**Goals:** low-friction inventory; date guidance from real data; visual spoilage signal with uncertainty; secure device path; privacy.
**Non-goals:** medical/food-safety judgments; recipes; nutrition; shopping/ordering; meat/dairy vision.

## 4. Features (MoSCoW)

| ID | Feature | MoSCoW | Release |
|---|---|---|---|
| F1 | Auth, households, invite members | Must | R1 |
| F2 | Manual add/edit/remove items with location, purchase date | Must | R1 |
| F3 | Shelf-life estimate from FoodKeeper mapping | Must | R1 |
| F4 | Photo scan (single item): identify + freshness + confidence | Must | R2 |
| F5 | Shelf photo scan (multi-item) → review and confirm list | Should | R2 |
| F6 | Alerts: expiring soon/expired/visual-spoiled (in-app + web push + email) | Must | R2 |
| F7 | Corrections and opt-in feedback | Should | R2 |
| F8 | Device enrollment and signed uploads (ESP32-CAM + simulator) | Should | R3 |
| F9 | Real stats (used vs discarded vs spoiled) | Should | R3 |
| F10 | Telegram channel, quiet hours | Could | R3 |
| F11 | Package date OCR (expiry printed on label) | Could | R4 |
| F12 | Optional gas/temperature sensor adapter | Could | R4 |
| F13 | Recipes, nutrition, grocery ordering | Won't | n/a |

## 5. Key flows

```mermaid
flowchart TD
  A[Open app] --> H[Home: Use soon list]
  H --> S[Scan]
  S --> C{Single item or shelf?}
  C -- single --> D[Detect+identify+freshness]
  C -- shelf --> E[Detect items] --> D
  D --> F{Confident?}
  F -- yes --> G[Proposed items with dates]
  F -- no --> Q[Not sure: confirm item/state manually]
  Q --> G
  G --> R[User reviews/edits] --> I[Add to inventory]
  I --> J[Alert engine schedules expiry checks]
  J --> N[Notification: use soon / spoiled looks]
```

## 6. Requirements summary
Photo analysis ≤ 0.8 s p95 (single) on CPU *(proposed)*; all statements carry confidence in words; alerts idempotent; accessibility AA; inventory works offline for viewing (service worker cache).

## 7. Metrics

| Metric | Definition | Target |
|---|---|---|
| Add-item time | Open → item added via scan | ≤ 30 s median |
| Correction rate | % scan proposals edited by user | Tracked; falling |
| Abstention rate | % "Not sure" | 10-20% |
| Alert precision | % alerts user marks "useful" | ≥ 80% |
| Waste events | discarded_spoiled / total consumed+discarded | Trend, per household |

## 8. Release criteria
R1: F1-F3, 0 S1/S2. R2: models meet PD §7 on frozen and field sets; alerts idempotent. R3: device path + stats; security suite green. R4 optional.

## 9. Open questions
Language localisation (English first; Hindi/Kannada later); Indian produce coverage (guava, jamun, curry leaves may be missing in datasets, so collect field data); default alert horizon (2 days).
