"""
FridgeASSIST 2.0 — Phase 2 Engines Verification Suite
Tests:
- Calibrator Temperature Scaling & Asymmetric Thresholds
- Honest Abstention Band ("not_sure")
- ECE (Expected Calibration Error) computation
- ShelfLifeEngine Regional Produce Alias Matching (FoodKeeper)
- Conservative Expiry Date Math & Cooked Leftover Rules
- Monotonic Status Progression (OK -> EXPIRING -> EXPIRED)
- Visual Spoilage Precedence over Calendar Dates
- AlertEngine Idempotency & Deduplication
- Quiet Hours Evaluation
"""

import pytest
from datetime import date, timedelta, time
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.db.session import Base
from src.db.models import Household, FoodItem, Alert
from src.ml.domain_types import FreshLabel, Location, ItemStatus, ConfidenceWord
from src.ml.calibration import Calibrator, compute_ece, get_confidence_word
from src.ml.shelf_life_engine import ShelfLifeEngine
from src.ml.alert_engine import AlertEngine, is_in_quiet_hours

@pytest.fixture
def db_session():
    engine = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)

def test_calibrator_asymmetric_abstention_band():
    """Verify asymmetric thresholds produce fresh, spoiled, and honest not_sure."""
    calib = Calibrator(default_tau_high=0.75, default_tau_low=0.25)

    # 1. Strong positive logit -> looks_spoiled
    assess_spoiled = calib.assess_freshness(logit=3.0)
    assert assess_spoiled.label == FreshLabel.SPOILED
    assert assess_spoiled.p_spoiled > 0.75
    assert assess_spoiled.confidence_word in (ConfidenceWord.SURE, ConfidenceWord.LIKELY)

    # 2. Strong negative logit -> looks_fresh
    assess_fresh = calib.assess_freshness(logit=-3.0)
    assert assess_fresh.label == FreshLabel.FRESH
    assert assess_fresh.p_spoiled < 0.25
    assert assess_fresh.confidence_word in (ConfidenceWord.SURE, ConfidenceWord.LIKELY)

    # 3. Near-zero ambiguous logit -> honest abstention ('not_sure')
    assess_unsure = calib.assess_freshness(logit=0.1)
    assert assess_unsure.label == FreshLabel.UNSURE
    assert 0.25 <= assess_unsure.p_spoiled <= 0.75
    assert assess_unsure.confidence_word == ConfidenceWord.NOT_SURE

def test_confidence_word_mapping():
    assert get_confidence_word(0.95) == ConfidenceWord.SURE
    assert get_confidence_word(0.05) == ConfidenceWord.SURE
    assert get_confidence_word(0.80) == ConfidenceWord.LIKELY
    assert get_confidence_word(0.20) == ConfidenceWord.LIKELY
    assert get_confidence_word(0.65) == ConfidenceWord.GUESS
    assert get_confidence_word(0.35) == ConfidenceWord.GUESS
    assert get_confidence_word(0.50) == ConfidenceWord.NOT_SURE

def test_compute_ece():
    # Perfectly calibrated predictions
    probs = [0.1, 0.2, 0.8, 0.9]
    labels = [0, 0, 1, 1]
    ece = compute_ece(probs, labels, n_bins=5)
    assert ece <= 0.15

def test_shelflife_regional_alias_matching():
    engine = ShelfLifeEngine()
    
    # "capsicum" -> "Peppers, Bell"
    matched_capsicum = engine.match_item("capsicum")
    assert matched_capsicum is not None
    assert "pepper" in matched_capsicum["name"].lower()

    # "tamatar" -> "Tomatoes"
    matched_tamatar = engine.match_item("tamatar")
    assert matched_tamatar is not None
    assert "tomato" in matched_tamatar["name"].lower()

    # "brinjal" -> "Eggplant"
    matched_brinjal = engine.match_item("brinjal")
    assert matched_brinjal is not None
    assert "eggplant" in matched_brinjal["name"].lower()

