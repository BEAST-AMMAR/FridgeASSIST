from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
from sqlalchemy.orm import Session
from src.db.models import FoodItem, ItemEvent, utc_now

class ConcurrencyConflictError(Exception):
    """Raised when an update fails due to a version mismatch (optimistic lock conflict)."""
    pass

class ItemNotFoundError(Exception):
    """Raised when an item is not found within the specified household."""
    pass

def add_food_item(
    db: Session,
    household_id: str,
    name: str,
    category: str = "produce",
    qty: float = 1.0,
    unit: str = "pcs",
    location: str = "fridge",
    expiry_date: Optional[datetime] = None,
    expiry_source: str = "estimate",
    reference_id: Optional[str] = None,
    status: str = "ok",
    confidence: Optional[float] = None,
    image_url: Optional[str] = None,
    actor_user_id: Optional[str] = None
) -> FoodItem:
    """Create a new food item within a household and log the 'added' event."""
    item = FoodItem(
        household_id=household_id,
        name=name,
        category=category,
        qty=qty,
        unit=unit,
        location=location,
        expiry_date=expiry_date,
        expiry_source=expiry_source,
        reference_id=reference_id,
        status=status,
        confidence=confidence,
        image_url=image_url,
        version=1,
        created_at=utc_now(),
        updated_at=utc_now()
    )
    db.add(item)
    db.flush()

    event = ItemEvent(
        item_id=item.id,
        type="added",
        actor_user_id=actor_user_id,
        meta={"initial_status": status, "qty": qty, "location": location},
        ts=utc_now()
    )
    db.add(event)
    db.commit()
    db.refresh(item)
    return item

def get_food_item(db: Session, household_id: str, item_id: str) -> FoodItem:
    """Retrieve an item strictly within the specified household (IDOR safe)."""
    item = db.query(FoodItem).filter(
        FoodItem.id == item_id,
        FoodItem.household_id == household_id
    ).first()
    if not item:
        raise ItemNotFoundError(f"Item {item_id} not found in household {household_id}")
    return item

def list_food_items(
    db: Session, 
    household_id: str, 
    status: Optional[str] = None,
    location: Optional[str] = None
) -> List[FoodItem]:
    """List all food items in a household with optional status/location filters."""
    query = db.query(FoodItem).filter(FoodItem.household_id == household_id)
    if status:
        query = query.filter(FoodItem.status == status)
    if location:
        query = query.filter(FoodItem.location == location)
    return query.order_by(FoodItem.created_at.desc()).all()

def update_food_item(
    db: Session,
    household_id: str,
    item_id: str,
    expected_version: int,
    updates: Dict[str, Any],
    actor_user_id: Optional[str] = None
) -> FoodItem:
    """
    Update a food item using optimistic concurrency control.
    Fails with ConcurrencyConflictError if expected_version does not match current DB version.
    """
    item = db.query(FoodItem).filter(
        FoodItem.id == item_id,
        FoodItem.household_id == household_id
    ).first()
    if not item:
        raise ItemNotFoundError(f"Item {item_id} not found in household {household_id}")

    if item.version != expected_version:
        raise ConcurrencyConflictError(
            f"Version conflict on item {item_id}: expected {expected_version}, current {item.version}"
        )

    # Apply updates
    for field, value in updates.items():
        if hasattr(item, field) and field not in ("id", "household_id", "version", "created_at"):
            setattr(item, field, value)

    item.version += 1
    item.updated_at = utc_now()

    event = ItemEvent(
        item_id=item.id,
        type="updated",
        actor_user_id=actor_user_id,
        meta={"new_version": item.version, "updated_fields": list(updates.keys())},
        ts=utc_now()
    )
    db.add(event)
    db.commit()
    db.refresh(item)
    return item

def delete_food_item(
    db: Session, 
    household_id: str, 
    item_id: str, 
    actor_user_id: Optional[str] = None
) -> None:
    """Delete a food item within a household and log the deletion."""
    item = get_food_item(db, household_id, item_id)
    db.delete(item)
    db.commit()


class ItemRepository:
    """
    Object-oriented repository wrapper for FoodItem operations with household scoping.
    """
    def __init__(self, db: Session):
        self.db = db

    def create_item(
        self,
        household_id: str,
        name: str,
        category: str = "produce",
        quantity: float = 1.0,
        qty: Optional[float] = None,
        unit: str = "item",
        location: str = "fridge",
        expiration_date: Optional[Any] = None,
        expiry_date: Optional[Any] = None,
        expiry_source: str = "estimate",
        reference_id: Optional[str] = None,
        status: str = "ok",
        image_id: Optional[str] = None,
        image_url: Optional[str] = None,
        confidence: Optional[float] = None,
        notes: Optional[str] = None,
        actor_user_id: Optional[str] = None
    ) -> FoodItem:
        final_qty = qty if qty is not None else quantity
        final_expiry = expiry_date or expiration_date

        return add_food_item(
            db=self.db,
            household_id=household_id,
            name=name,
            category=category,
            qty=final_qty,
            unit=unit,
            location=location,
            expiry_date=final_expiry,
            expiry_source=expiry_source,
            reference_id=reference_id,
            status=status,
            confidence=confidence,
            image_url=image_url or (f"/images/{image_id}" if image_id else None),
            actor_user_id=actor_user_id
        )

    def get_item(self, household_id: str, item_id: str) -> FoodItem:
        return get_food_item(self.db, household_id, item_id)

    def list_items(
        self,
        household_id: str,
        status: Optional[str] = None,
        location: Optional[str] = None
    ) -> List[FoodItem]:
        return list_food_items(self.db, household_id, status=status, location=location)

    def update_item(
        self,
        household_id: str,
        item_id: str,
        expected_version: int,
        updates: Dict[str, Any],
        actor_user_id: Optional[str] = None
    ) -> FoodItem:
        return update_food_item(
            self.db,
            household_id,
            item_id,
            expected_version,
            updates,
            actor_user_id=actor_user_id
        )

    def delete_item(self, household_id: str, item_id: str, actor_user_id: Optional[str] = None) -> None:
        delete_food_item(self.db, household_id, item_id, actor_user_id=actor_user_id)
