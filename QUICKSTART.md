# FridgeASSIST 2.0 — Quick Start Guide

Get up and running with FridgeASSIST 2.0 in under 5 minutes.

---

## ⚡ Prerequisites

- **Python**: 3.10, 3.11, or 3.12 (64-bit recommended)
- **Operating System**: Windows, Linux, or macOS
- **Hardware (Optional)**: AI-Thinker ESP32-CAM module or any smartphone with a camera

---

## 🚀 1. Installation

### Step 1: Clone Repository
```bash
git clone https://github.com/BEAST-AMMAR/FridgeASSIST.git
cd FridgeASSIST
```

### Step 2: Create & Activate Virtual Environment

**On Windows:**
```powershell
python -m venv .venv
.\.venv\Scripts\activate
```

**On Linux / macOS:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Step 3: Install Dependencies
```bash
pip install --upgrade pip
pip install -r requirements.txt
```

---

## 🏃 2. Launch the Application

### Start the FastAPI Hub & Web Interface
```bash
python src/main.py
```
*Or on Windows simply double-click `run_server.bat`.*

Open your web browser and navigate to:
👉 **`http://localhost:8000`**

- **Web Dashboard**: Interactive glassmorphic food-waste reduction control center.
- **Interactive API Docs (Swagger UI)**: `http://localhost:8000/docs`
- **Alternative API Docs (ReDoc)**: `http://localhost:8000/redoc`

---

## 🧪 3. Run Automated Tests

Execute the complete 56-test regression and compliance suite:
```bash
pytest
```
*Expected result:* **`56 passed` (100% green)**.

---

## 📸 4. How to Use

### A. Fresh Produce Scanning (Single Item & Wide-Angle Shelf)
1. Tap the **Camera Button** on the dashboard.
2. Select your mode:
   - **Single Produce**: Evaluates freshness (`LOOKS FRESH` vs `LOOKS SPOILED`) and predicts USDA FoodKeeper shelf life.
   - **Shelf Multi-Scan**: Automatically isolates multiple food items on your fridge shelf using saliency and contour clustering, presenting batch confirmation cards.
3. Review and tap **Confirm & Add**.

### B. Packaged Goods Scanning (Barcode & Expiry OCR)
1. In the scan modal, switch to **Packaged Goods**.
2. Tap **Scan Barcode** to read the UPC/EAN code; product name and category are auto-retrieved via the Open Food Facts API.
3. Tap **Scan Expiry OCR** to extract the printed "Best Before" date from the carton or container.
4. Tap **Add to Kitchen**.

### C. Hardware IoT Camera Ingestion
1. Flash your ESP32-CAM using the firmware in [`firmware/esp32_cam/`](firmware/esp32_cam/).
2. Or test camera ingestion immediately using the included simulator:
```bash
python scripts/simulate_iot.py
```
3. Watch the item appear live on your dashboard. High-confidence items log automatically without manual prompts; low-confidence items appear under **Needs Review**.

---

## 🐳 5. Docker Deployment

Run FridgeASSIST in a hardened, non-root production container:

```bash
docker compose up --build -d
```
Service will be available at `http://localhost:8000`.
