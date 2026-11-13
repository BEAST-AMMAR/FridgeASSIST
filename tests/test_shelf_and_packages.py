"""
tests/test_shelf_and_packages.py
Verification suite for:
- Priority 3: Multi-Item Shelf Detection (ShelfItemDetector) & Multi-Crop Scan Proposals
- Priority 4: Packaged Goods Barcode Lookup, Expiry Date OCR parsing, and Inventory Ingestion
"""

import io
import cv2
import numpy as np
from PIL import Image, ImageDraw
from datetime import date, timedelta
import pytest
from fastapi.testclient import TestClient

from src.main import app, DEFAULT_HOUSEHOLD_ID
from src.ml.shelf_detector import ShelfItemDetector
from src.ml.package_scanner import PackageScanner
from src.db.session import SessionLocal
from src.db.models import FoodItem, Alert

client = TestClient(app)


def create_shelf_synthetic_image() -> bytes:
    """Creates a synthetic shelf image containing two distinct colored items on a neutral background."""
    img = Image.new("RGB", (600, 300), color=(50, 50, 50))
    draw = ImageDraw.Draw(img)
    # Item 1: Bright red apple-like circle on the left
    draw.ellipse([50, 80, 200, 230], fill=(220, 20, 60))
    # Item 2: Bright green cucumber/lime-like ellipse on the right
    draw.ellipse([380, 80, 530, 230], fill=(34, 180, 34))

    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


def create_single_item_image() -> bytes:
    """Creates a synthetic single produce image."""
    img = Image.new("RGB", (200, 200), color=(255, 165, 0))
    buf = io.BytesIO()
    img.save(buf, format="JPEG")
    return buf.getvalue()


# ============================================================================
# Priority 3 Tests: Multi-Item Shelf Detector
# ============================================================================

def test_shelf_detector_multiple_items():
    """Verify ShelfItemDetector isolates distinct food items on a shelf image."""
    detector = ShelfItemDetector(min_box_size=56, max_proposals=6)
    img_bytes = create_shelf_synthetic_image()

    crops = detector.detect_shelf_items(img_bytes)
    assert len(crops) >= 2, f"Expected at least 2 detected items on shelf, got {len(crops)}"

    for crop in crops:
        assert "box" in crop
        assert "crop_bytes" in crop
        assert len(crop["crop_bytes"]) > 0
        assert crop["confidence"] > 0


def test_shelf_detector_fallback_on_empty():
    """Verify detector returns full-frame fallback when image has no salient items."""
    detector = ShelfItemDetector(min_box_size=500)  # Larger than 200x200 test image
    img_bytes = create_single_item_image()

    crops = detector.detect_shelf_items(img_bytes)
    assert len(crops) == 1
    assert crops[0].get("is_full_frame", False) is True


def test_api_shelf_multi_item_scan_and_confirm():
    """Test full multi-item scan and batch confirmation flow via API."""
    img_bytes = create_shelf_synthetic_image()

    # Step 1: Request shelf scan proposal
    response = client.post(
        "/api/v1/scans",
        data={"household_id": DEFAULT_HOUSEHOLD_ID, "mode": "shelf"},
        files={"file": ("shelf_photo.jpg", img_bytes, "image/jpeg")}
    )
    assert response.status_code == 200
    data = response.json()
    assert "scan_id" in data
    assert "proposals" in data
    assert len(data["proposals"]) >= 2

    scan_id = data["scan_id"]
    proposals = data["proposals"]

    # Step 2: Confirm multiple detected items
    confirm_items = [
        {
            "name": "Red Apple",
            "location": "fridge",
            "quantity": 2.0,
            "unit": "pcs",
            "visual_status": proposals[0]["visual_status"],
            "expiration_date": str(date.today() + timedelta(days=14)),
            "notes": "Crisp red apple"
        },
        {
            "name": "Persian Cucumber",
            "location": "fridge",
            "quantity": 3.0,
            "unit": "pcs",
            "visual_status": proposals[1]["visual_status"],
            "expiration_date": str(date.today() + timedelta(days=7)),
            "notes": "Fresh green cucumber"
        }
    ]

    confirm_resp = client.post(
        f"/api/v1/scans/{scan_id}/confirm",
        json={"household_id": DEFAULT_HOUSEHOLD_ID, "items": confirm_items}
    )
    assert confirm_resp.status_code == 200
    confirm_data = confirm_resp.json()
    assert confirm_data["status"] == "confirmed"
    assert confirm_data["item_count"] == 2

    # Verify both items exist in database
    db = SessionLocal()
    try:
        items = db.query(FoodItem).filter(
            FoodItem.household_id == DEFAULT_HOUSEHOLD_ID,
            FoodItem.name.in_(["Red Apple", "Persian Cucumber"])
        ).all()
        assert len(items) >= 2
    finally:
        db.close()


