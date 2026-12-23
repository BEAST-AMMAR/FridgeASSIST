"""Cryptographic IoT Device Gateway & Legacy IoT Router."""

import os
import re
import uuid
from typing import Optional
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Request, UploadFile
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.services.auth_service import DEFAULT_HOUSEHOLD_ID, resolve_request_scope

router = APIRouter(tags=["iot"])


def _safe_iot_upload_path(upload_dir: str, device_id: str) -> str:
    """Sanitizes device_id and enforces strict containment within upload_dir (SEC-03)."""
    safe_dev = re.sub(r"[^a-zA-Z0-9_-]", "_", device_id or "unknown")[:32]
    safe_name = f"iot_{safe_dev}_{uuid.uuid4().hex}.jpg"
    real_root = os.path.realpath(upload_dir)
    target = os.path.realpath(os.path.join(real_root, safe_name))
    if os.path.commonpath([real_root, target]) != real_root:
        raise HTTPException(status_code=400, detail="Invalid upload path")
    return target


@router.post("/iot/v1/captures")
async def iot_capture(
    request: Request,
    file: UploadFile = File(...),
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
    x_nonce: Optional[str] = Header(None, alias="X-Nonce"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    db: Session = Depends(get_db),
):
    """
    Authenticated IoT Camera Capture Endpoint (ESP32-CAM).
    Verifies HMAC-SHA256 signature, strips EXIF, and runs autonomous zero-permission
    inventory logging & categorization.
    """
    import src.main as app_ctx

    content = await file.read()
    device = app_ctx.device_gateway.verify_request(
        db=db,
        device_id=x_device_id,
        timestamp_str=x_timestamp,
        nonce=x_nonce,
        signature=x_signature,
        payload_bytes=content,
    )

    process_result = app_ctx.scan_service.auto_process_capture(
        db=db,
        household_id=device.household_id,
        device_name=device.name,
        image_bytes=content,
        filename=file.filename or "capture.jpg",
        predictor=app_ctx.predictor,
    )

    visual_status = process_result.get("visual_status", "not_sure")
    confidence = process_result.get("confidence", 0.5)
    confidence_word = process_result.get("confidence_word", "not_sure")

    if process_result.get("action") == "auto_logged" and visual_status == "looks_spoiled":
        app_ctx.notifier.add_alert(
            title=f"Device {device.name} Spoilage Alert",
            message=f"Camera detected {process_result.get('item_name')} that looks visually spoiled ({confidence_word} confidence).",
            level="danger",
        )
    elif process_result.get("action") == "needs_review":
        app_ctx.notifier.add_alert(
            title=f"Device {device.name}: Review Needed",
            message="New produce detected on shelf with low confidence. Tap dashboard to confirm.",
            level="warning",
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
        "result": process_result,
    }


@router.post("/iot/v1/heartbeat")
async def iot_heartbeat(
    request: Request,
    x_device_id: Optional[str] = Header(None, alias="X-Device-Id"),
    x_timestamp: Optional[str] = Header(None, alias="X-Timestamp"),
    x_nonce: Optional[str] = Header(None, alias="X-Nonce"),
    x_signature: Optional[str] = Header(None, alias="X-Signature"),
    db: Session = Depends(get_db),
):
    """Authenticated Heartbeat endpoint for IoT devices."""
    import src.main as app_ctx

    body_bytes = await request.body()
    device = app_ctx.device_gateway.verify_request(
        db=db,
        device_id=x_device_id,
        timestamp_str=x_timestamp,
        nonce=x_nonce,
        signature=x_signature,
        payload_bytes=body_bytes,
    )
    return {
        "status": "ok",
        "device_id": device.id,
        "last_seen_at": device.last_seen_at.isoformat() if device.last_seen_at else None,
    }


@router.post("/api/v1/devices")
async def register_device(
    household_id: str = Form(DEFAULT_HOUSEHOLD_ID),
    name: str = Form(...),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Registers a new IoT camera for an authorized household and returns pre-shared secret."""
    import src.main as app_ctx

    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)
    device, secret = app_ctx.device_gateway.register_device(db, effective_hh, name)
    return {
        "id": device.id,
        "household_id": device.household_id,
        "name": device.name,
        "secret": secret,
        "active": device.active,
    }


@router.post("/api/iot/upload")
async def legacy_iot_upload(
    file: UploadFile = File(...),
    device_id: str = Form("unknown"),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Legacy IoT endpoint with scope enforcement and path-traversal protection."""
    import src.main as app_ctx

    resolve_request_scope(authorization, x_household_id, db)

    if app_ctx.predictor is None:
        return {"status": "error", "message": "Model not ready"}

    try:
        file_path = _safe_iot_upload_path(app_ctx.UPLOAD_DIR, device_id)
        content = await file.read()
        with open(file_path, "wb") as buffer:
            buffer.write(content)

        result = app_ctx.predictor.predict_single(file_path)
        is_rotten = result["prediction"].lower() == "rotten"
        confidence = result["confidence"]

        if is_rotten and confidence > 0.8:
            app_ctx.notifier.add_alert(
                "IoT Monitor Alert",
                f"Camera detected a Rotten item! Confidence: {confidence:.0%}. Check the fridge.",
                "danger",
            )

        return {
            "status": "processed",
            "prediction": result["prediction"],
            "confidence": confidence,
        }
    except HTTPException:
        raise
    except Exception as e:
        return {"status": "error", "message": str(e)}
