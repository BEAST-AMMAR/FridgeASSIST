"""Packaged Goods, Barcode Lookup & Expiry Date OCR Router."""

from datetime import date, datetime, timedelta
from typing import Optional
from fastapi import APIRouter, Depends, File, Header, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.services.auth_service import DEFAULT_HOUSEHOLD_ID, resolve_request_scope
from src.repositories.item_repository import ItemRepository

router = APIRouter(tags=["packages"])


class AddPackageItemPayload(BaseModel):
    household_id: str = DEFAULT_HOUSEHOLD_ID
    name: str
    brand: Optional[str] = None
    category: Optional[str] = "packaged_goods"
    location: str = "fridge"
    quantity: float = 1.0
    unit: str = "item"
    barcode: Optional[str] = None
    expiration_date: Optional[str] = None
    expiry_source: str = "package_label"
    foodkeeper_category: Optional[str] = None


@router.post("/api/v1/packages/scan-barcode")
async def scan_package_barcode(
    file: UploadFile = File(...),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """
    Decodes UPC/EAN barcode from uploaded image and retrieves metadata from
    Open Food Facts (with local offline fallback catalog).
    """
    import src.main as app_ctx

    resolve_request_scope(authorization, x_household_id, db)

    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file is not an image.")
    content = await file.read()
    barcode_res = app_ctx.package_scanner.scan_barcode_from_image(content)
    if not barcode_res.get("found"):
        return {
            "found": False,
            "message": "No barcode detected. Ensure barcode is clear and well-lit, or enter manually.",
        }

    barcode = barcode_res["barcode"]
    product_res = app_ctx.package_scanner.lookup_product(barcode)
    return {
        "found": True,
        "barcode": barcode,
        "format": barcode_res.get("type"),
        "product": product_res,
    }


@router.post("/api/v1/packages/scan-expiry-ocr")
async def scan_package_expiry_ocr(
    file: UploadFile = File(...),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Extracts printed expiration date from food packaging label using OCR and regex heuristics."""
    import src.main as app_ctx

    resolve_request_scope(authorization, x_household_id, db)

    if not (file.content_type or "").startswith("image/"):
        raise HTTPException(status_code=400, detail="Uploaded file is not an image.")
    content = await file.read()
    return app_ctx.package_scanner.extract_expiry_date(content)


@router.post("/api/v1/packages/add")
async def add_packaged_item(
    payload: AddPackageItemPayload,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """
    Commits a packaged grocery item to the inventory with verified barcode and expiration date.
    Calculates initial status (ok, expiring_soon, expired) based on expiry date.
    """
    import src.main as app_ctx

    user_id, household_id = resolve_request_scope(authorization, x_household_id or payload.household_id, db)

    parsed_expiry: Optional[date] = None
    if payload.expiration_date:
        try:
            parsed_expiry = date.fromisoformat(payload.expiration_date[:10])
        except Exception:
            try:
                dt = datetime.strptime(payload.expiration_date[:10], "%Y-%m-%d")
                parsed_expiry = dt.date()
            except Exception:
                pass

    expiry_source = payload.expiry_source
    if not parsed_expiry:
        shelf_days = app_ctx.shelf_life_engine.estimate_shelf_life(
            payload.foodkeeper_category or payload.name,
            payload.location,
        )
        parsed_expiry = date.today() + timedelta(days=shelf_days)
        expiry_source = "foodkeeper"

    today = date.today()
    days_left = (parsed_expiry - today).days
    if days_left < 0:
        item_status = "expired"
    elif days_left <= 2:
        item_status = "expiring_soon"
    else:
        item_status = "ok"

    display_name = payload.name
    if payload.brand and payload.brand.lower() not in display_name.lower():
        display_name = f"{payload.brand} {payload.name}"

    repo = ItemRepository(db)
    created = repo.create_item(
        household_id=household_id,
        name=display_name,
        category=payload.category or "packaged_goods",
        quantity=payload.quantity,
        unit=payload.unit,
        location=payload.location,
        expiration_date=parsed_expiry,
        expiry_source=expiry_source,
        reference_id=payload.barcode,
        status=item_status,
        confidence=1.0 if expiry_source == "package_label" else 0.85,
        actor_user_id=user_id,
    )

    if item_status in ["expired", "expiring_soon"]:
        app_ctx.alert_engine.evaluate_household(db, household_id, today)
        alert_level = "danger" if item_status == "expired" else "warning"
        msg = f"{display_name} expires in {days_left} days." if days_left >= 0 else f"{display_name} expired {abs(days_left)} days ago!"
        app_ctx.notifier.add_alert(
            title=f"Packaged Item {item_status.replace('_', ' ').title()}",
            message=msg,
            level=alert_level,
        )

    return {
        "status": "success",
        "item": {
            "id": created.id,
            "household_id": created.household_id,
            "name": created.name,
            "category": created.category,
            "quantity": created.qty,
            "unit": created.unit,
            "location": created.location,
            "expiration_date": created.expiry_date.isoformat() if created.expiry_date else None,
            "expiry_source": created.expiry_source,
            "reference_id": created.reference_id,
            "status": created.status,
        },
    }
