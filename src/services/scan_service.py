"""
FridgeASSIST 2.0 - Scan Service
Two-Step Scan & Confirm Workflow (FA-07, BR-01)
Step 1: Ingest, Sanitize Image, Calibrated Perception, Shelf-Life Estimate -> Ephemeral Proposals
Step 2: User Reviews/Edits Proposals -> Atomic Inventory Commit
"""

import time
import uuid
import threading
from datetime import date, datetime, timezone, timedelta
from typing import Optional, List, Dict, Any
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from src.services.image_service import ImageService
from src.ml.domain_types import FreshLabel, Location, ItemStatus
from src.ml.calibration import Calibrator
from src.ml.shelf_life_engine import ShelfLifeEngine
from src.ml.alert_engine import AlertEngine
from src.ml.shelf_detector import ShelfItemDetector
from src.repositories.item_repository import ItemRepository
from src.db.models import FoodItem, ItemEvent, HouseholdMember, PendingScan
from src.db.session import SessionLocal


class PendingScanStore:
    """
    Database-backed store for pending scan proposals before user confirmation.
    Survives server restarts and multi-worker deployments. TTL defaults to 15 minutes (900s).
    """
    def __init__(self, ttl_seconds: int = 900):
        self._ttl = ttl_seconds
        self._lock = threading.Lock()

    def put(self, scan_id: str, data: Dict[str, Any], db: Optional[Session] = None) -> None:
        now_dt = datetime.now(timezone.utc)
        expires_at = now_dt + timedelta(seconds=self._ttl)
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            payload = dict(data)
            household_id = payload.get("household_id", "demo-household")
            existing = session.query(PendingScan).filter(PendingScan.scan_id == scan_id).first()
            if existing:
                existing.payload_json = payload
                existing.expires_at = expires_at
            else:
                record = PendingScan(
                    scan_id=scan_id,
                    household_id=household_id,
                    payload_json=payload,
                    expires_at=expires_at,
                    created_at=now_dt,
                )
                session.add(record)
            session.commit()
        finally:
            if owns_session:
                session.close()

    def get(self, scan_id: str, db: Optional[Session] = None) -> Optional[Dict[str, Any]]:
        now_dt = datetime.now(timezone.utc)
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            record = session.query(PendingScan).filter(PendingScan.scan_id == scan_id).first()
            if not record:
                return None
            exp = record.expires_at
            if exp.tzinfo is None:
                exp = exp.replace(tzinfo=timezone.utc)
            if now_dt > exp:
                session.delete(record)
                session.commit()
                return None
            return dict(record.payload_json)
        finally:
            if owns_session:
                session.close()

    def remove(self, scan_id: str, db: Optional[Session] = None) -> None:
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            session.query(PendingScan).filter(PendingScan.scan_id == scan_id).delete(synchronize_session=False)
            session.commit()
        finally:
            if owns_session:
                session.close()

    def list_for_household(self, household_id: str, db: Optional[Session] = None) -> List[Dict[str, Any]]:
        now_dt = datetime.now(timezone.utc)
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            # Prune expired scans first
            session.query(PendingScan).filter(PendingScan.expires_at <= now_dt).delete(synchronize_session=False)
            session.commit()

            rows = (
                session.query(PendingScan)
                .filter(PendingScan.household_id == household_id)
                .order_by(PendingScan.created_at.desc())
                .all()
            )
            results = []
            for row in rows:
                data = row.payload_json or {}
                results.append({
                    "scan_id": row.scan_id,
                    "image_id": data.get("image_id"),
                    "proposals": data.get("proposals", []),
                    "created_at": data.get("created_at"),
                })
            return results
        finally:
            if owns_session:
                session.close()

    def clear(self, db: Optional[Session] = None) -> None:
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            session.query(PendingScan).delete(synchronize_session=False)
            session.commit()
        finally:
            if owns_session:
                session.close()


_global_scan_store = PendingScanStore(ttl_seconds=900)


