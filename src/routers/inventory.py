"""Inventory & Watchdog Router."""

from datetime import date, datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Form, Header
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.db.models import FoodItem
from src.services.auth_service import DEFAULT_HOUSEHOLD_ID, resolve_request_scope
from src.repositories.item_repository import ItemRepository

router = APIRouter(tags=["inventory"])


@router.get("/api/inventory")
async def get_inventory(
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    household_id: Optional[str] = None,
    db: Session = Depends(get_db),
):
    """Fetches household inventory with full shelf-life metadata and backward compatibility."""
    import src.main as app_ctx

    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    db_items = (
        db.query(FoodItem)
        .filter(FoodItem.household_id == effective_hh)
        .order_by(FoodItem.created_at.desc())
        .all()
    )

    today = date.today()
    result = []
    for it in db_items:
        days_left = (it.expiry_date - today).days if it.expiry_date else None
        result.append({
            "id": it.id,
            "name": it.name,
            "status": "Rotten" if it.status == "visual_spoiled" else ("Expiring" if it.status == "expiring_soon" else "Fresh"),
            "raw_status": it.status,
            "confidence": it.confidence or 0.95,
            "location": it.location,
            "quantity": it.qty,
            "unit": it.unit,
            "expiration_date": it.expiry_date.isoformat() if it.expiry_date else None,
            "days_left": days_left,
            "notes": getattr(it, "notes", None) or f"{it.category} stored in {it.location}",
            "added_at": it.created_at.isoformat() if it.created_at else None,
            "image": it.image_url or (f"/images/{it.image_id}" if hasattr(it, "image_id") and it.image_id else None),
        })

    if result or effective_hh != DEFAULT_HOUSEHOLD_ID:
        return result
    return app_ctx.notifier.get_inventory()


@router.post("/api/inventory/add")
async def add_to_inventory(
    name: str = Form(...),
    status: str = Form(...),
    confidence: float = Form(1.0),
    image_url: Optional[str] = Form(None),
    household_id: str = Form(DEFAULT_HOUSEHOLD_ID),
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Add item to inventory manually (scoped to authorized household)."""
    import src.main as app_ctx

    user_id, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    item = app_ctx.notifier.add_item(name, confidence, status, image_url)

    try:
        repo = ItemRepository(db)
        repo.create_item(
            household_id=effective_hh,
            name=name,
            location="fridge",
            quantity=1.0,
            unit="item",
            status=status.lower(),
            expiration_date=date.today(),
            actor_user_id=user_id,
        )
    except Exception as e:
        print(f"[WARN] Error saving to db: {e}")

    return item


@router.delete("/api/inventory/{item_id}")
async def delete_item(
    item_id: str,
    household_id: str = DEFAULT_HOUSEHOLD_ID,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Soft deletes or removes inventory item strictly within authorized household."""
    import src.main as app_ctx

    user_id, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    try:
        repo = ItemRepository(db)
        repo.delete_item(household_id=effective_hh, item_id=item_id, actor_user_id=user_id)
    except Exception:
        pass

    try:
        app_ctx.notifier.remove_item(int(item_id))
    except (ValueError, TypeError):
        pass

    return {"status": "deleted"}


@router.post("/api/v1/watchdog/run")
async def trigger_watchdog(
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Manually triggers the autonomous watchdog to evaluate expiration & spoilage alerts."""
    import src.main as app_ctx

    resolve_request_scope(authorization, x_household_id, db)
    summary = app_ctx.run_watchdog_now(db)
    return {"status": "success", "executed_at": datetime.now(timezone.utc).isoformat(), "summary": summary}