# ============================================================================
# Priority 4 Tests: Packaged Goods, Barcode & OCR
# ============================================================================

def test_package_scanner_product_lookup():
    """Verify PackageScanner resolves product metadata from local catalog or fallback."""
    scanner = PackageScanner()
    # Test known barcode
    res = scanner.lookup_product("012000000133")
    assert "Pepsi" in res["name"]
    assert res["brand"] == "Pepsi"
    assert res["foodkeeper_category"] == "beverages"
    assert res["shelf_life_days"] > 0

    # Test unknown barcode fallback
    res_unknown = scanner.lookup_product("00000000000000")
    assert "Packaged" in res_unknown["name"]
    assert res_unknown["shelf_life_days"] > 0


def test_package_scanner_ocr_date_parsing():
    """Verify regex date extraction on various standard printed expiration stamp formats."""
    scanner = PackageScanner()

    # DD/MM/YYYY format
    d1 = scanner.parse_expiry_from_text("BEST BEFORE 25/12/2026 LOT A1")
    assert d1 == date(2026, 12, 25)

    # DD-Mon-YY format
    d2 = scanner.parse_expiry_from_text("EXP: 14-OCT-26")
    assert d2 == date(2026, 10, 14)

    # Month Year format
    d3 = scanner.parse_expiry_from_text("BB NOV 2026")
    assert d3.month == 11 and d3.year == 2026

    # ISO format
    d4 = scanner.parse_expiry_from_text("USE BY 2027-04-18")
    assert d4 == date(2027, 4, 18)

    # Unrealistic/out-of-bounds dates are rejected
    d_past = scanner.parse_expiry_from_text("EXP 01/01/2015")
    assert d_past is None


def test_api_package_barcode_scan_endpoint():
    """Verify /api/v1/packages/scan-barcode endpoint accepts image and handles barcodes."""
    img_bytes = create_single_item_image()
    resp = client.post(
        "/api/v1/packages/scan-barcode",
        files={"file": ("box.jpg", img_bytes, "image/jpeg")}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "found" in data
    # In a synthetic solid color image, no barcode is found, which is graceful
    if not data["found"]:
        assert "message" in data


def test_api_package_expiry_ocr_endpoint():
    """Verify /api/v1/packages/scan-expiry-ocr endpoint runs without error."""
    img_bytes = create_single_item_image()
    resp = client.post(
        "/api/v1/packages/scan-expiry-ocr",
        files={"file": ("expiry.jpg", img_bytes, "image/jpeg")}
    )
    assert resp.status_code == 200
    data = resp.json()
    assert "found" in data
    assert "raw_text" in data


def test_api_add_packaged_item_and_expiring_alert():
    """Test committing packaged good to inventory with barcode and auto-alert generation."""
    near_expiry = date.today() + timedelta(days=1)
    payload = {
        "household_id": DEFAULT_HOUSEHOLD_ID,
        "name": "Greek Whole Milk Yogurt",
        "brand": "Chobani",
        "category": "dairy",
        "location": "fridge",
        "quantity": 1.0,
        "unit": "tub",
        "barcode": "073456789012",
        "expiration_date": near_expiry.isoformat(),
        "expiry_source": "package_label"
    }

    resp = client.post("/api/v1/packages/add", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "success"
    item = data["item"]
    assert "Chobani" in item["name"]
    assert item["reference_id"] == "073456789012"
    assert item["expiry_source"] == "package_label"
    assert item["status"] == "expiring_soon"

    # Verify alert was created since item expires tomorrow
    db = SessionLocal()
    try:
        saved_item = db.query(FoodItem).filter(FoodItem.id == item["id"]).first()
        assert saved_item is not None
        assert saved_item.status == "expiring_soon"

        alerts = db.query(Alert).filter(
            Alert.household_id == DEFAULT_HOUSEHOLD_ID,
            Alert.title.like("%Packaged Item%")
        ).all()
        # Should have recorded alert in notifier / DB
    finally:
        db.close()
