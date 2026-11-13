"""
FridgeASSIST 2.0 — Packaged Goods, Barcode & Expiry Date OCR Engine
Handles non-produce items:
1. Barcode scanning (UPC/EAN) with Open Food Facts API product retrieval.
2. Printed package expiration date OCR (detecting EXP, BB, Best By, Use By).
"""

import re
import io
import time
import requests
from datetime import date, datetime, timedelta
from typing import Optional, Dict, Any, List, Tuple
from PIL import Image
import numpy as np

# Optional lazy imports to keep tests fast
try:
    import cv2
except ImportError:
    cv2 = None

try:
    from pyzbar import pyzbar
except ImportError:
    pyzbar = None

try:
    import easyocr
except ImportError:
    easyocr = None


# Local staple fallback dictionary for offline or common demo items
LOCAL_BARCODE_CATALOG: Dict[str, Dict[str, Any]] = {
    "011110417005": {
        "name": "Whole Vitamin D Milk",
        "brand": "Kroger",
        "category": "dairy",
        "default_shelf_days": 7,
        "location": "fridge"
    },
    "041738002014": {
        "name": "Greek Whole Milk Yogurt",
        "brand": "Chobani",
        "category": "dairy",
        "default_shelf_days": 14,
        "location": "fridge"
    },
    "021130070440": {
        "name": "100% Pure Squeezed Orange Juice",
        "brand": "Tropicana",
        "category": "beverages",
        "default_shelf_days": 10,
        "location": "fridge"
    },
    "015000000000": {
        "name": "Almond Unsweetened Milk",
        "brand": "Almond Breeze",
        "category": "beverages",
        "default_shelf_days": 10,
        "location": "fridge"
    },
    "070847811169": {
        "name": "Monster Energy Drink",
        "brand": "Monster",
        "category": "beverages",
        "default_shelf_days": 90,
        "location": "fridge"
    },
    "012000000133": {
        "name": "Pepsi Cola Can",
        "brand": "Pepsi",
        "category": "beverages",
        "default_shelf_days": 180,
        "location": "fridge"
    },
    "890103000000": {
        "name": "Amul Pure Pasteurised Butter",
        "brand": "Amul",
        "category": "dairy",
        "default_shelf_days": 30,
        "location": "fridge"
    }
}