def test_shelflife_conservative_expiry_math():
    engine = ShelfLifeEngine()
    anchor = date(2026, 10, 1)

    # Fresh apples in fridge
    expiry, window = engine.estimate_expiry("Apples", anchor_date=anchor, location=Location.FRIDGE)
    assert expiry > anchor
    # Conservative standard uses min_days
    assert expiry == anchor + timedelta(days=window.min_days)

    # Cooked leftovers: strict 3-4 days USDA refrigerated rule
    cooked_expiry, cooked_win = engine.estimate_expiry("Apples", anchor_date=anchor, location=Location.FRIDGE, cooked=True)
    assert (cooked_expiry - anchor).days in (3, 4)

def test_shelflife_status_monotonicity_and_visual_precedence():
    anchor = date(2026, 10, 1)
    expiry = date(2026, 10, 7)

    # 1. Far before expiry -> OK
    assert ShelfLifeEngine.status_of(today=date(2026, 10, 2), expiry_date=expiry) == ItemStatus.OK

    # 2. Within 2-day horizon -> EXPIRING
    assert ShelfLifeEngine.status_of(today=date(2026, 10, 6), expiry_date=expiry, horizon_days=2) == ItemStatus.EXPIRING

    # 3. On expiry date -> EXPIRING
    assert ShelfLifeEngine.status_of(today=date(2026, 10, 7), expiry_date=expiry) == ItemStatus.EXPIRING

    # 4. Past expiry date -> EXPIRED
    assert ShelfLifeEngine.status_of(today=date(2026, 10, 8), expiry_date=expiry) == ItemStatus.EXPIRED

    # 5. Visual spoilage takes precedence even if far before calendar expiry!
    spoiled_early = ShelfLifeEngine.status_of(
        today=date(2026, 10, 2),
        expiry_date=expiry,
        latest_assessment_label=FreshLabel.SPOILED
    )
    assert spoiled_early == ItemStatus.VISUAL_SPOILED

def test_alert_engine_idempotent_deduplication(db_session):
    h = Household(name="AlertHH", quiet_start="22:00", quiet_end="07:00", expiring_days=2)
    db_session.add(h)
    db_session.commit()

    # Create items with expiring and spoiled states
    item1 = FoodItem(
        household_id=h.id,
        name="Tomatoes",
        status=ItemStatus.VISUAL_SPOILED.value,
        expiry_date=date(2026, 10, 15)
    )
    item2 = FoodItem(
        household_id=h.id,
        name="Milk",
        status=ItemStatus.OK.value,
        expiry_date=date(2026, 10, 2)  # Expiring today
    )
    db_session.add_all([item1, item2])
    db_session.commit()

    run_date = date(2026, 10, 2)

    # First run on run_date: generates 2 new alerts
    res1 = AlertEngine.evaluate_household(db_session, h.id, today=run_date, current_time_str="14:00")
    assert res1["new_count"] == 2
    assert res1["skipped_duplicates"] == 0
    assert res1["quiet_hours"] is False

    # Second run on same run_date (simulating 10-minute cron interval): generates 0 duplicates!
    res2 = AlertEngine.evaluate_household(db_session, h.id, today=run_date, current_time_str="14:10")
    assert res2["new_count"] == 0
    assert res2["skipped_duplicates"] == 2

    # Total alerts in database remains exactly 2
    total_alerts = db_session.query(Alert).filter(Alert.household_id == h.id).count()
    assert total_alerts == 2

def test_quiet_hours_detection():
    # Overnight quiet hours: 22:00 to 07:00
    assert is_in_quiet_hours(time(23, 30), "22:00", "07:00") is True
    assert is_in_quiet_hours(time(1, 0), "22:00", "07:00") is True
    assert is_in_quiet_hours(time(6, 45), "22:00", "07:00") is True
    assert is_in_quiet_hours(time(7, 0), "22:00", "07:00") is False
    assert is_in_quiet_hours(time(12, 0), "22:00", "07:00") is False
    assert is_in_quiet_hours(time(21, 59), "22:00", "07:00") is False
