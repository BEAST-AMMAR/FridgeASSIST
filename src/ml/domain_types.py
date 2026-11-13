from enum import Enum
from typing import Optional, Literal
from datetime import datetime, date, timezone
from pydantic import BaseModel, Field

class FreshLabel(str, Enum):
    FRESH = "looks_fresh"
    SPOILED = "looks_spoiled"
    UNSURE = "not_sure"
    NOT_APPLICABLE = "not_applicable"

class Location(str, Enum):
    FRIDGE = "fridge"
    FREEZER = "freezer"
    PANTRY = "pantry"
    OTHER = "other"

class ItemStatus(str, Enum):
    OK = "ok"
    EXPIRING = "expiring_soon"
    EXPIRED = "expired"
    VISUAL_SPOILED = "looks_spoiled"
    CONSUMED = "consumed"
    DISCARDED = "discarded"

class ConfidenceWord(str, Enum):
    SURE = "sure"
    LIKELY = "likely"
    GUESS = "guess"
    NOT_SURE = "not_sure"

class Assessment(BaseModel):
    label: FreshLabel
    p_spoiled: Optional[float] = Field(None, ge=0.0, le=1.0, description="Calibrated P(spoiled)")
    confidence_word: ConfidenceWord
    model_version: str = "v2.0.0"
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @property
    def confidence(self) -> float:
        if self.p_spoiled is None:
            return 0.5
        return max(self.p_spoiled, 1.0 - self.p_spoiled)

    @property
    def recommendation(self) -> str:
        if self.label == FreshLabel.FRESH:
            return "Visually fresh. Visual indicator only."
        elif self.label == FreshLabel.SPOILED:
            return "Visually spoiled. Inspect closely before use."
        else:
            return "Not sure. Inspect produce carefully."

class ShelfWindow(BaseModel):
    min_days: Optional[int] = None
    max_days: Optional[int] = None
    source: str = "foodkeeper"
    tips: Optional[str] = None
