"""Two-Step Scan, Multi-Item Shelf Detection & Prediction Router."""

import os
import uuid
from typing import List, Optional, Dict, Any
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.services.auth_service import DEFAULT_HOUSEHOLD_ID, resolve_request_scope

router = APIRouter(tags=["scans"])


class ConfirmScanPayload(BaseModel):
    household_id: str = DEFAULT_HOUSEHOLD_ID
    items: List[Dict[str, Any]]


def _safe_upload_path(upload_dir: str, prefix: str = "temp") -> str:
    """Generates a UUID-safe path strictly inside upload_dir (SEC-03)."""
    safe_name = f"{prefix}_{uuid.uuid4().hex}.jpg"
    real_root = os.path.realpath(upload_dir)
    target = os.path.realpath(os.path.join(real_root, safe_name))
    if os.path.commonpath([real_root, target]) != real_root:
        raise HTTPException(status_code=400, detail="Invalid upload path")
    return target


@router.post("/api/predict")
async def predict_image(
    file: UploadFile = File(...),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Standard prediction endpoint for single image upload."""
    import src.main as app_ctx

    resolve_request_scope(authorization, x_household_id, db)

    if app_ctx.predictor is None:
        raise HTTPException(status_code=503, detail="Model not loaded")

    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="File provided is not an image.")

    try:
        content = await file.read()
        file_location = _safe_upload_path(app_ctx.UPLOAD_DIR, prefix="temp")
        with open(file_location, "wb") as buffer:
            buffer.write(content)

        result = app_ctx.predictor.predict_single(file_location)

        return {
            "prediction": result["prediction"],
            "confidence": result["confidence"],
            "recommendation": result["recommendation"],
            "detected_object": result["detected_object"],
            "rotten_percent": result["rotten_percent"],
            "image_path": f"/uploads/{os.path.basename(file_location)}",
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"status": "error", "message": str(e)}


@router.get("/api/v1/proposals/pending")
async def get_pending_proposals(
    household_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Retrieves items detected by IoT hardware camera that need user review/confirmation."""
    import src.main as app_ctx

    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)
    return app_ctx.scan_service.get_pending_proposals_for_household(effective_hh, db=db)


@router.post("/api/v1/scans")
async def create_scan_proposal(
    file: UploadFile = File(...),
    household_id: str = Form(DEFAULT_HOUSEHOLD_ID),
    produce_hint: Optional[str] = Form(None),
    mode: str = Form("auto"),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """
    Step 1 of Two-Step Scan Flow.
    Ingests photo, sanitizes, runs calibrated perception and FoodKeeper shelf-life estimation.
    Supports single produce item or multi-item shelf detection.
    """
    import src.main as app_ctx

    user_id, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file is not an image.")

    content = await file.read()
    proposal = app_ctx.scan_service.create_scan_proposal(
        db=db,
        household_id=effective_hh,
        user_id=user_id,
        image_bytes=content,
        filename=file.filename or "scan.jpg",
        produce_hint=produce_hint,
        predictor=app_ctx.predictor,
        mode=mode,
    )
    return proposal


@router.post("/api/v1/scans/{scan_id}/confirm")
async def confirm_scan(
    scan_id: str,
    payload: ConfirmScanPayload,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """
    Step 2 of Two-Step Scan Flow.
    User reviews/edits proposals and submits confirmation.
    Transactionally commits food items to inventory and emits audit events.
    """
    import src.main as app_ctx

    user_id, effective_hh = resolve_request_scope(authorization, x_household_id or payload.household_id, db)

    committed_items = app_ctx.scan_service.confirm_scan(
        db=db,
        household_id=effective_hh,
        user_id=user_id,
        scan_id=scan_id,
        confirmed_items=payload.items,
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
                "expiration_date": it.expiry_date.isoformat() if it.expiry_date else None,
            }
            for it in committed_items
        ],
    }
