"""Alerts Management Router."""

from datetime import datetime, timezone
from typing import Optional
from fastapi import APIRouter, Depends, Header
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.db.models import Alert
from src.services.auth_service import resolve_request_scope

router = APIRouter(tags=["alerts"])


@router.get("/api/alerts")
async def get_alerts(
    household_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Fetches active alerts from DB and notification manager scoped to household."""
    import src.main as app_ctx

    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)

    db_alerts = (
        db.query(Alert)
        .filter(Alert.household_id == effective_hh, Alert.ack_at.is_(None))
        .order_by(Alert.created_at.desc())
        .limit(20)
        .all()
    )

    if db_alerts:
        return [
            {
                "id": a.id,
                "title": a.title,
                "message": a.message,
                "level": a.level,
                "timestamp": a.created_at.isoformat() if a.created_at else None,
            }
            for a in db_alerts
        ]

    return app_ctx.notifier.get_alerts()


@router.post("/api/alerts/{alert_id}/ack")
async def acknowledge_single_alert(
    alert_id: str,
    household_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Acknowledges an individual alert strictly within the authorized household."""
    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)
    alert = db.query(Alert).filter(Alert.id == alert_id, Alert.household_id == effective_hh).first()
    if alert:
        alert.ack_at = datetime.now(timezone.utc)
        db.commit()
    return {"status": "acknowledged", "alert_id": alert_id}


@router.post("/api/alerts/clear")
async def clear_alerts(
    household_id: Optional[str] = None,
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Clears and dismisses all active alerts for the authorized household."""
    import src.main as app_ctx

    _, effective_hh = resolve_request_scope(authorization, x_household_id or household_id, db)
    app_ctx.notifier.clear_alerts()
    db.query(Alert).filter(
        Alert.household_id == effective_hh,
        Alert.ack_at.is_(None),
    ).update({"ack_at": datetime.now(timezone.utc)})
    db.commit()
    return {"status": "cleared"}
