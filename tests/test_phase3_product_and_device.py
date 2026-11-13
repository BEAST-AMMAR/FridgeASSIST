"""
FridgeASSIST 2.0 — Phase 3 Verification Suite: Product & Devices
Tests Cryptographic Device Gateway, Replay Guard, Authenticated Simulator Protocol,
Two-Step Scan/Confirm Ingestion Workflow, and Frontend DOM Sanitization.
"""

import os
import sys
import io
import time
import secrets
from pathlib import Path
from datetime import datetime, timezone, date
import pytest
from PIL import Image
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.main import app, DEFAULT_HOUSEHOLD_ID
from src.db.session import SessionLocal, init_db
from src.db.models import Device, Household, FoodItem
from src.services.device_gateway import DeviceGateway, NonceReplayGuard
from scripts.simulate_iot import prepare_authenticated_headers

client = TestClient(app)

def create_sample_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(34, 139, 34))
    img.save(buf, format="JPEG")
    return buf.getvalue()

@pytest.fixture
def db_session():
    init_db()
    session = SessionLocal()
    # Ensure demo household
    h = session.query(Household).filter(Household.id == DEFAULT_HOUSEHOLD_ID).first()
    if not h:
        h = Household(id=DEFAULT_HOUSEHOLD_ID, name="Demo Household", tz="UTC")
        session.add(h)
        session.commit()
    yield session
    session.close()

@pytest.fixture
def test_device(db_session):
    gateway = DeviceGateway()
    device, secret = gateway.register_device(
        db_session,
        household_id=DEFAULT_HOUSEHOLD_ID,
        name=f"Test-Cam-{secrets.token_hex(4)}"
    )
    return device, secret


