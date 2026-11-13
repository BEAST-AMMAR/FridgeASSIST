import os
import io
import time
import sys
import asyncio
from typing import List, Optional, Dict, Any, Tuple
from datetime import datetime, timezone, date, timedelta
from contextlib import asynccontextmanager

from fastapi import FastAPI, File, UploadFile, HTTPException, Form, Header, Depends, status, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy.orm import Session
import uvicorn
import shutil
import jwt

# Add project root to sys.path
sys.path.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))

from src.predict import FreshnessPredictor
from src.notifications import NotificationManager
from src.db.session import get_db, init_db, SessionLocal
from src.db.models import Household, User, HouseholdMember, FoodItem, Alert
from src.services.device_gateway import DeviceGateway
from src.services.scan_service import ScanService
from src.services.image_service import ImageService
from src.services.auth_service import (
    hash_password, verify_password, create_access_token,
    create_refresh_token, rotate_refresh_token, JWT_SECRET_KEY, JWT_ALGORITHM
)
from src.repositories.household_repository import create_household, is_household_member, get_user_households
from src.repositories.item_repository import ItemRepository
from src.ml.domain_types import ItemStatus, FreshLabel
from src.ml.calibration import Calibrator
from src.ml.shelf_life_engine import ShelfLifeEngine
from src.ml.alert_engine import AlertEngine
from src.ml.shelf_detector import ShelfItemDetector
from src.ml.package_scanner import PackageScanner

# Global instances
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
    shelf_detector=shelf_detector
)

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODEL_PATH = os.path.join(BASE_DIR, '..', 'models', 'best_model.pt')
PRODUCE_MODEL_PATH = os.path.join(BASE_DIR, '..', 'models', 'produce_best_model.pt')
PRODUCE_CLASSES_PATH = os.path.join(BASE_DIR, '..', 'data', 'manifests', 'produce_50_classes.json')
STATIC_DIR = os.path.join(BASE_DIR, 'static')
UPLOAD_DIR = os.path.join(BASE_DIR, '..', 'data', 'uploads')
os.makedirs(UPLOAD_DIR, exist_ok=True)

DEFAULT_HOUSEHOLD_ID = "demo-household"
DEFAULT_USER_ID = "demo-user"

