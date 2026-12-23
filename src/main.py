import os
import sys
import asyncio
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone, date, timedelta
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
import uvicorn

# Add project root to sys.path
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from src.predict import FreshnessPredictor
from src.notifications import NotificationManager
from src.db.session import init_db, SessionLocal
from src.db.models import Household, User, HouseholdMember, FoodItem
from src.services.device_gateway import DeviceGateway
from src.services.scan_service import ScanService
from src.services.image_service import ImageService
from src.services.auth_service import (
    DEFAULT_HOUSEHOLD_ID,
    DEFAULT_USER_ID,
    resolve_request_scope,
)
from src.ml.domain_types import ItemStatus
from src.ml.calibration import Calibrator
from src.ml.shelf_life_engine import ShelfLifeEngine
from src.ml.alert_engine import AlertEngine
from src.ml.shelf_detector import ShelfItemDetector
from src.ml.package_scanner import PackageScanner

from src.routers import auth as auth_router
from src.routers import scans as scans_router
from src.routers import packages as packages_router
from src.routers import iot as iot_router
from src.routers import inventory as inventory_router
from src.routers import alerts as alerts_router

# Global service instances
predictor: Optional[FreshnessPredictor] = None
notifier = NotificationManager()
device_gateway = DeviceGateway()
image_service = ImageService()
calibrator = Calibrator()
shelf_life_engine = ShelfLifeEngine()
alert_engine = AlertEngine()
shelf_detector = ShelfItemDetector()
package_scanner = PackageScanner()
scan_service = ScanService(
    image_service=image_service,
    calibrator=calibrator,
    shelf_life_engine=shelf_life_engine,
    alert_engine=alert_engine,
    shelf_detector=shelf_detector,
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, "..", "models", "best_model.pt")
PRODUCE_MODEL_PATH = os.path.join(BASE_DIR, "..", "models", "produce_best_model.pt")
PRODUCE_CLASSES_PATH = os.path.join(BASE_DIR, "..", "data", "manifests", "produce_50_classes.json")
STATIC_DIR = os.path.join(BASE_DIR, "static")
UPLOAD_DIR = os.path.join(BASE_DIR, "..", "data", "uploads")
os.makedirs(UPLOAD_DIR, exist_ok=True)


def seed_demo_data():
    """Ensure baseline household and user exist for demo and seamless operation."""
    init_db()
    db = SessionLocal()
    try:
        household = db.query(Household).filter(Household.id == DEFAULT_HOUSEHOLD_ID).first()
        if not household:
            household = Household(id=DEFAULT_HOUSEHOLD_ID, name="Demo Household", tz="UTC")
            db.add(household)
            db.flush()

        user = db.query(User).filter(User.id == DEFAULT_USER_ID).first()
        if not user:
            user = User(
                id=DEFAULT_USER_ID,
                email="demo@fridgeassist.local",
                password_hash="demo_not_for_production",
                display_name="Demo User",
                tz="UTC",
            )
            db.add(user)
            db.flush()

        membership = (
            db.query(HouseholdMember)
            .filter(
                HouseholdMember.household_id == DEFAULT_HOUSEHOLD_ID,
                HouseholdMember.user_id == DEFAULT_USER_ID,
            )
            .first()
        )
        if not membership:
            membership = HouseholdMember(
                household_id=DEFAULT_HOUSEHOLD_ID,
                user_id=DEFAULT_USER_ID,
                role="owner",
            )
            db.add(membership)

        db.commit()
    except Exception as e:
        db.rollback()
        print(f"[WARN] Error seeding demo data: {e}")
    finally:
        db.close()


# Auto-seed baseline demo household on module import
seed_demo_data()

# ============================================================================
# Autonomous Background Watchdog Service
# ============================================================================

watchdog_task: Optional[asyncio.Task] = None


