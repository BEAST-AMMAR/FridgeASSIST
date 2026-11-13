# FridgeASSIST 2.0 🥗

> **Bringing AI-Powered Smart Refrigerator Intelligence to Every Household**  
> *Transform any standard refrigerator into a food-waste reduction platform using your smartphone or an affordable $5 ESP32-CAM.*

[![Python](https://img.shields.io/badge/Python-3.10%20%7C%203.11%20%7C%203.12-blue?logo=python)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.109+-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PyTorch](https://img.shields.io/badge/PyTorch-2.1+-EE4C2C?logo=pytorch&logoColor=white)](https://pytorch.org/)
[![OpenCV](https://img.shields.io/badge/OpenCV-5.0+-5C3EE8?logo=opencv&logoColor=white)](https://opencv.org/)
[![Tests](https://img.shields.io/badge/Tests-56%2F56%20Passing-brightgreen?logo=pytest&logoColor=white)](tests/)
[![Security](https://img.shields.io/badge/Security-IDOR%20Safe%20%7C%20XSS%20Immune-blueviolet)](docs/14_Security_Plan.md)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

---

## 📖 Table of Contents
- [Vision & Problem Statement](#-vision--problem-statement)
- [Key Capabilities](#-key-capabilities)
- [System Architecture](#-system-architecture)
- [Project Directory Structure](#-project-directory-structure)
- [Installation & Quick Start](#-installation--quick-start)
- [Hardware Setup (ESP32-CAM)](#-hardware-setup-esp32-cam)
- [REST API Reference](#-rest-api-reference)
- [Security & Compliance](#-security--compliance)
- [Automated Test Suite](#-automated-test-suite)
- [Documentation Pack](#-documentation-pack)
- [Disclaimer](#-disclaimer)

---

## 🎯 Vision & Problem Statement

Modern smart refrigerators (such as Samsung's Bespoke AI line) feature interior cameras that identify groceries, monitor freshness, and alert owners before food rots. However, these appliances cost upwards of **$3,000–$4,000**, making smart food preservation inaccessible to most households. Consequently, the average family discards hundreds of dollars in spoiled produce and forgotten groceries each year.

**FridgeASSIST 2.0 democratizes this technology.** By combining modern computer vision, USDA FoodKeeper intelligence, barcode metadata lookups, and printed expiration date OCR, FridgeASSIST turns any existing household refrigerator into a proactive smart fridge using a smartphone or an inexpensive interior IoT camera.

---

## ✨ Key Capabilities

### 1. 🤖 Autonomous Zero-Permission Hardware Logging
- Ingests wide-angle periodic captures from interior fridge cameras.
- **High-Confidence Items**: Automatically classified, assigned shelf lives, and logged directly to inventory with zero human prompts.
- **Low-Confidence / Ambiguous Items**: Routed seamlessly to a **"Needs Review"** queue with 1-tap confirmation chips on the dashboard.

### 2. 📸 Multi-Item Shelf Detection (Wide-Angle Object Detector)
- Implements `ShelfItemDetector` using OpenCV color saliency, Canny edge detection, morphological clustering, and **Non-Maximum Suppression (NMS)**.
- Isolates and crops individual produce items from wide-angle shelf photos, evaluating each crop independently.

### 3. 🧠 Dual-Head Perception AI & Calibrated Freshness
- **Produce Classifier**: Fine-tuned MobileNetV3 identifying 50 distinct fruits, vegetables, and pantry staples.
- **Freshness & Decay Detector**: Binary classifier discerning visual decay (`LOOKS FRESH` vs `LOOKS SPOILED`).
- **Isotonic Calibration**: Employs probability calibration to output mathematically bounded confidence words (`SURE`, `LIKELY`, `NOT SURE`).

### 4. 🏷️ Packaged Goods Barcode Lookup & Printed Expiry OCR
- **Barcode Decoding**: Built on `pyzbar` with live product metadata retrieval via the **Open Food Facts API** (plus an offline fallback catalog).
- **Printed Expiry Date OCR**: Uses `easyocr` and heuristic regex parsers to read expiration date stamps (`DD/MM/YYYY`, `DD-Mon-YY`, `Month Year`, `ISO`) printed on milk jugs, yogurt tubs, and packaged groceries.

### 5. ⏳ USDA FoodKeeper Shelf-Life Intelligence
- Maps recognized produce and packaged categories against official **USDA FoodKeeper** storage data across `fridge`, `pantry`, and `freezer`.
- Computes calibrated expiration dates and predicts spoilage windows automatically.

### 6. ⏰ Background Watchdog & Proactive Mobile Alerts
- Autonomous background loop running inside the FastAPI lifespan.
- Automatically transitions items from `ok` $\to$ `expiring_soon` (within 2 days) $\to$ `expired`.
- Dispatches proactive browser push notifications with audio/haptic cues before items spoil.

### 7. 🔐 Multi-User Authentication & Household Management
- Multi-tenant architecture supporting household switching (*e.g. Home, Office, Vacation Home*).
- Secure password hashing (`bcrypt`), JWT token rotation, and strict IDOR access boundaries.

---

## 🏗️ System Architecture

```
                       [ Smartphone / Camera / ESP32-CAM ]
                                       │
                      (HMAC-SHA256 Authenticated /iot/v1)
                                       ▼
                       ┌───────────────────────────────┐
                       │   FastAPI Hub Application     │
                       └───────────────┬───────────────┘
                                       │
        ┌──────────────────────────────┼──────────────────────────────┐
        ▼                              ▼                              ▼
┌───────────────┐              ┌───────────────┐              ┌───────────────┐
│ Fresh Produce │              │  Shelf Scan   │              │Packaged Goods │
│  Perception   │              │   Detector    │              │ (pyzbar + OCR)│
└───────┬───────┘              └───────┬───────┘              └───────┬───────┘
        │                              │                              │
        │ [50-Class + Freshness]       │ [Contour + NMS Multi-Crop]   │ [Barcode + Label OCR]
        ▼                              ▼                              ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                       USDA FoodKeeper Engine & Rules                        │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
                                       ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│                 Item Repository & Transactional Event Audit                 │
└──────────────────────────────────────┬──────────────────────────────────────┘
                                       │
        ┌──────────────────────────────┴──────────────────────────────┐
        ▼                                                             ▼
┌───────────────┐                                             ┌───────────────┐
│ Background    │ ──(Auto status progression & alerts)──►     │ Web Dashboard │
│ Watchdog Loop │                                             │  & Mobile UI  │
└───────────────┘                                             └───────────────┘
```

---

## 📁 Project Directory Structure

```
FridgeASSIST/
├── docs/                        # Complete Phase 0–4 architecture & specs
│   ├── 00_INDEX.md              # Master documentation index
│   ├── 01_PD_Project_Document.md
│   ├── 07_SAD_Software_Architecture.md
│   ├── 08_TDD_Technical_Design.md
│   ├── 14_Security_Plan.md
│   ├── openapi.yaml             # Complete OpenAPI 3.0 specification
│   ├── PROJECT_LOG.md           # Granular engineering changelog (Entries 001–015)
│   └── schema.sql               # PostgreSQL / SQLite DDL schema
├── firmware/
│   └── esp32_cam/               # Production Arduino C++ firmware
│       ├── esp32_cam.ino        # Camera driver, WiFi, HMAC-SHA256 signing & deep sleep
│       └── README.md            # Hardware wiring & flashing guide
├── reference/
│   ├── aliases.yaml             # FoodKeeper item aliases
│   └── foodkeeper_normalized.json # Normalized USDA shelf-life database
├── scripts/
│   ├── prepare_datasets.py      # Reproducible dataset preparation pipeline
│   ├── simulate_iot.py          # HMAC-authenticated IoT camera simulator
│   └── organize_data.py         # Image preprocessing & validation
├── src/
│   ├── db/                      # SQLAlchemy models, sessions & migrations
│   │   ├── models.py            # Household, User, FoodItem, Alert, ItemEvent
│   │   └── session.py           # Database engine & connection management
│   ├── ml/                      # Machine learning, CV & business engines
│   │   ├── alert_engine.py      # Thresholds, deduplication & alert dispatch
│   │   ├── calibration.py       # Probability calibrator & temperature scaling
│   │   ├── domain_types.py      # Domain enums (ItemStatus, FreshLabel, FreshConfidence)
│   │   ├── package_scanner.py   # Barcode scanner & EasyOCR expiration parser
│   │   ├── shelf_detector.py    # Wide-angle multi-item shelf detector & NMS
│   │   └── shelf_life_engine.py # USDA FoodKeeper shelf-life prediction
│   ├── models/                  # PyTorch model architectures (MobileNetV3)
│   ├── repositories/            # Data access layer (IDOR-safe CRUD operations)
│   ├── services/                # Business logic (Auth, DeviceGateway, ScanService)
│   ├── static/                  # Production frontend UI assets (zero innerHTML XSS)
│   │   ├── index.html           # Single-page glassmorphic web dashboard
│   │   ├── script.js            # Reactive vanilla JS controller & push notifications
│   │   └── style.css            # Dark mode glassmorphism styles
│   └── main.py                  # FastAPI application entrypoint & lifespan watchdog
├── tests/                       # Automated pytest test suites (56 tests)
│   ├── test_auth_and_automation.py
│   ├── test_dataset_manifests.py
│   ├── test_hub.py
│   ├── test_phase0_compliance.py
│   ├── test_phase1_foundation.py
│   ├── test_phase2_engines.py
│   ├── test_phase3_product_and_device.py
│   ├── test_phase4_training_and_hardening.py
│   └── test_shelf_and_packages.py
├── .env.example                 # Example environment variables
├── .gitignore                   # Production git ignore specification
├── docker-compose.yml           # Docker deployment configuration
├── Dockerfile                   # Hardened multi-stage non-root container
├── QUICKSTART.md                # 5-minute setup guide
├── README.md                    # Primary documentation
└── requirements.txt             # Locked Python dependencies
```

---

## 🚀 Installation & Quick Start

### 1. Clone & Set Up Environment
```bash
git clone https://github.com/BEAST-AMMAR/FridgeASSIST.git
cd FridgeASSIST

# Create virtual environment
python -m venv .venv
source .venv/bin/activate  # On Windows: .\.venv\Scripts\activate

# Install dependencies
pip install --upgrade pip
pip install -r requirements.txt
```

### 2. Start the Server
```bash
python src/main.py
```
*Or double-click `run_server.bat` on Windows.*

Access the dashboard at: **`http://localhost:8000`**  
Access Swagger API Docs at: **`http://localhost:8000/docs`**

---

## 📷 Hardware Setup (ESP32-CAM)

You can build a wireless, battery-powered smart fridge camera for under **$5–$7**:

1. **Hardware**: AI-Thinker ESP32-CAM (OV2640 module) + FTDI programmer.
2. **Firmware**: Open [`firmware/esp32_cam/esp32_cam.ino`](firmware/esp32_cam/esp32_cam.ino) in Arduino IDE.
3. **Configure**: Update `WIFI_SSID`, `WIFI_PASS`, `SERVER_HOST`, and your pre-shared device secret.
4. **Security**: The firmware signs every photo using SHA-256 payload hashing and `mbedtls` HMAC-SHA256 request headers (`X-Signature`, `X-Timestamp`, `X-Nonce`), preventing tampering or replay attacks.

For detailed wiring schematics and flashing instructions, see [ESP32-CAM Guide](firmware/esp32_cam/README.md).

---

## 📡 REST API Reference

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/api/status` | System health check and model loading status |
| `POST` | `/api/v1/auth/register` | Register a new user account and kitchen |
| `POST` | `/api/v1/auth/login` | Authenticate user and receive JWT tokens |
| `POST` | `/api/v1/auth/refresh` | Rotate JWT access and refresh tokens |
| `GET` | `/api/v1/auth/me` | Fetch active user profile and memberships |
| `POST` | `/api/v1/scans` | Two-step scan ingestion (`mode=auto\|shelf\|single`) |
| `POST` | `/api/v1/scans/{id}/confirm` | Confirm & commit ephemeral proposals to inventory |
| `POST` | `/api/v1/packages/scan-barcode` | Decode UPC/EAN barcode & fetch Open Food Facts metadata |
| `POST` | `/api/v1/packages/scan-expiry-ocr` | Extract printed expiration date from packaging photo |
| `POST` | `/api/v1/packages/add` | Directly add packaged good with barcode and expiry date |
| `POST` | `/iot/v1/captures` | HMAC-SHA256 authenticated IoT camera capture ingestion |
| `POST` | `/iot/v1/heartbeat` | IoT device heartbeat & online status tracker |
| `GET` | `/api/inventory` | List tracked items with location & status filtering |
| `DELETE`| `/api/inventory/{id}` | Remove/consume an item from inventory |
| `GET` | `/api/alerts` | Get active household alerts and warnings |
| `POST` | `/api/alerts/clear` | Dismiss all active alerts for current household |
| `POST` | `/api/v1/watchdog/run` | Manually trigger the background expiration watchdog |

---

## 🔒 Security & Compliance

- **XSS Immunity (FA-06)**: Frontend code strictly avoids dynamic `innerHTML` interpolation, using safe DOM element instantiation throughout.
- **IDOR Protection (FA-04)**: All database queries enforce household tenancy boundaries (`household_id`). Users cannot view or modify items from other kitchens.
- **Replay Protection (FA-03)**: IoT endpoints enforce nonces, 300-second timestamp drift limits, and HMAC-SHA256 signatures.
- **Optimistic Concurrency**: `FoodItem` records maintain integer version counters to reject conflicting concurrent updates.
- **Data Privacy**: Stored camera images are sanitized, assigned UUIDs, and kept in private local storage; `/uploads/` is never mounted publicly.

---

## 🧪 Automated Test Suite

FridgeASSIST 2.0 includes a comprehensive test suite covering all compliance, machine learning, and API criteria:

```bash
pytest
```

**Results:**
```
tests/test_auth_and_automation.py ...                                    [ 5%]
tests/test_dataset_manifests.py ....                                     [12%]
tests/test_hub.py ...                                                    [17%]
tests/test_phase0_compliance.py .....                                    [26%]
tests/test_phase1_foundation.py ........                                 [41%]
tests/test_phase2_engines.py ........                                    [55%]
tests/test_phase3_product_and_device.py ........                         [69%]
tests/test_phase4_training_and_hardening.py .........                    [85%]
tests/test_shelf_and_packages.py ........                                [100%]

================== 56 passed, 5 warnings in 83.04s (0:01:23) ==================
```

---

## 📚 Documentation Pack

For deep-dive technical documentation, visit the [`docs/`](docs/) directory:
- [01. Project Document (PD)](docs/01_PD_Project_Document.md)
- [04. Software Requirements Specification (SRS)](docs/04_SRS_Software_Requirements_Specification.md)
- [07. Software Architecture Document (SAD)](docs/07_SAD_Software_Architecture.md)
- [08. Technical Design Document (TDD)](docs/08_TDD_Technical_Design.md)
- [14. Security & Threat Modeling Plan](docs/14_Security_Plan.md)
- [15. Verification & Test Plan](docs/15_Test_Plan.md)
- [OpenAPI Specification](docs/openapi.yaml)
- [Engineering Changelog](docs/PROJECT_LOG.md)

---

## ⚠️ Disclaimer

FridgeASSIST 2.0 provides **visual freshness indicators** and **storage date estimates** based on computer vision models and USDA reference data. It is **not** a food safety guarantee and does not detect microscopic bacterial contamination, odor, or biochemical pathogens. **Always inspect, smell, and follow official packaging guidelines before consuming any food item.**
