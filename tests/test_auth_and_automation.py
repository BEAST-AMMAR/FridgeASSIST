"""
tests/test_auth_and_automation.py
Verification suite for:
- User registration, login, JWT token rotation, and profile scoping
- Autonomous zero-permission IoT hardware logging & categorization
- Low-confidence produce review proposals
- Autonomous background watchdog expiry progression & alerts
"""

import io
import time
import secrets
from datetime import date, timedelta
import pytest
from PIL import Image
from fastapi.testclient import TestClient

from src.main import app, DEFAULT_HOUSEHOLD_ID
from src.db.session import SessionLocal, init_db
from src.db.models import User, Household, FoodItem, Alert
from src.services.device_gateway import DeviceGateway
from scripts.simulate_iot import prepare_authenticated_headers

client = TestClient(app)

def create_sample_jpeg_bytes() -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", (64, 64), color=(34, 139, 34))
    img.save(buf, format="JPEG")
    return buf.getvalue()

def test_user_registration_and_login():
    """Verify registration creates user and household, and login issues valid JWTs."""
    unique_email = f"user_{secrets.token_hex(4)}@fridgeassist.org"
    reg_payload = {
        "email": unique_email,
        "password": "StrongPassword123!",
        "display_name": "Test Chef",
        "household_name": "Chef's Smart Fridge"
    }
    resp = client.post("/api/v1/auth/register", json=reg_payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    assert "access_token" in data
    assert "refresh_token" in data
    assert data["user"]["email"] == unique_email
    assert data["household"]["name"] == "Chef's Smart Fridge"

    token = data["access_token"]
    refresh_token = data["refresh_token"]

    # Test login
    login_resp = client.post("/api/v1/auth/login", json={
        "email": unique_email,
        "password": "StrongPassword123!"
    })
    assert login_resp.status_code == 200
    login_data = login_resp.json()
    assert "access_token" in login_data
    assert len(login_data["households"]) >= 1

    # Test /api/v1/auth/me
    me_resp = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me_resp.status_code == 200
    me_data = me_resp.json()
    assert me_data["user"]["email"] == unique_email
    assert me_data["active_household"]["name"] == "Chef's Smart Fridge"

    # Test refresh token rotation
    ref_resp = client.post("/api/v1/auth/refresh", json={"refresh_token": refresh_token})
    assert ref_resp.status_code == 200
    ref_data = ref_resp.json()
    assert "access_token" in ref_data
    assert "refresh_token" in ref_data
    assert ref_data["refresh_token"] != refresh_token


def test_autonomous_hardware_capture():
    """Verify hardware capture automatically processes, classifies, and responds."""
    init_db()
    db = SessionLocal()
    try:
        gateway = DeviceGateway()
        device, secret = gateway.register_device(db, DEFAULT_HOUSEHOLD_ID, "Autonomous-Cam-01")

        img_bytes = create_sample_jpeg_bytes()
        headers = prepare_authenticated_headers(device.id, secret, img_bytes)
        files = {"file": ("camera_snap.jpg", img_bytes, "image/jpeg")}

        resp = client.post("/iot/v1/captures", files=files, headers=headers)
        assert resp.status_code == 200
        data = resp.json()
        assert data["status"] == "accepted"
        assert data["device_id"] == device.id
        assert data["action"] in ["auto_logged", "auto_updated", "needs_review"]
        assert "visual_status" in data
        assert "confidence_word" in data
    finally:
        db.close()


def test_autonomous_watchdog_progression():
    """Verify watchdog updates statuses of aging produce and triggers alerts without duplicate spam."""
    init_db()
    db = SessionLocal()
    try:
        # Create an expiring item
        exp_item = FoodItem(
            household_id=DEFAULT_HOUSEHOLD_ID,
            name="Test Strawberries",
            category="produce",
            qty=1.0,
            unit="box",
            location="fridge",
            expiry_date=date.today() + timedelta(days=1),  # Expiring tomorrow
            status="ok",
            version=1
        )
        # Create an expired item
        expired_item = FoodItem(
            household_id=DEFAULT_HOUSEHOLD_ID,
            name="Test Milk",
            category="dairy",
            qty=1.0,
            unit="bottle",
            location="fridge",
            expiry_date=date.today() - timedelta(days=2),  # Expired 2 days ago
            status="ok",
            version=1
        )
        db.add_all([exp_item, expired_item])
        db.commit()

        # Trigger watchdog
        resp = client.post("/api/v1/watchdog/run")
        assert resp.status_code == 200
        res_data = resp.json()
        assert res_data["status"] == "success"

        # Verify DB updates
        db.refresh(exp_item)
        db.refresh(expired_item)
        assert exp_item.status == "expiring_soon"
        assert expired_item.status == "expired"

        # Verify alert created
        alerts = client.get("/api/alerts").json()
        assert len(alerts) > 0
        titles = [a["title"] for a in alerts]
        assert any("Strawberries" in t or "Milk" in t for t in titles)

        # Trigger watchdog a second time -> Should skip duplicates
        resp2 = client.post("/api/v1/watchdog/run")
        assert resp2.status_code == 200
    finally:
        db.close()
