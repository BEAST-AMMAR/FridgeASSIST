import os
import json
from pathlib import Path
from datetime import date, timedelta
from typing import Dict, List, Optional, Tuple, Any
import yaml

from .domain_types import Location, ItemStatus, FreshLabel, ShelfWindow

REFERENCE_DIR = Path(__file__).parent.parent.parent / "reference"
FOODKEEPER_FILE = REFERENCE_DIR / "foodkeeper_normalized.json"
ALIASES_FILE = REFERENCE_DIR / "aliases.yaml"

class ShelfLifeEngine:
    """
    Authoritative shelf-life calculation engine backed by USDA FSIS FoodKeeper
    and regional alias mappings. Pure and deterministic.
    """
    def __init__(self, data_file: Optional[Path] = None, aliases_file: Optional[Path] = None):
        self.data_file = data_file or FOODKEEPER_FILE
        self.aliases_file = aliases_file or ALIASES_FILE
        self.reference_data: List[Dict[str, Any]] = []
        self.aliases: Dict[str, str] = {}
        self._load_reference_data()

    def _load_reference_data(self):
        """Load normalized FoodKeeper data and produce aliases."""
        if self.data_file.exists():
            with open(self.data_file, "r", encoding="utf-8") as f:
                content = json.load(f)
                self.reference_data = content.get("items", [])
        
        if self.aliases_file.exists():
            with open(self.aliases_file, "r", encoding="utf-8") as f:
                content = yaml.safe_load(f) or {}
                self.aliases = {k.lower().strip(): v for k, v in content.get("aliases", {}).items()}

    def resolve_canonical_name(self, name: str) -> str:
        """Resolve a regional or colloquial name to canonical FoodKeeper name."""
        if not isinstance(name, str):
            name = str(name)
        clean_name = name.lower().strip()
        return self.aliases.get(clean_name, name)

    def match_item(self, name: str) -> Optional[Dict[str, Any]]:
        """Find the closest FoodKeeper item record for a given produce/food name."""
        canonical = self.resolve_canonical_name(name).lower()
        
        # 1. Exact match on name
        for item in self.reference_data:
            if item.get("name", "").lower() == canonical:
                return item

        # 2. Substring match
        for item in self.reference_data:
            item_name = item.get("name", "").lower()
            if canonical in item_name or item_name in canonical:
                return item

        # 3. Keyword matching
        tokens = set(canonical.replace(",", " ").split())
        best_match = None
        best_overlap = 0
        for item in self.reference_data:
            keywords = set(k.lower() for k in item.get("keywords", []))
            overlap = len(tokens & keywords)
            if overlap > best_overlap:
                best_overlap = overlap
                best_match = item

        return best_match if best_overlap > 0 else None

    def get_shelf_window(
        self,
        name: str,
        location: Location = Location.FRIDGE,
        opened: bool = False,
        cooked: bool = False
    ) -> ShelfWindow:
        """
        Compute minimum and maximum shelf life in days based on storage zone and state.
        Follows conservative safety standards for cooked / opened items.
        """
        # USDA leftovers rule: cooked produce lasts 3-4 days in fridge
        if cooked:
            if location == Location.FREEZER:
                return ShelfWindow(min_days=60, max_days=90, source="usda_cooked", tips="Freeze in airtight container.")
            elif location == Location.FRIDGE:
                return ShelfWindow(min_days=3, max_days=4, source="usda_cooked", tips="Consume refrigerated cooked items within 3-4 days.")
            else:
                return ShelfWindow(min_days=1, max_days=1, source="usda_cooked", tips="Cooked items should not remain at room temperature.")

        matched = self.match_item(name)
        if not matched:
            # Safe conservative baseline for unknown items
            if location == Location.FRIDGE:
                return ShelfWindow(min_days=5, max_days=7, source="default_conservative", tips="No exact USDA entry. Default estimate.")
            elif location == Location.FREEZER:
                return ShelfWindow(min_days=90, max_days=180, source="default_conservative")
            else:
                return ShelfWindow(min_days=2, max_days=4, source="default_conservative")

        storage = matched.get("storage_days", {})
        loc_key = "fridge" if location == Location.FRIDGE else ("freezer" if location == Location.FREEZER else "pantry")
        loc_data = storage.get(loc_key, {})
        
        min_d = loc_data.get("min")
        max_d = loc_data.get("max")
        tips = matched.get("tips")

        # Opened produce reduction (e.g. cut watermelon, opened juices)
        if opened and location == Location.FRIDGE:
            if min_d and min_d > 5:
                min_d = max(3, min_d // 2)
            if max_d and max_d > 7:
                max_d = max(5, max_d // 2)

        return ShelfWindow(
            min_days=min_d or 5,
            max_days=max_d or (min_d or 7),
            source="foodkeeper",
            tips=tips
        )

    def estimate_expiry(
        self,
        name: str,
        anchor_date: date,
        location: Location = Location.FRIDGE,
        opened: bool = False,
        cooked: bool = False
    ) -> Tuple[date, ShelfWindow]:
        """
        Compute estimated expiration date using conservative minimum days.
        Formula: expiry = anchor_date + min_days
        """
        window = self.get_shelf_window(name, location=location, opened=opened, cooked=cooked)
        # Conservative default: use min_days if available, else max_days
        days = window.min_days if window.min_days is not None else (window.max_days or 5)
        expiry = anchor_date + timedelta(days=days)
        return expiry, window

    @staticmethod
    def status_of(
        today: date,
        expiry_date: Optional[date],
        latest_assessment_label: Optional[FreshLabel] = None,
        horizon_days: int = 2
    ) -> ItemStatus:
        """
        Determine item status based on visual assessment and calendar bounds.
        Priority:
        1. Visual spoilage overrides calendar dates.
        2. Expired (today > expiry_date).
        3. Expiring soon (today >= expiry_date - horizon).
        4. OK.
        """
        if latest_assessment_label == FreshLabel.SPOILED:
            return ItemStatus.VISUAL_SPOILED

        if expiry_date is not None:
            if today > expiry_date:
                return ItemStatus.EXPIRED
            if today >= expiry_date - timedelta(days=horizon_days):
                return ItemStatus.EXPIRING

        return ItemStatus.OK

    def determine_item_status(
        self,
        expiration_date: Optional[date],
        visual_label: Optional[FreshLabel] = None,
        current_date: Optional[date] = None,
        horizon_days: int = 2
    ) -> ItemStatus:
        """Convenience method delegating to status_of."""
        return self.status_of(
            today=current_date or date.today(),
            expiry_date=expiration_date,
            latest_assessment_label=visual_label,
            horizon_days=horizon_days
        )