class PackageScanner:
    """
    Scans barcodes, resolves product metadata from Open Food Facts,
    and runs OCR on package labels to identify printed 'Best By' dates.
    """

    def __init__(self, use_gpu: bool = False):
        self._ocr_reader = None
        self._use_gpu = use_gpu

    def _get_ocr_reader(self):
        if self._ocr_reader is None and easyocr is not None:
            # Initialize EasyOCR reader on demand
            self._ocr_reader = easyocr.Reader(['en'], gpu=self._use_gpu)
        return self._ocr_reader

    # ========================================================================
    # 1. Barcode Decoding & Product Lookup
    # ========================================================================

    def scan_barcode_from_image(self, image_bytes: bytes) -> Dict[str, Any]:
        """Scans for 1D/2D barcodes in image bytes."""
        if pyzbar is None:
            return {"found": False, "barcode": None, "type": None}

        try:
            image = Image.open(io.BytesIO(image_bytes))
            decoded_objects = pyzbar.decode(image)
            if decoded_objects:
                # Return first valid barcode
                barcode_data = decoded_objects[0].data.decode("utf-8").strip()
                barcode_type = str(decoded_objects[0].type)
                return {"found": True, "barcode": barcode_data, "type": barcode_type}
        except Exception:
            pass

        return {"found": False, "barcode": None, "type": None}

    def parse_expiry_from_text(self, text: str) -> Optional[date]:
        """Public helper to extract standard expiration dates from label text."""
        parsed_dt, _ = self._parse_date_from_text(text)
        return parsed_dt

    def lookup_product(self, barcode: str) -> Dict[str, Any]:
        """
        Resolves product metadata from Open Food Facts API with local fallback.
        """
        barcode = barcode.strip()

        # Check local staple catalog first
        if barcode in LOCAL_BARCODE_CATALOG:
            item = LOCAL_BARCODE_CATALOG[barcode].copy()
            item["barcode"] = barcode
            item["source"] = "local_catalog"
            item["shelf_life_days"] = item.get("default_shelf_days", 14)
            item["foodkeeper_category"] = item.get("category", "packaged")
            return item

        # Query Open Food Facts API (Open public database)
        url = f"https://world.openfoodfacts.org/api/v2/product/{barcode}.json"
        try:
            resp = requests.get(url, timeout=3.5, headers={"User-Agent": "FridgeASSIST/2.0"})
            if resp.status_code == 200:
                data = resp.json()
                if data.get("status") == 1 and "product" in data:
                    prod = data["product"]
                    name = prod.get("product_name") or prod.get("product_name_en") or "Packaged Food Item"
                    brand = prod.get("brands") or "Generic"
                    categories = prod.get("categories", "").lower()

                    # Deduce storage category
                    cat = "packaged"
                    shelf_days = 14
                    loc = "fridge"

                    if any(c in categories for c in ["dairy", "milk", "cheese", "yogurt", "butter"]):
                        cat = "dairy"
                        shelf_days = 10
                    elif any(c in categories for c in ["beverage", "juice", "soda", "drink", "cola", "water", "tea", "coffee"]):
                        cat = "beverages"
                        shelf_days = 14
                    elif any(c in categories for c in ["meat", "poultry", "fish", "seafood"]):
                        cat = "meat"
                        shelf_days = 4
                    elif any(c in categories for c in ["sauce", "condiment", "jam"]):
                        cat = "condiments"
                        shelf_days = 60
                    elif any(c in categories for c in ["canned", "can", "preserve"]):
                        cat = "canned"
                        shelf_days = 90
                        loc = "pantry"

                    return {
                        "barcode": barcode,
                        "name": f"{brand} {name}".strip() if brand and brand != "Generic" else name,
                        "brand": brand,
                        "category": cat,
                        "foodkeeper_category": cat,
                        "default_shelf_days": shelf_days,
                        "shelf_life_days": shelf_days,
                        "location": loc,
                        "image_url": prod.get("image_front_url") or prod.get("image_url"),
                        "source": "open_food_facts"
                    }
        except Exception:
            pass

        # Generic Fallback
        return {
            "barcode": barcode,
            "name": f"Packaged Item ({barcode})",
            "brand": "Unknown",
            "category": "packaged",
            "foodkeeper_category": "packaged",
            "default_shelf_days": 14,
            "shelf_life_days": 14,
            "location": "fridge",
            "source": "fallback"
        }

    # ========================================================================
    # 2. Package Expiry Date OCR Engine
    # ========================================================================

    def extract_expiry_date(self, image_bytes: bytes) -> Dict[str, Any]:
        """
        Runs OCR on a package label/stamp image to identify and parse
        printed expiration dates (e.g. EXP 15/12/2026, BEST BY 24 OCT 26).
        """
        reader = self._get_ocr_reader()
        if reader is None:
            return {"found": False, "raw_text": "", "expiry_date": None}

        try:
            # Preprocess image for OCR contrast
            nparr = np.frombuffer(image_bytes, np.uint8)
            img = cv2.imdecode(nparr, cv2.IMREAD_COLOR) if cv2 else None

            if img is not None:
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
                # Adaptive contrast
                enhanced = cv2.equalizeHist(gray)
                results = reader.readtext(enhanced)
            else:
                image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
                results = reader.readtext(np.array(image))

            extracted_lines = [res[1] for res in results]
            full_text = " ".join(extracted_lines)

            # Parse date from extracted text lines
            parsed_date, matched_token = self._parse_date_from_text(full_text)

            if parsed_date:
                return {
                    "found": True,
                    "expiry_date": parsed_date.isoformat(),
                    "matched_text": matched_token,
                    "raw_text": full_text
                }

            return {
                "found": False,
                "expiry_date": None,
                "raw_text": full_text
            }

        except Exception as e:
            return {"found": False, "error": str(e), "expiry_date": None}

    def _parse_date_from_text(self, text: str) -> Tuple[Optional[date], Optional[str]]:
        """
        Applies regular expressions to extract standard expiry date formats.
        """
        clean_text = text.upper().replace("\n", " ")

        month_map = {
            "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
            "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12
        }

        # Regex Pattern 1: DD/MM/YYYY, DD-MM-YYYY, YYYY-MM-DD, or MM/DD/YYYY
        p_numeric = re.findall(r"\b(\d{1,4})[/\-.](\d{1,2})[/\-.](\d{2,4})\b", clean_text)
        for part1, part2, part3 in p_numeric:
            try:
                p1, p2, p3 = int(part1), int(part2), int(part3)
                # Format YYYY-MM-DD
                if p1 >= 2024 and p1 <= 2035 and 1 <= p2 <= 12 and 1 <= p3 <= 31:
                    return date(p1, p2, p3), f"{part1}-{part2}-{part3}"
                # Format DD-MM-YYYY or MM-DD-YYYY
                if p3 >= 24 and p3 <= 35:
                    year = 2000 + p3 if p3 < 100 else p3
                    if 1 <= p1 <= 31 and 1 <= p2 <= 12:
                        return date(year, p2, p1), f"{part1}/{part2}/{part3}"
                if p3 >= 2024 and p3 <= 2035:
                    if 1 <= p1 <= 31 and 1 <= p2 <= 12:
                        return date(p3, p2, p1), f"{part1}/{part2}/{part3}"
            except ValueError:
                continue

        # Regex Pattern 2: DD MMM YYYY (e.g. 24 OCT 2026 or 24-OCT-26)
        p_alpha = re.findall(r"\b(\d{1,2})[\s\-.](JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[\s\-.](\d{2,4})\b", clean_text)
        for d_str, m_str, y_str in p_alpha:
            try:
                day = int(d_str)
                month = month_map.get(m_str)
                yr = int(y_str)
                year = 2000 + yr if yr < 100 else yr
                if month and 1 <= day <= 31 and 2024 <= year <= 2035:
                    return date(year, month, day), f"{d_str} {m_str} {y_str}"
            except ValueError:
                continue

        # Regex Pattern 3: MMM YYYY (e.g. OCT 2026 or OCT 26)
        p_month_year = re.findall(r"\b(JAN|FEB|MAR|APR|MAY|JUN|JUL|AUG|SEP|OCT|NOV|DEC)[\s\-.'](\d{2,4})\b", clean_text)
        for m_str, y_str in p_month_year:
            try:
                month = month_map.get(m_str)
                yr = int(y_str)
                year = 2000 + yr if yr < 100 else yr
                if month and 2024 <= year <= 2035:
                    # Assign end of month
                    last_day = 28 if month == 2 else (30 if month in [4, 6, 9, 11] else 31)
                    return date(year, month, last_day), f"{m_str} {y_str}"
            except ValueError:
                continue

        return None, None