def seed_demo_data():
    """Ensure baseline household and user exist for demo and seamless operation."""
    init_db()
    db = SessionLocal()
    try:
        household = db.query(Household).filter(Household.id == DEFAULT_HOUSEHOLD_ID).first()
        if not household:
            household = Household(
                id=DEFAULT_HOUSEHOLD_ID,
                name="Demo Household",
                tz="UTC"
            )
            db.add(household)
            db.flush()

        user = db.query(User).filter(User.id == DEFAULT_USER_ID).first()
        if not user:
            user = User(
                id=DEFAULT_USER_ID,
                email="demo@fridgeassist.local",
                password_hash="demo_not_for_production",
                display_name="Demo User",
                tz="UTC"
            )
            db.add(user)
            db.flush()

        membership = db.query(HouseholdMember).filter(
            HouseholdMember.household_id == DEFAULT_HOUSEHOLD_ID,
            HouseholdMember.user_id == DEFAULT_USER_ID
        ).first()
        if not membership:
            membership = HouseholdMember(
                household_id=DEFAULT_HOUSEHOLD_ID,
                user_id=DEFAULT_USER_ID,
                role="owner"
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
        active_items = db.query(FoodItem).filter(
            FoodItem.household_id == hh.id,
            FoodItem.status.in_([
                ItemStatus.OK.value,
                ItemStatus.EXPIRING.value,
                ItemStatus.VISUAL_SPOILED.value
            ])
        ).all()

        for item in active_items:
            if item.expiry_date:
                if today > item.expiry_date and item.status != ItemStatus.EXPIRED.value:
                    item.status = ItemStatus.EXPIRED.value
                    item.updated_at = datetime.now(timezone.utc)
                elif today >= item.expiry_date - timedelta(days=hh.expiring_days or 2) and item.status == ItemStatus.OK.value:
                    item.status = ItemStatus.EXPIRING.value
                    item.updated_at = datetime.now(timezone.utc)

        db.commit()

        eval_res = alert_engine.evaluate_household(db, hh.id, today)
        for a in eval_res.get("alerts", []):
            notifier.add_alert(
                title=a.title,
                message=a.message,
                level=a.level
            )
        results.append({
            "household_id": hh.id,
            "household_name": hh.name,
            "new_alerts": eval_res.get("new_count", 0),
            "skipped_duplicates": eval_res.get("skipped_duplicates", 0),
            "active_items": len(active_items)
        })

    return results

async def periodic_watchdog_loop():
    while True:
        try:
            await asyncio.sleep(600)  # Check every 10 minutes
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
    # 1. Initialize DB and seed demo household
    seed_demo_data()

    # 2. Initialize Models
    try:
        print(f"Loading PyTorch models from {MODEL_PATH} and {PRODUCE_MODEL_PATH}...")
        predictor = FreshnessPredictor(
            model_path=MODEL_PATH,
            produce_model_path=PRODUCE_MODEL_PATH,
            produce_classes_path=PRODUCE_CLASSES_PATH
        )
        print("[SUCCESS] Produce & Freshness Perception Models loaded successfully!")
    except Exception as e:
        print(f"[ERROR] Failed to load models: {e}")
        print("Note: Ensure model checkpoints exist. Baseline fallback active.")

    # 3. Initial Watchdog Run
    db = SessionLocal()
    try:
        run_watchdog_now(db)
    except Exception as e:
        print(f"[WARN] Startup watchdog run: {e}")
    finally:
        db.close()

    # 4. Launch Autonomous Watchdog Loop
    watchdog_task = asyncio.create_task(periodic_watchdog_loop())

    yield

    if watchdog_task:
        watchdog_task.cancel()
    print("Shutting down FridgeASSIST Hub...")


app = FastAPI(title="FridgeASSIST Hub", lifespan=lifespan)

# Explicit CORS allow-list (FA-02: Disallow wildcard origins when credentials are true)
ALLOWED_ORIGINS = [
    "http://localhost:3000",
    "http://localhost:8000",
    "http://127.0.0.1:3000",
    "http://127.0.0.1:8000",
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


# ============================================================================
# Core API & Status Endpoints
# ============================================================================

@app.get("/api/status")
async def get_status():
    return {
        "status": "online",
        "app": "FridgeASSIST",
        "model_loaded": predictor is not None,
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

@app.post("/api/predict")
async def predict_image(file: UploadFile = File(...)):
    """Standard prediction endpoint for single image upload."""
    if predictor is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="File provided is not an image.")

    try:
        content = await file.read()
        file_location = os.path.join(UPLOAD_DIR, f"temp_{int(time.time())}_{file.filename}")
        with open(file_location, "wb") as buffer:
            buffer.write(content)

        result = predictor.predict_single(file_location)

        return {
            "prediction": result['prediction'],
            "confidence": result['confidence'],
            "recommendation": result['recommendation'],
            "detected_object": result['detected_object'],
            "rotten_percent": result['rotten_percent'],
            "image_path": f"/uploads/{os.path.basename(file_location)}"
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}


# ============================================================================
# User Authentication & Multi-Tenant Household Management
# ============================================================================

class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: str
    household_name: Optional[str] = None

class LoginRequest(BaseModel):
    email: str
    password: str

class RefreshRequest(BaseModel):
    refresh_token: str

class HouseholdCreateRequest(BaseModel):
    name: str
    tz: Optional[str] = "UTC"

def resolve_request_scope(
    authorization: Optional[str] = None,
    x_household_id: Optional[str] = None,
    db: Session = None
) -> Tuple[str, str]:
    """Resolves authenticated user_id and active household_id with fallback to demo."""
    user_id = DEFAULT_USER_ID
    household_id = x_household_id or DEFAULT_HOUSEHOLD_ID

    if authorization and authorization.startswith("Bearer "):
        token = authorization.split(" ")[1]
        try:
            payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
            uid = payload.get("sub")
            if uid and db:
                user = db.query(User).filter(User.id == uid, User.deleted_at.is_(None)).first()
                if user:
                    user_id = user.id
                    if x_household_id and is_household_member(db, x_household_id, user.id):
                        household_id = x_household_id
                    else:
                        memberships = db.query(HouseholdMember).filter(HouseholdMember.user_id == user.id).all()
                        if memberships:
                            household_id = memberships[0].household_id
        except Exception:
            pass

    return user_id, household_id

@app.post("/api/v1/auth/register")
async def register_user(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Registers a new user account, initializes their default household, and returns JWT tokens."""
    existing = db.query(User).filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None)).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    hashed_pw = hash_password(payload.password)
    user = User(
        email=payload.email.strip().lower(),
        password_hash=hashed_pw,
        display_name=payload.display_name.strip(),
        tz="UTC"
    )
    db.add(user)
    db.flush()

    hh_name = payload.household_name.strip() if payload.household_name else f"{payload.display_name}'s Kitchen"
    household = create_household(db, user, hh_name)

    access_token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    raw_refresh, _ = create_refresh_token(db, user.id)

    return {
        "status": "success",
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role
        },
        "household": {
            "id": household.id,
            "name": household.name
        }
    }

@app.post("/api/v1/auth/login")
async def login_user(payload: LoginRequest, db: Session = Depends(get_db)):
    """Authenticates user credentials and issues access & rotating refresh tokens."""
    user = db.query(User).filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None)).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    households = get_user_households(db, user.id)
    active_hh = households[0] if households else None

    access_token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    raw_refresh, _ = create_refresh_token(db, user.id)

    return {
        "status": "success",
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role
        },
        "household": {
            "id": active_hh.id,
            "name": active_hh.name
        } if active_hh else None,
        "households": [
            {"id": h.id, "name": h.name} for h in households
        ]
    }

@app.post("/api/v1/auth/refresh")
async def refresh_session(payload: RefreshRequest, db: Session = Depends(get_db)):
    """Rotates refresh token and generates fresh access token with replay protection."""
    new_access, new_refresh, _ = rotate_refresh_token(db, payload.refresh_token)
    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "bearer"
    }

@app.get("/api/v1/auth/me")
async def get_my_profile(
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db)
):
    """Retrieves current user profile and household list."""
    user_id, household_id = resolve_request_scope(authorization, x_household_id, db)
    user = db.query(User).filter(User.id == user_id).first()
    household = db.query(Household).filter(Household.id == household_id).first()
    households = get_user_households(db, user_id) if user else []

    return {
        "user": {
            "id": user.id if user else DEFAULT_USER_ID,
            "email": user.email if user else "demo@fridgeassist.local",
            "display_name": user.display_name if user else "Demo User"
        },
        "active_household": {
            "id": household.id if household else DEFAULT_HOUSEHOLD_ID,
            "name": household.name if household else "Demo Household"
        },
        "households": [
            {"id": h.id, "name": h.name} for h in households
        ]
    }

@app.get("/api/v1/households")
async def list_households(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """Lists households for current authenticated user."""
    user_id, _ = resolve_request_scope(authorization, None, db)
    households = get_user_households(db, user_id)
    return [
        {"id": h.id, "name": h.name, "created_at": h.created_at.isoformat() if h.created_at else None}
        for h in households
    ]

@app.post("/api/v1/households")
async def create_new_household(
    payload: HouseholdCreateRequest,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    """Creates a new household/fridge for the user."""
    user_id, _ = resolve_request_scope(authorization, None, db)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User required to create a household.")
    hh = create_household(db, user, payload.name, payload.tz or "UTC")
    return {"id": hh.id, "name": hh.name}

@app.get("/api/v1/proposals/pending")
async def get_pending_proposals(
    household_id: str = DEFAULT_HOUSEHOLD_ID,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db)
):
    """Retrieves items detected by IoT hardware camera that need user review/confirmation."""
    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)
    return scan_service.get_pending_proposals_for_household(effective_hh)

@app.post("/api/v1/watchdog/run")
async def trigger_watchdog(db: Session = Depends(get_db)):
    """Manually triggers the autonomous watchdog to evaluate expiration & spoilage alerts."""
    summary = run_watchdog_now(db)
    return {"status": "success", "executed_at": datetime.now(timezone.utc).isoformat(), "summary": summary}


# ============================================================================
# P3.1: Cryptographic IoT Device Gateway (/iot/v1)
# ============================================================================

@app.post("/iot/v1/captures")
async def iot_capture(
    request: Request,
    file: UploadFile = File(...),
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
    x_nonce: Optional[str] = Header(None, alias="X-Nonce"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    db: Session = Depends(get_db)
):
    """
    Authenticated IoT Camera Capture Endpoint.
    Enforces HMAC-SHA256 signature, 300s timestamp window, and nonce replay prevention.
    """
    payload_bytes = await file.read()

    # 1. Cryptographic Authentication
    device = device_gateway.verify_request(
        db=db,
        device_id=x_device_id,
        timestamp_str=x_timestamp,
        nonce=x_nonce,
        signature=x_signature,
        payload_bytes=payload_bytes
    )

    # 2. Automated Ingestion & Autonomous Decision Logic
    process_result = scan_service.auto_process_capture(
        db=db,
        household_id=device.household_id,
        image_bytes=payload_bytes,
        filename=file.filename or "capture.jpg",
        predictor=predictor,
        device_name=device.name
    )

    visual_status = process_result.get("visual_status") or "looks_fresh"
    confidence_word = process_result.get("confidence_word") or "likely"
    confidence = float(process_result.get("confidence") or 0.85)

    # Mirror in-memory notifier for UI
    if process_result.get("action") == "auto_logged" and visual_status == "looks_spoiled":
        notifier.add_alert(
            title=f"Device {device.name} Spoilage Alert",
            message=f"Camera detected {process_result.get('item_name')} that looks visually spoiled ({confidence_word} confidence).",
            level="danger"
        )
    elif process_result.get("action") == "needs_review":
        notifier.add_alert(
            title=f"Device {device.name}: Review Needed",
            message=f"New produce detected on shelf with low confidence. Tap dashboard to confirm.",
            level="warning"
        )

    return {
        "status": "accepted",
        "device_id": device.id,
        "image_id": process_result.get("image_id"),
        "action": process_result.get("action"),
        "auto_logged": process_result.get("auto_logged", False),
        "visual_status": visual_status,
        "confidence": confidence,
        "confidence_word": confidence_word,
        "item_name": process_result.get("item_name"),
        "recommendation": process_result.get("notes") or "Visual indicator only. Always inspect before use.",
        "result": process_result
    }

@app.post("/iot/v1/heartbeat")
async def iot_heartbeat(
    request: Request,
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
    x_nonce: Optional[str] = Header(None, alias="X-Nonce"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    db: Session = Depends(get_db)
):
    """Authenticated Heartbeat endpoint for IoT devices."""
    body_bytes = await request.body()
    device = device_gateway.verify_request(
        db=db,
        device_id=x_device_id,
        timestamp_str=x_timestamp,
        nonce=x_nonce,
        signature=x_signature,
        payload_bytes=body_bytes
    )
    return {
        "status": "ok",
        "device_id": device.id,
        "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None
    }

@app.post("/api/v1/devices")
async def register_device(
    household_id: str = Form(DEFAULT_HOUSEHOLD_ID),
    name: str = Form(...),
    db: Session = Depends(get_db)
):
    """Registers a new IoT camera for a household and returns pre-shared secret."""
    device, secret = device_gateway.register_device(db, household_id, name)
    return {
        "id": device.id,
        "household_id": device.household_id,
        "name": device.name,
        "secret": secret,
        "active": device.active
    }


# ============================================================================
# P3.3: Two-Step Scan & Confirm Endpoints (/api/v1/scans)
# ============================================================================

class ConfirmScanPayload(BaseModel):
    household_id: str = DEFAULT_HOUSEHOLD_ID
    items: List[Dict[str, Any]]

@app.post("/api/v1/scans")
async def create_scan_proposal(
    file: UploadFile = File(...),
    household_id: str = Form(DEFAULT_HOUSEHOLD_ID),
    produce_hint: Optional[str] = Form(None),
    mode: str = Form("auto"),
    db: Session = Depends(get_db)
):
    """
    Step 1 of Two-Step Scan Flow.
    Ingests photo, sanitizes, runs calibrated perception and FoodKeeper shelf-life estimation.
    Supports single produce item or multi-item shelf detection.
    Returns ephemeral proposals for user review and editing.
    """
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file is not an image.")

    content = await file.read()
    proposal = scan_service.create_scan_proposal(
        db=db,
        household_id=household_id,
        user_id=DEFAULT_USER_ID,
        image_bytes=content,
        filename=file.filename or "scan.jpg",
        produce_hint=produce_hint,
        predictor=predictor,
        mode=mode
    )
    return proposal

@app.post("/api/v1/scans/{scan_id}/confirm")
async def confirm_scan(
    scan_id: str,
    payload: ConfirmScanPayload,
    db: Session = Depends(get_db)
):
    """
    Step 2 of Two-Step Scan Flow.
    User reviews/edits proposals and submits confirmation.
    Transactionally commits food items to inventory and emits audit events.
    """
    committed_items = scan_service.confirm_scan(
        db=db,
        household_id=payload.household_id,
        user_id=DEFAULT_USER_ID,
        scan_id=scan_id,
        confirmed_items=payload.items
    )
    return {
        "status": "confirmed",
        "item_count": len(committed_items),
        "items": [
            {
                "id": it.id,
                "name": it.name,
                "location": it.location,
                "quantity": it.qty,
                "status": it.status,
                "expiration_date": it.expiry_date.isoformat() if it.expiry_date else None
            }
            for it in committed_items
        ]
    }


# ============================================================================
# Priority 4: Packaged Goods, Barcode Lookup & Expiry Date OCR
# ============================================================================

class AddPackageItemPayload(BaseModel):
    household_id: str = DEFAULT_HOUSEHOLD_ID
    name: str
    brand: Optional[str] = None
    category: Optional[str] = "packaged_goods"
    location: str = "fridge"
    quantity: float = 1.0
    unit: str = "item"
    barcode: Optional[str] = None
    expiration_date: Optional[str] = None
    expiry_source: str = "package_label"
    foodkeeper_category: Optional[str] = None

@app.post("/api/v1/packages/scan-barcode")
async def scan_package_barcode(file: UploadFile = File(...)):
    """
    Decodes UPC/EAN barcode from uploaded image and retrieves metadata from
    Open Food Facts (with local offline fallback catalog).
    """
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file is not an image.")
    content = await file.read()
    barcode_res = package_scanner.scan_barcode_from_image(content)
    if not barcode_res.get("found"):
        return {
            "found": False,
            "message": "No barcode detected. Ensure barcode is clear and well-lit, or enter manually."
        }

    barcode = barcode_res["barcode"]
    product_res = package_scanner.lookup_product(barcode)
    return {
        "found": True,
        "barcode": barcode,
        "format": barcode_res.get("type"),
        "product": product_res
    }

@app.post("/api/v1/packages/scan-expiry-ocr")
async def scan_package_expiry_ocr(file: UploadFile = File(...)):
    """
    Extracts printed expiration date from food packaging label using OCR and regex heuristics.
    """
    if not file.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file is not an image.")
    content = await file.read()
    ocr_res = package_scanner.extract_expiry_date(content)
    return ocr_res

@app.post("/api/v1/packages/add")
async def add_packaged_item(
    payload: AddPackageItemPayload,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db)
):
    """
    Commits a packaged grocery item to the inventory with verified barcode and expiration date.
    Calculates initial status (ok, expiring_soon, expired) based on expiry date.
    """
    user_id, household_id = resolve_request_scope(authorization, x_household_id or payload.household_id, db)

    parsed_expiry: Optional[date] = None
    if payload.expiration_date:
        try:
            parsed_expiry = date.fromisoformat(payload.expiration_date[:10])
        except Exception:
            try:
                dt = datetime.strptime(payload.expiration_date[:10], "%Y-%m-%d")
                parsed_expiry = dt.date()
            except Exception:
                pass

    if not parsed_expiry:
        shelf_days = shelf_life_engine.estimate_shelf_life(
            payload.foodkeeper_category or payload.name,
            payload.location
        )
        parsed_expiry = date.today() + timedelta(days=shelf_days)
        payload.expiry_source = "foodkeeper"

    today = date.today()
    days_left = (parsed_expiry - today).days
    if days_left < 0:
        item_status = "expired"
    elif days_left <= 2:
        item_status = "expiring_soon"
    else:
        item_status = "ok"

    display_name = payload.name
    if payload.brand and payload.brand.lower() not in display_name.lower():
        display_name = f"{payload.brand} {payload.name}"

    repo = ItemRepository(db)
    created = repo.create_item(
        household_id=household_id,
        name=display_name,
        category=payload.category or "packaged_goods",
        quantity=payload.quantity,
        unit=payload.unit,
        location=payload.location,
        expiration_date=parsed_expiry,
        expiry_source=payload.expiry_source,
        reference_id=payload.barcode,
        status=item_status,
        confidence=1.0 if payload.expiry_source == "package_label" else 0.85,
        actor_user_id=user_id
    )

    if item_status in ["expired", "expiring_soon"]:
        alert_level = "danger" if item_status == "expired" else "warning"
        msg = f"{display_name} expires in {days_left} days." if days_left >= 0 else f"{display_name} expired {abs(days_left)} days ago!"
        notifier.add_alert(
            title=f"Packaged Item {item_status.replace('_', ' ').title()}",
            message=msg,
            level=alert_level
        )

    return {
        "status": "success",
        "item": {
            "id": created.id,
            "household_id": created.household_id,
            "name": created.name,
            "category": created.category,
            "quantity": created.qty,
            "unit": created.unit,
            "location": created.location,
            "expiration_date": created.expiry_date.isoformat() if created.expiry_date else None,
            "expiry_source": created.expiry_source,
            "reference_id": created.reference_id,
            "status": created.status
        }
    }


# ============================================================================
# Inventory & Alerts Management Endpoints
# ============================================================================

@app.get("/api/inventory")
async def get_inventory(
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    household_id: Optional[str] = None,
    db: Session = Depends(get_db)
):
    """Fetches household inventory with full shelf-life metadata and backward compatibility."""
    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    db_items = db.query(FoodItem).filter(
        FoodItem.household_id == effective_hh
    ).order_by(FoodItem.created_at.desc()).all()

    today = date.today()
    result = []
    for it in db_items:
        days_left = None
        if it.expiry_date:
            days_left = (it.expiry_date - today).days

        result.append({
            "id": it.id,
            "name": it.name,
            "status": "Rotten" if it.status == "visual_spoiled" else ("Expiring" if it.status == "expiring_soon" else "Fresh"),
            "raw_status": it.status,
            "confidence": it.confidence or 0.95,
            "location": it.location,
            "quantity": it.qty,
            "unit": it.unit,
            "expiration_date": it.expiry_date.isoformat() if it.expiry_date else None,
            "days_left": days_left,
            "notes": getattr(it, "notes", None) or f"{it.category} stored in {it.location}",
            "added_at": it.created_at.isoformat() if it.created_at else None,
            "image": it.image_url or (f"/images/{it.image_id}" if hasattr(it, "image_id") and it.image_id else None)
        })

    if result:
        return result
    return notifier.get_inventory()

@app.post("/api/inventory/add")
async def add_to_inventory(
    name: str = Form(...),
    status: str = Form(...),
    confidence: float = Form(1.0),
    image_url: str = Form(None),
    household_id: str = Form(DEFAULT_HOUSEHOLD_ID),
    db: Session = Depends(get_db)
):
    """Add item to inventory manually."""
    # Persist in memory notifier for legacy tests
    item = notifier.add_item(name, confidence, status, image_url)

    # Persist in database
    try:
        from src.repositories.item_repository import ItemRepository
        repo = ItemRepository(db)
        repo.create_item(
            household_id=household_id,
            name=name,
            location="fridge",
            quantity=1.0,
            unit="item",
            status=status.lower(),
            expiration_date=date.today()
        )
    except Exception as e:
        print(f"[WARN] Error saving to db: {e}")

    return item

@app.delete("/api/inventory/{item_id}")
async def delete_item(
    item_id: str,
    household_id: str = DEFAULT_HOUSEHOLD_ID,
    db: Session = Depends(get_db)
):
    """Soft deletes or removes inventory item."""
    # Try database delete
    try:
        from src.repositories.item_repository import ItemRepository
        repo = ItemRepository(db)
        repo.delete_item(household_id=household_id, item_id=item_id)
    except Exception:
        pass

    # Try legacy integer delete
    try:
        notifier.remove_item(int(item_id))
    except (ValueError, TypeError):
        pass

    return {"status": "deleted"}

@app.get("/api/alerts")
async def get_alerts(
    household_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db)
):
    """Fetches active alerts from DB and notification manager scoped to household."""
    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    db_alerts = db.query(Alert).filter(
        Alert.household_id == effective_hh,
        Alert.ack_at == None
    ).order_by(Alert.created_at.desc()).limit(20).all()

    if db_alerts:
        return [
            {
                "id": a.id,
                "title": a.title,
                "message": a.message,
                "level": a.level,
                "timestamp": a.created_at.isoformat() if a.created_at else None
            }
            for a in db_alerts
        ]

    return notifier.get_alerts()

@app.post("/api/alerts/{alert_id}/ack")
async def acknowledge_single_alert(alert_id: str, db: Session = Depends(get_db)):
    """Acknowledges an individual alert."""
    alert = db.query(Alert).filter(Alert.id == alert_id).first()
    if alert:
        alert.ack_at = datetime.now(timezone.utc)
        db.commit()
    return {"status": "acknowledged", "alert_id": alert_id}

@app.post("/api/alerts/clear")
async def clear_alerts(
    household_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db)
):
    """Clears and dismisses all active alerts for the household."""
    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)
    notifier.clear_alerts()
    db.query(Alert).filter(
        Alert.household_id == effective_hh,
        Alert.ack_at == None
    ).update({"ack_at": datetime.now(timezone.utc)})
    db.commit()
    return {"status": "cleared"}


# ============================================================================
# Legacy IoT Endpoint (Maintained for backward test compatibility)
# ============================================================================

@app.post("/api/iot/upload")
async def legacy_iot_upload(file: UploadFile = File(...), device_id: str = Form("unknown")):
    """Legacy unauthenticated endpoint - preserved for backward test compatibility."""
    if predictor is None:
        return {"status": "error", "message": "Model not ready"}

    try:
        timestamp = int(time.time())
        filename = f"iot_{device_id}_{timestamp}.jpg"
        file_path = os.path.join(UPLOAD_DIR, filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        result = predictor.predict_single(file_path)
        is_rotten = result['prediction'].lower() == 'rotten'
        confidence = result['confidence']

        if is_rotten and confidence > 0.8:
            notifier.add_alert(
                "IoT Monitor Alert",
                f"Camera detected a Rotten item! Confidence: {confidence:.0%}. Check the fridge.",
                "danger"
            )

        return {
            "status": "processed",
            "prediction": result['prediction'],
            "confidence": confidence
        }
    except Exception as e:
        return {"status": "error", "message": str(e)}

if __name__ == "__main__":
    uvicorn.run("src.main:app", host="0.0.0.0", port=8000, reload=False)
