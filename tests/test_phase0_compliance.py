"""
FridgeASSIST 2.0 — Phase 0 Compliance & Verification Suite
Verifies all Phase 0 security, naming, copy, and reference data criteria.
"""

import os
import sys
import json
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT_DIR = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT_DIR))

from src.main import app
from src.predict import FreshnessPredictor

client = TestClient(app)

def test_uploads_not_public():
    """FA-01: Verify /uploads is NOT mounted as a public directory."""
    resp = client.get("/uploads/")
    assert resp.status_code == 404
    resp_sub = client.get("/uploads/any_image.jpg")
    assert resp_sub.status_code == 404

def test_cors_denies_wildcard():
    """FA-02: Verify CORS allow_origins is not wildcard '*' with credentials."""
    resp = client.options(
        "/api/status",
        headers={
            "Origin": "http://malicious-site.example.com",
            "Access-Control-Request-Method": "GET"
        }
    )
    # The origin should not be reflected with wildcard
    allowed_origin = resp.headers.get("access-control-allow-origin")
    assert allowed_origin != "*"

def test_name_consistency():
    """FA-19: Verify FridgeASSIST brand consistency across main page and app."""
    resp = client.get("/")
    assert resp.status_code == 200
    assert "FridgeASSIST" in resp.text
    assert "Smart Fridge Hub" not in resp.text
    assert "FridgeGuard Pro" not in resp.text

def test_copy_no_safe_claims():
    """NFR-S1: Verify recommendation copy strictly bans 'safe to consume' / 'safe to eat'."""
    # We test the static recommendation logic directly
    predictor = FreshnessPredictor.__new__(FreshnessPredictor)
    
    test_cases = [
        ('Fresh', 0.99),
        ('Fresh', 0.90),
        ('Fresh', 0.60),
        ('Rotten', 0.99),
        ('Rotten', 0.88),
        ('Rotten', 0.55),
    ]
    
    banned_phrases = ["safe to eat", "safe to consume", "guaranteed", "100% safe"]
    
    for label, conf in test_cases:
        rec = predictor._get_recommendation(label, conf)
        for phrase in banned_phrases:
            assert phrase not in rec.lower(), f"Banned phrase '{phrase}' found in: '{rec}'"

def test_foodkeeper_reference_data():
    """P0.4: Verify FoodKeeper normalized data exists and has >= 300 entries."""
    ref_file = ROOT_DIR / "reference" / "foodkeeper_normalized.json"
    assert ref_file.exists(), f"Reference file {ref_file} not found"
    
    with open(ref_file, "r", encoding="utf-8") as f:
        data = json.load(f)
        
    items = data.get("items", [])
    assert len(items) >= 300, f"Expected >= 300 FoodKeeper items, got {len(items)}"