class ScanService:
    """
    Orchestrates the two-step scan and confirm workflow.
    """

    def __init__(
        self,
        image_service: Optional[ImageService] = None,
        calibrator: Optional[Calibrator] = None,
        shelf_life_engine: Optional[ShelfLifeEngine] = None,
        alert_engine: Optional[AlertEngine] = None,
        scan_store: Optional[PendingScanStore] = None,
        shelf_detector: Optional[ShelfItemDetector] = None,
    ):
        self.image_service = image_service or ImageService()
        self.calibrator = calibrator or Calibrator()
        self.shelf_life_engine = shelf_life_engine or ShelfLifeEngine()
        self.alert_engine = alert_engine or AlertEngine()
        self.scan_store = scan_store or _global_scan_store
        self.shelf_detector = shelf_detector or ShelfItemDetector()

    def create_scan_proposal(
        self,
        db: Session,
        household_id: str,
        user_id: Optional[str],
        image_bytes: bytes,
        filename: str,
        produce_hint: Optional[str] = None,
        predictor: Any = None,
        mode: str = "auto"
    ) -> Dict[str, Any]:
        """
        Step 1: Sanitize and store image, run shelf detection, perception & domain engines.
        Returns multi-item or single-item proposals.
        """
        # 1. Sanitize & store image privately
        stored_image = self.image_service.process_and_store(image_bytes, filename)

        # 2. Extract crops: multi-item shelf detection vs single item
        crops = []
        if mode in ["shelf", "auto"]:
            try:
                detected_crops = self.shelf_detector.detect_shelf_items(image_bytes)
                if len(detected_crops) > 1 or mode == "shelf":
                    crops = detected_crops
            except Exception:
                crops = []

        if not crops:
            crops = [{
                "box": [0, 0, 0, 0],
                "confidence": 1.0,
                "crop_bytes": image_bytes,
                "is_full_frame": True
            }]

        today = date.today()
        proposals = []

        # 3. Process each detected shelf crop through perception heads
        for idx, crop_info in enumerate(crops):
            crop_bytes = crop_info["crop_bytes"]
            raw_prob_fresh = 0.85
            detected_name = produce_hint or "Fresh Produce"
            top5_candidates = []

            if predictor is not None:
                try:
                    pred_result = predictor.predict_bytes(crop_bytes) if hasattr(predictor, "predict_bytes") else None
                    if pred_result and isinstance(pred_result, dict):
                        raw_prob_fresh = float(pred_result.get("prob_fresh", 0.85))
                        obj = pred_result.get("detected_object")
                        if isinstance(obj, str) and obj.strip():
                            detected_name = obj.strip()
                        top5_candidates = pred_result.get("top5_candidates", [])
                except Exception:
                    pass

            if not isinstance(detected_name, str):
                detected_name = str(produce_hint or "Fresh Produce")

            assessment = self.calibrator.predict_freshness(prob_fresh=raw_prob_fresh)
            canonical_name = self.shelf_life_engine.resolve_canonical_name(detected_name)
            shelf_window = self.shelf_life_engine.get_shelf_window(canonical_name, location=Location.FRIDGE)

            shelf_days = shelf_window.min_days or 7
            suggested_expiry = today + timedelta(days=shelf_days)

            proposal_id = f"prop_{uuid.uuid4().hex[:8]}"
            proposals.append({
                "proposal_id": proposal_id,
                "name": canonical_name,
                "location": Location.FRIDGE.value,
                "quantity": 1.0,
                "unit": "item",
                "visual_status": assessment.label.value,
                "confidence_word": assessment.confidence_word.value,
                "confidence": round(assessment.confidence, 4),
                "suggested_expiry": suggested_expiry.isoformat(),
                "shelf_life_days": shelf_days,
                "box": crop_info.get("box", [0, 0, 0, 0]),
                "notes": f"Estimated via FoodKeeper ({shelf_days} days in fridge)",
                "candidates": top5_candidates,
            })

        scan_id = str(uuid.uuid4())
        scan_data = {
            "scan_id": scan_id,
            "household_id": household_id,
            "user_id": user_id,
            "image_id": stored_image.id,
            "storage_path": stored_image.storage_path,
            "proposals": proposals,
            "mode": mode,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }

        self.scan_store.put(scan_id, scan_data, db=db)

        return {
            "scan_id": scan_id,
            "image_id": stored_image.id,
            "total_items_detected": len(proposals),
            "proposals": proposals,
            "created_at": scan_data["created_at"],
        }

    def confirm_scan(
        self,
        db: Session,
        household_id: str,
        user_id: Optional[str],
        scan_id: str,
        confirmed_items: List[Dict[str, Any]],
    ) -> List[FoodItem]:
        """
        Step 2: Commit confirmed and edited items into inventory within a single transaction.
        """
        scan_data = self.scan_store.get(scan_id, db=db)
        if not scan_data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Scan proposal expired or not found"
            )

        if scan_data["household_id"] != household_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Household mismatch for this scan proposal"
            )

        if not confirmed_items:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="At least one item must be confirmed"
            )

        item_repo = ItemRepository(db)
        created_items = []

        try:
            for item_in in confirmed_items:
                name = item_in.get("name", "Unknown Item").strip()
                loc_str = item_in.get("location", "fridge").lower()
                location = Location(loc_str) if loc_str in Location._value2member_map_ else Location.FRIDGE
                quantity = float(item_in.get("quantity", 1.0))
                unit = item_in.get("unit", "item")
                notes = item_in.get("notes")

                # Expiration Date
                exp_date_raw = item_in.get("expiration_date") or item_in.get("suggested_expiry")
                if isinstance(exp_date_raw, str) and exp_date_raw.strip():
                    try:
                        exp_date = date.fromisoformat(exp_date_raw.strip()[:10])
                    except ValueError:
                        exp_date = date.today() + timedelta(days=7)
                elif isinstance(exp_date_raw, date):
                    exp_date = exp_date_raw
                else:
                    exp_date = date.today() + timedelta(days=7)

                # Visual status
                vstatus_str = item_in.get("visual_status", "looks_fresh")
                fresh_label = FreshLabel(vstatus_str) if vstatus_str in FreshLabel._value2member_map_ else FreshLabel.LOOKS_FRESH

                # Determine initial item status
                initial_status = self.shelf_life_engine.determine_item_status(
                    expiration_date=exp_date,
                    visual_label=fresh_label,
                    current_date=date.today(),
                )

                food_item = item_repo.create_item(
                    household_id=household_id,
                    name=name,
                    location=location.value,
                    quantity=quantity,
                    unit=unit,
                    expiration_date=exp_date,
                    status=initial_status.value,
                    image_id=scan_data.get("image_id"),
                    notes=notes,
                    actor_user_id=user_id,
                )

                # Evaluate immediate alerts
                self.alert_engine.evaluate_item(db, food_item, current_date=date.today())
                created_items.append(food_item)

            db.commit()

            # Evict single-use scan proposal from store
            self.scan_store.remove(scan_id, db=db)

            return created_items

        except Exception as e:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Failed to commit items: {str(e)}"
            )

    def auto_process_capture(
        self,
        db: Session,
        household_id: str,
        image_bytes: bytes,
        filename: str = "iot_capture.jpg",
        predictor: Any = None,
        device_name: str = "CAM-01"
    ) -> Dict[str, Any]:
        """
        Automated ingestion for IoT hardware cameras inside the fridge.
        If produce is recognized with high confidence, automatically creates/updates
        the inventory item without human intervention.
        If confidence is low or produce is ambiguous, flags as 'needs_review'
        and creates a proposal for the user to review.
        """
        # 1. Sanitize & store image privately
        stored_image = self.image_service.process_and_store(image_bytes, filename)

        # 2. Perception & Calibration
        raw_prob_fresh = 0.85
        detected_name = "Fresh Produce"
        top5_candidates = []

        if predictor is not None:
            try:
                pred_result = predictor.predict_bytes(image_bytes) if hasattr(predictor, "predict_bytes") else None
                if pred_result and isinstance(pred_result, dict):
                    raw_prob_fresh = float(pred_result.get("prob_fresh", 0.85))
                    obj = pred_result.get("detected_object")
                    if isinstance(obj, str) and obj.strip():
                        detected_name = obj.strip()
                    top5_candidates = pred_result.get("top5_candidates", [])
            except Exception:
                pass

        # Calibrate confidence
        assessment = self.calibrator.predict_freshness(prob_fresh=raw_prob_fresh)

        # 3. Shelf-life estimation
        canonical_name = self.shelf_life_engine.resolve_canonical_name(detected_name)
        shelf_window = self.shelf_life_engine.get_shelf_window(
            canonical_name, location=Location.FRIDGE
        )
        today = date.today()
        shelf_days = shelf_window.min_days or 7
        suggested_expiry = today + timedelta(days=shelf_days)

        # 4. Automation Threshold Check
        is_confident = (
            assessment.confidence_word.value in ["sure", "likely"] and
            assessment.label.value != FreshLabel.UNSURE.value and
            canonical_name.lower() not in ["fresh produce", "unknown", "other"]
        )

        item_repo = ItemRepository(db)

        if is_confident:
            # Check if active item of this produce already exists in household fridge
            existing_items = db.query(FoodItem).filter(
                FoodItem.household_id == household_id,
                FoodItem.name == canonical_name,
                FoodItem.status.in_([ItemStatus.OK.value, ItemStatus.EXPIRING.value, ItemStatus.VISUAL_SPOILED.value])
            ).order_by(FoodItem.created_at.desc()).all()

            target_item = None
            if existing_items:
                target_item = existing_items[0]

            if target_item:
                # Update existing item's visual status
                updates = {
                    "confidence": round(assessment.confidence, 4),
                    "image_url": f"/images/{stored_image.id}"
                }
                if assessment.label.value == "looks_spoiled":
                    updates["status"] = ItemStatus.VISUAL_SPOILED.value

                updated_item = item_repo.update_item(
                    household_id=household_id,
                    item_id=target_item.id,
                    expected_version=target_item.version,
                    updates=updates,
                    actor_user_id=f"device:{device_name}"
                )
                self.alert_engine.evaluate_item(db, updated_item, current_date=today)
                return {
                    "action": "auto_updated",
                    "auto_logged": True,
                    "item_id": updated_item.id,
                    "item_name": updated_item.name,
                    "status": updated_item.status,
                    "visual_status": assessment.label.value,
                    "confidence_word": assessment.confidence_word.value,
                    "expiry_date": updated_item.expiry_date.isoformat() if updated_item.expiry_date else None,
                    "notes": f"Updated by {device_name}"
                }
            else:
                # Automatically create new inventory item
                initial_status = self.shelf_life_engine.determine_item_status(
                    expiration_date=suggested_expiry,
                    visual_label=assessment.label,
                    current_date=today,
                )
                new_item = item_repo.create_item(
                    household_id=household_id,
                    name=canonical_name,
                    location=Location.FRIDGE.value,
                    quantity=1.0,
                    unit="item",
                    expiration_date=suggested_expiry,
                    status=initial_status.value,
                    image_id=stored_image.id,
                    confidence=round(assessment.confidence, 4),
                    notes=f"Auto-logged by {device_name} ({assessment.confidence_word.value} confidence)",
                    actor_user_id=f"device:{device_name}"
                )
                self.alert_engine.evaluate_item(db, new_item, current_date=today)
                db.commit()
                return {
                    "action": "auto_logged",
                    "auto_logged": True,
                    "item_id": new_item.id,
                    "item_name": new_item.name,
                    "status": new_item.status,
                    "visual_status": assessment.label.value,
                    "confidence_word": assessment.confidence_word.value,
                    "expiry_date": suggested_expiry.isoformat(),
                    "notes": new_item.notes
                }

        # If confidence is low or item not recognized -> Needs review proposal
        proposal_id = f"prop_{uuid.uuid4().hex[:8]}"
        proposals = [
            {
                "proposal_id": proposal_id,
                "name": canonical_name if canonical_name != "unknown" else (top5_candidates[0]["class_name"] if top5_candidates else "Unknown Item"),
                "location": Location.FRIDGE.value,
                "quantity": 1.0,
                "unit": "item",
                "visual_status": assessment.label.value,
                "confidence_word": assessment.confidence_word.value,
                "confidence": round(assessment.confidence, 4),
                "suggested_expiry": suggested_expiry.isoformat(),
                "shelf_life_days": shelf_days,
                "notes": f"Camera detected item with low confidence ({assessment.confidence_word.value}). Needs user confirmation.",
                "candidates": top5_candidates,
            }
        ]
        scan_id = str(uuid.uuid4())
        scan_data = {
            "scan_id": scan_id,
            "household_id": household_id,
            "user_id": None,
            "image_id": stored_image.id,
            "storage_path": stored_image.storage_path,
            "proposals": proposals,
            "created_at": datetime.now(timezone.utc).isoformat(),
            "needs_review": True
        }
        self.scan_store.put(scan_id, scan_data, db=db)

        # Post an alert so the dashboard alerts the user that an item needs confirmation
        from src.db.models import Alert
        alert = Alert(
            household_id=household_id,
            item_id=None,
            rule="hardware_review_needed",
            level="warning",
            title=f"New Item Detected on Fridge Shelf",
            message=f"{device_name} detected an item ({proposals[0]['name']}) with {assessment.confidence_word.value} confidence. Tap to confirm.",
            local_date=today
        )
        db.add(alert)
        db.commit()

        return {
            "action": "needs_review",
            "auto_logged": False,
            "scan_id": scan_id,
            "image_id": stored_image.id,
            "proposals": proposals,
            "candidates": top5_candidates,
            "notes": "Low confidence or unconfirmed produce. Saved as pending proposal."
        }

    def get_pending_proposals_for_household(self, household_id: str, db: Optional[Session] = None) -> List[Dict[str, Any]]:
        return self.scan_store.list_for_household(household_id, db=db)
