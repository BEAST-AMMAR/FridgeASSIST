from datetime import date, datetime, timedelta, time
from typing import List, Dict, Tuple, Optional, Any
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from src.db.models import Household, FoodItem, Alert, utc_now
from .domain_types import ItemStatus, FreshLabel

def parse_time_str(t_str: str) -> time:
    """Parse 'HH:MM' string into time object."""
    try:
        parts = t_str.split(":")
        return time(int(parts[0]), int(parts[1]))
    except Exception:
        return time(22, 0)

def is_in_quiet_hours(current_t: time, quiet_start: str = "22:00", quiet_end: str = "07:00") -> bool:
    """
    Check if current_t falls in quiet hours.
    Handles overnight spans (e.g., 22:00 to 07:00).
    """
    start = parse_time_str(quiet_start)
    end = parse_time_str(quiet_end)

    if start > end:
        # Spans midnight (e.g. 22:00 -> 07:00)
        return current_t >= start or current_t < end
    else:
        # Same day span (e.g. 13:00 -> 15:00)
        return start <= current_t < end

class AlertEngine:
    """
    Idempotent Alert Engine for household food inventory.
    Evaluates expiration and visual spoilage rules, preventing duplicate
    alerts on identical calendar dates via unique database constraints.
    """
    @staticmethod
    def evaluate_item_rules(item: FoodItem, today: date, expiring_days: int = 2) -> List[Tuple[str, str, str, str]]:
        """
        Evaluate alert rules for a single item.
        Returns list of tuples: (rule_name, level, title, message)
        """
        results = []

        # Rule 1: Visual spoilage
        if item.status == ItemStatus.VISUAL_SPOILED.value:
            results.append((
                "visual_spoiled",
                "danger",
                f"Visual Spoilage Detected: {item.name}",
                f"Your {item.name} has visual signs of spoiling. Inspect and discard if necessary."
            ))

        # Rule 2: Expired
        elif item.expiry_date and today > item.expiry_date:
            results.append((
                "expired",
                "danger",
                f"Expired Item: {item.name}",
                f"Your {item.name} passed its estimated storage date on {item.expiry_date}."
            ))

        # Rule 3: Expiring soon
        elif item.expiry_date and today >= item.expiry_date - timedelta(days=expiring_days):
            days_left = (item.expiry_date - today).days
            day_text = "today" if days_left == 0 else (f"in {days_left} day" if days_left == 1 else f"in {days_left} days")
            results.append((
                "expiring_soon",
                "warning",
                f"Expiring Soon: {item.name}",
                f"Your {item.name} is estimated to expire {day_text} ({item.expiry_date}). Plan to consume soon."
            ))

        return results

    @classmethod
    def evaluate_household(
        cls,
        db: Session,
        household_id: str,
        today: date,
        current_time_str: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Scan a household's active inventory, evaluate rules, and idempotently persist alerts.
        Returns dict summarizing new alerts, duplicates skipped, and quiet hours state.
        """
        household = db.query(Household).filter(Household.id == household_id).first()
        if not household:
            return {"alerts": [], "new_count": 0, "skipped_duplicates": 0, "quiet_hours": False}

        # Check quiet hours
        if current_time_str:
            curr_t = parse_time_str(current_time_str)
        else:
            curr_t = datetime.now().time()

        in_quiet = is_in_quiet_hours(curr_t, household.quiet_start, household.quiet_end)

        active_items = db.query(FoodItem).filter(
            FoodItem.household_id == household_id,
            FoodItem.status.in_([
                ItemStatus.OK.value,
                ItemStatus.EXPIRING.value,
                ItemStatus.VISUAL_SPOILED.value
            ])
        ).all()

        new_alerts = []
        skipped_count = 0

        for item in active_items:
            triggered = cls.evaluate_item_rules(item, today, expiring_days=household.expiring_days)
            for rule_name, level, title, message in triggered:
                # Check for existing alert on (item_id, rule, local_date)
                existing = db.query(Alert).filter(
                    Alert.item_id == item.id,
                    Alert.rule == rule_name,
                    Alert.local_date == today
                ).first()

                if existing:
                    skipped_count += 1
                    continue

                try:
                    alert = Alert(
                        household_id=household_id,
                        item_id=item.id,
                        rule=rule_name,
                        local_date=today,
                        level=level,
                        title=title,
                        message=message,
                        created_at=utc_now()
                    )
                    db.add(alert)
                    db.commit()
                    db.refresh(alert)
                    new_alerts.append(alert)
                except IntegrityError:
                    db.rollback()
                    skipped_count += 1

        return {
            "alerts": new_alerts,
            "new_count": len(new_alerts),
            "skipped_duplicates": skipped_count,
            "quiet_hours": in_quiet
        }

    @classmethod
    def evaluate_item(
        cls,
        db: Session,
        item: FoodItem,
        current_date: Optional[date] = None
    ) -> List[Alert]:
        """
        Evaluate and persist alerts for a single item idempotently.
        """
        today = current_date or date.today()
        triggered = cls.evaluate_item_rules(item, today)
        created_alerts = []

        for rule_name, level, title, message in triggered:
            existing = db.query(Alert).filter(
                Alert.item_id == item.id,
                Alert.rule == rule_name,
                Alert.local_date == today
            ).first()
            if not existing:
                try:
                    alert = Alert(
                        household_id=item.household_id,
                        item_id=item.id,
                        rule=rule_name,
                        local_date=today,
                        level=level,
                        title=title,
                        message=message,
                        created_at=utc_now()
                    )
                    db.add(alert)
                    db.flush()
                    created_alerts.append(alert)
                except IntegrityError:
                    db.rollback()

        return created_alerts