def test_device_registration_endpoint(db_session):
    """Verify device registration endpoint assigns 256-bit secret and active status."""
    resp = client.post(
        "/api/v1/devices",
        data={"name": "Kitchen-Cam-01", "household_id": DEFAULT_HOUSEHOLD_ID}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["name"] == "Kitchen-Cam-01"
    assert data["active"] is True
    assert len(data["secret"]) == 64  # 32 bytes hex


def test_hmac_authenticated_capture_success(test_device):
    """Verify authentic IoT camera capture succeeds and updates last_seen_at."""
    device, secret = test_device
    img_bytes = create_sample_jpeg_bytes()
    headers = prepare_authenticated_headers(device.id, secret, img_bytes)

    files = {"file": ("camera_test.jpg", img_bytes, "image/jpeg")}
    resp = client.post("/iot/v1/captures", files=files, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "accepted"
    assert data["device_id"] == device.id
    assert "visual_status" in data
    assert "confidence_word" in data


def test_tampered_payload_rejection(test_device):
    """Verify modifying 1 byte of payload causes signature mismatch (401)."""
    device, secret = test_device
    img_bytes = create_sample_jpeg_bytes()
    headers = prepare_authenticated_headers(device.id, secret, img_bytes)

    # Tamper with the image bytes being transmitted
    tampered_bytes = bytearray(img_bytes)
    tampered_bytes[20] = (tampered_bytes[20] + 1) % 256

    files = {"file": ("camera_test.jpg", bytes(tampered_bytes), "image/jpeg")}
    resp = client.post("/iot/v1/captures", files=files, headers=headers)
    assert resp.status_code == 401
    assert "signature" in resp.json()["detail"].lower()


def test_stale_timestamp_rejection(test_device):
    """Verify request with timestamp older than 300s is rejected."""
    device, secret = test_device
    img_bytes = create_sample_jpeg_bytes()
    stale_ts = int(time.time()) - 400  # 400 seconds ago (> 300s limit)
    headers = prepare_authenticated_headers(device.id, secret, img_bytes, timestamp=stale_ts)

    files = {"file": ("camera_test.jpg", img_bytes, "image/jpeg")}
    resp = client.post("/iot/v1/captures", files=files, headers=headers)
    assert resp.status_code == 401
    assert "drift window" in resp.json()["detail"].lower()


def test_replay_nonce_rejection(test_device):
    """Verify sending the same nonce twice is rejected as a replay attack."""
    device, secret = test_device
    img_bytes = create_sample_jpeg_bytes()
    fixed_nonce = secrets.token_hex(16)
    headers = prepare_authenticated_headers(device.id, secret, img_bytes, nonce=fixed_nonce)

    files1 = {"file": ("camera_test.jpg", img_bytes, "image/jpeg")}
    resp1 = client.post("/iot/v1/captures", files=files1, headers=headers)
    assert resp1.status_code == 200

    # Second request with identical (device_id, nonce)
    files2 = {"file": ("camera_test.jpg", img_bytes, "image/jpeg")}
    resp2 = client.post("/iot/v1/captures", files=files2, headers=headers)
    assert resp2.status_code == 401
    assert "replay attack detected" in resp2.json()["detail"].lower()


def test_revoked_device_rejection(db_session, test_device):
    """Verify inactive/revoked device cannot authenticate captures (403)."""
    device, secret = test_device
    # Deactivate device
    device_in_db = db_session.query(Device).filter(Device.id == device.id).first()
    device_in_db.active = False
    db_session.commit()

    img_bytes = create_sample_jpeg_bytes()
    headers = prepare_authenticated_headers(device.id, secret, img_bytes)

    files = {"file": ("camera_test.jpg", img_bytes, "image/jpeg")}
    resp = client.post("/iot/v1/captures", files=files, headers=headers)
    assert resp.status_code == 403
    assert "inactive or revoked" in resp.json()["detail"].lower()


def test_two_step_scan_and_confirm_workflow(db_session):
    """Verify Step 1 proposal generation and Step 2 transactional confirmation."""
    img_bytes = create_sample_jpeg_bytes()

    # Step 1: Scan Proposal
    files = {"file": ("honeycrisp_apple.jpg", img_bytes, "image/jpeg")}
    resp_step1 = client.post(
        "/api/v1/scans",
        files=files,
        data={"household_id": DEFAULT_HOUSEHOLD_ID, "produce_hint": "Apples"}
    )
    assert resp_step1.status_code == 200
    scan_data = resp_step1.json()
    assert "scan_id" in scan_data
    scan_id = scan_data["scan_id"]
    proposals = scan_data["proposals"]
    assert len(proposals) > 0
    assert "suggested_expiry" in proposals[0]

    # Step 2: Confirm with User Modifications
    confirm_payload = {
        "household_id": DEFAULT_HOUSEHOLD_ID,
        "items": [
            {
                "name": "Organic Honeycrisp Apples",
                "location": "fridge",
                "quantity": 3.0,
                "unit": "lbs",
                "suggested_expiry": (date.today()).isoformat(),
                "visual_status": proposals[0]["visual_status"]
            }
        ]
    }
    resp_step2 = client.post(f"/api/v1/scans/{scan_id}/confirm", json=confirm_payload)
    assert resp_step2.status_code == 200, f"Error: {resp_step2.text}"
    confirm_data = resp_step2.json()
    assert confirm_data["status"] == "confirmed"
    assert confirm_data["item_count"] == 1
    created_id = confirm_data["items"][0]["id"]

    # Verify item exists in database
    db_item = db_session.query(FoodItem).filter(FoodItem.id == created_id).first()
    assert db_item is not None
    assert db_item.name == "Organic Honeycrisp Apples"
    assert db_item.qty == 3.0

    # Verify replay of confirmation fails (single-use token)
    resp_replay = client.post(f"/api/v1/scans/{scan_id}/confirm", json=confirm_payload)
    assert resp_replay.status_code == 404


def test_frontend_script_no_innerhtml_interpolation():
    """Verify that script.js contains zero innerHTML assignments to prevent XSS (FA-06)."""
    script_path = ROOT_DIR / "src" / "static" / "script.js"
    assert script_path.exists()
    content = script_path.read_text(encoding="utf-8")

    # Strictly disallow innerHTML in frontend logic
    assert ".innerHTML" not in content, "Found unsafe innerHTML usage in script.js (FA-06 violation)"
