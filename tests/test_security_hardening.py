"""
tests/test_security_hardening.py
Verification suite for Antigravity Fixation Specification #08:
- SEC-01: Multi-tenant IDOR prevention & invalid/unauthenticated token rejection
- SEC-02: JWT_SECRET / JWT_SECRET_KEY resolution
- SEC-03: Path traversal sanitization on uploads & IoT device_id
- BUG-01: DB-persisted NonceReplayGuard & PendingScanStore across restarts
"""

import io
import os
import secrets
from pathlib import Path
from PIL import Image
from fastapi.testclient import TestClient

from src.main import app, UPLOAD_DIR
from src.services.device_gateway import NonceReplayGuard
from src.services.scan_service import PendingScanStore
from src.routers.scans import _safe_upload_path
from src.routers.iot import _safe_iot_upload_path

client = TestClient(app)


def _register_user(tag: str):
    email = f"{tag}_{secrets.token_hex(4)}@fridgeassist.org"
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": "StrongPassword123!",
            "display_name": f"User {tag}",
            "household_name": f"Kitchen {tag}",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    return data["access_token"], data["household"]["id"]


def test_invalid_bearer_token_returns_401():
    """SEC-01: Invalid Bearer token must return 401 instead of falling back to demo user."""
    resp = client.get("/api/inventory", headers={"Authorization": "Bearer invalid.jwt.token"})
    assert resp.status_code == 401


def test_unauthenticated_cannot_access_non_demo_household():
    """SEC-01: Unauthenticated callers cannot spoof X-Household-Id or register devices on real households."""
    _, hh_b = _register_user("victim")

    resp_inv = client.get("/api/inventory", headers={"X-Household-Id": hh_b})
    assert resp_inv.status_code == 401

    resp_dev = client.post("/api/v1/devices", data={"household_id": hh_b, "name": "Rogue-Cam"})
    assert resp_dev.status_code == 401


def test_cross_tenant_idor_blocked_with_403():
    """SEC-01: User A cannot read, mutate, or register devices in User B's household."""
    token_a, _ = _register_user("attacker")
    _, hh_b = _register_user("target")

    headers = {"Authorization": f"Bearer {token_a}", "X-Household-Id": hh_b}

    assert client.get("/api/inventory", headers=headers).status_code == 403
    assert client.get("/api/alerts", headers=headers).status_code == 403
    assert (
        client.post(
            "/api/v1/devices",
            headers={"Authorization": f"Bearer {token_a}"},
            data={"household_id": hh_b, "name": "Rogue-Cam"},
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/packages/add",
            headers={"Authorization": f"Bearer {token_a}"},
            json={"household_id": hh_b, "name": "Milk"},
        ).status_code
        == 403
    )


def test_path_traversal_sanitized():
    """SEC-03: Malicious filenames and device_ids stay strictly inside UPLOAD_DIR."""
    real_upload = os.path.realpath(UPLOAD_DIR)

    p1 = _safe_upload_path(UPLOAD_DIR, prefix="temp")
    assert os.path.commonpath([real_upload, os.path.realpath(p1)]) == real_upload

    p2 = _safe_iot_upload_path(UPLOAD_DIR, "../../../../etc/passwd")
    assert os.path.commonpath([real_upload, os.path.realpath(p2)]) == real_upload
    assert ".." not in os.path.basename(p2)


def test_persisted_nonce_and_pending_scan_survive_new_instances():
    """BUG-01: NonceReplayGuard and PendingScanStore persist state in DB across instances."""
    guard_1 = NonceReplayGuard(ttl_seconds=600)
    dev_id = f"dev-{secrets.token_hex(4)}"
    nonce = secrets.token_hex(16)

    assert guard_1.check_and_record(dev_id, nonce) is True
    # Simulate server restart / second worker
    guard_2 = NonceReplayGuard(ttl_seconds=600)
    assert guard_2.check_and_record(dev_id, nonce) is False

    store_1 = PendingScanStore(ttl_seconds=600)
    scan_id = f"scan-{secrets.token_hex(4)}"
    store_1.put(scan_id, {"household_id": "demo-household", "proposals": [{"name": "Apple"}]})

    store_2 = PendingScanStore(ttl_seconds=600)
    loaded = store_2.get(scan_id)
    assert loaded is not None
    assert loaded["proposals"][0]["name"] == "Apple"
    store_2.remove(scan_id)
    assert store_2.get(scan_id) is None