def run_watchdog_now(db: Session) -> List[Dict[str, Any]]:
    """
    Autonomous Watchdog:
    1. Scans active inventory across all households.
    2. Updates status progression: ok -> expiring_soon -> expired.
    3. Runs alert rules (visual_spoiled, expiring_soon, expired) with idempotent persistence.
    4. Syncs with real-time in-app notification manager.
    """
    today = date.today()
    households = db.query(Household).all()
    results = []

    for hh in households:
        active_items = (
            db.query(FoodItem)
            .filter(
                FoodItem.household_id == hh.id,
                FoodItem.status.in_([
                    ItemStatus.OK.value,
                    ItemStatus.EXPIRING.value,
                    ItemStatus.VISUAL_SPOILED.value,
                ]),
            )
            .all()
        )

        for item in active_items:
            if item.expiry_date:
                if today > item.expiry_date and item.status != ItemStatus.EXPIRED.value:
                    item.status = ItemStatus.EXPIRED.value
                    item.updated_at = datetime.now(timezone.utc)
                elif (
                    today >= item.expiry_date - timedelta(days=hh.expiring_days or 2)
                    and item.status == ItemStatus.OK.value
                ):
                    item.status = ItemStatus.EXPIRING.value
                    item.updated_at = datetime.now(timezone.utc)

        db.commit()

        eval_res = alert_engine.evaluate_household(db, hh.id, today)
        for a in eval_res.get("alerts", []):
            notifier.add_alert(title=a.title, message=a.message, level=a.level)
        results.append({
            "household_id": hh.id,
            "household_name": hh.name,
            "new_alerts": eval_res.get("new_count", 0),
            "skipped_duplicates": eval_res.get("skipped_duplicates", 0),
            "active_items": len(active_items),
        })

    return results


async def periodic_watchdog_loop():
    while True:
        try:
            await asyncio.sleep(600)
            db = SessionLocal()
            try:
                run_watchdog_now(db)
            finally:
                db.close()
        except asyncio.CancelledError:
            break
        except Exception as e:
            print(f"[WATCHDOG] Periodic evaluation warning: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    global predictor, watchdog_task
    seed_demo_data()

    try:
        print(f"Loading PyTorch models from {MODEL_PATH} and {PRODUCE_MODEL_PATH}...")
        predictor = FreshnessPredictor(
            model_path=MODEL_PATH,
            produce_model_path=PRODUCE_MODEL_PATH,
            produce_classes_path=PRODUCE_CLASSES_PATH,
        )
        print("[SUCCESS] Produce & Freshness Perception Models loaded successfully!")
    except Exception as e:
        print(f"[ERROR] Failed to load models: {e}")
        print("Note: Ensure model checkpoints exist. Baseline fallback active.")

    db = SessionLocal()
    try:
        run_watchdog_now(db)
    except Exception as e:
        print(f"[WARN] Startup watchdog run: {e}")
    finally:
        db.close()

    watchdog_task = asyncio.create_task(periodic_watchdog_loop())

    yield

    if watchdog_task:
        watchdog_task.cancel()
    print("Shutting down FridgeASSIST Hub...")


app = FastAPI(title="FridgeASSIST Hub", lifespan=lifespan)

# Explicit CORS allow-list (FA-02: Disallow wildcard origins when credentials are true)
ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "CORS_ORIGINS",
        "http://localhost:3000,http://localhost:8000,http://127.0.0.1:3000,http://127.0.0.1:8000",
    ).split(",")
    if origin.strip() and origin.strip() != "*"
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Serve Static Files (Frontend UI assets only)
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


@app.get("/", response_class=HTMLResponse)
async def read_root():
    try:
        with open(os.path.join(STATIC_DIR, "index.html"), "r", encoding="utf-8") as f:
            return f.read()
    except FileNotFoundError:
        return "Backend is running. Please verify static/index.html exists."


@app.get("/api/status")
@app.get("/api/v1/health")
async def get_status():
    return {
        "status": "online",
        "app": "FridgeASSIST",
        "model_loaded": predictor is not None,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }


# Register modular API routers
app.include_router(auth_router.router)
app.include_router(scans_router.router)
app.include_router(packages_router.router)
app.include_router(iot_router.router)
app.include_router(inventory_router.router)
app.include_router(alerts_router.router)

if __name__ == "__main__":
    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=False)
