"""
FridgeASSIST 2.0 — Phase 1 Foundation & Security Verification Suite
Tests:
- Password hashing & verification
- JWT generation & refresh token rotation
- Token family revocation on reuse detection (replay defense)
- Multi-tenant household scoping & IDOR prevention
- Optimistic concurrency control (version increments & conflict errors)
- Image sanitization (EXIF stripping, size limits, magic bytes check)
"""

import io
import pytest
from datetime import datetime, timezone
from PIL import Image
from PIL.ExifTags import TAGS
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from src.db.session import Base
from src.db.models import User, Household
from src.services.auth_service import (
    hash_password, verify_password, create_access_token, 
    create_refresh_token, rotate_refresh_token
)
from src.repositories.household_repository import create_household, is_household_member
from src.repositories.item_repository import (
    add_food_item, get_food_item, list_food_items, update_food_item, 
    ConcurrencyConflictError, ItemNotFoundError
)
from src.services.image_service import (
    sanitize_and_store_image, InvalidImageError, ImageTooLargeError
)

# In-memory SQLite for isolated test execution
TEST_DATABASE_URL = "sqlite:///:memory:"

@pytest.fixture
def db_session():
    engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
    Base.metadata.create_all(bind=engine)
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db = TestingSessionLocal()
    try:
        yield db
    finally:
        db.close()
        Base.metadata.drop_all(bind=engine)

def test_password_hashing():
    raw_pwd = "SuperSecretPassword123!"
    hashed = hash_password(raw_pwd)
    assert hashed != raw_pwd
    assert verify_password(raw_pwd, hashed) is True
    assert verify_password("WrongPassword!", hashed) is False

def test_jwt_access_and_refresh_tokens(db_session):
    user = User(email="test@fridgeassist.org", password_hash=hash_password("pwd"), display_name="Tester")
    db_session.add(user)
    db_session.commit()

    token = create_access_token({"sub": user.id, "email": user.email})
    assert isinstance(token, str) and len(token) > 20

    raw_refresh, db_refresh = create_refresh_token(db_session, user.id)
    assert raw_refresh.startswith("fr_ref_")
    assert db_refresh.revoked_at is None

def test_refresh_token_rotation_and_theft_prevention(db_session):
    user = User(email="rotate@fridgeassist.org", password_hash=hash_password("pwd"), display_name="Rotator")
    db_session.add(user)
    db_session.commit()

    # 1. Initial token
    raw_token_1, db_token_1 = create_refresh_token(db_session, user.id)
    fam_id = db_token_1.family_id

    # 2. Legitimate rotation: Token 1 -> Token 2
    new_access, raw_token_2, db_token_2 = rotate_refresh_token(db_session, raw_token_1)
    assert db_token_2.family_id == fam_id
    assert db_token_1.revoked_at is not None

    # 3. Token reuse attack: Attacker tries to use already-revoked Token 1
    with pytest.raises(Exception) as excinfo:
        rotate_refresh_token(db_session, raw_token_1)
    assert "reuse detected" in str(excinfo.value.detail).lower()

    # Verify that Token 2 was also invalidated due to family compromise!
    db_session.refresh(db_token_2)
    assert db_token_2.revoked_at is not None

def test_household_scoping_and_idor_prevention(db_session):
    user1 = User(email="user1@example.com", password_hash="h1", display_name="User 1")
    user2 = User(email="user2@example.com", password_hash="h2", display_name="User 2")
    db_session.add_all([user1, user2])
    db_session.commit()

    h1 = create_household(db_session, user1, "Household 1")
    h2 = create_household(db_session, user2, "Household 2")

    # Add item to Household 1
    item1 = add_food_item(db_session, h1.id, name="Apples", qty=4.0)

    # Retrieval in Household 1 succeeds
    fetched = get_food_item(db_session, h1.id, item1.id)
    assert fetched.name == "Apples"

    # IDOR test: User 2 / Household 2 tries to access Household 1's item -> Must fail!
    with pytest.raises(ItemNotFoundError):
        get_food_item(db_session, h2.id, item1.id)

def test_optimistic_locking_concurrency_conflict(db_session):
    user = User(email="concurrency@example.com", password_hash="h", display_name="ConcUser")
    db_session.add(user)
    db_session.commit()
    h = create_household(db_session, user, "ConcHousehold")

    item = add_food_item(db_session, h.id, name="Milk", qty=1.0)
    assert item.version == 1

    # Update with expected_version = 1 succeeds and bumps to version 2
    updated = update_food_item(db_session, h.id, item.id, expected_version=1, updates={"qty": 2.0})
    assert updated.version == 2
    assert updated.qty == 2.0

    # Stale update with expected_version = 1 must fail with ConcurrencyConflictError!
    with pytest.raises(ConcurrencyConflictError):
        update_food_item(db_session, h.id, item.id, expected_version=1, updates={"qty": 3.0})

def test_image_sanitization_and_exif_strip(db_session):
    h = Household(name="ImageHH")
    db_session.add(h)
    db_session.commit()

    # Create an image in memory with simulated EXIF metadata
    img = Image.new("RGB", (100, 100), color=(255, 0, 0))
    buffer = io.BytesIO()
    exif = img.getexif()
    exif[0x010E] = "Sensitive User Notes"  # ImageDescription tag
    img.save(buffer, format="JPEG", exif=exif)
    raw_with_exif = buffer.getvalue()

    # Sanitize and store
    stored_img, storage_key = sanitize_and_store_image(db_session, h.id, raw_with_exif)
    assert stored_img.size_bytes > 0
    assert len(stored_img.sha256) == 64

    # Verify that stored image has zero EXIF tags
    from src.services.image_service import STORAGE_ROOT
    import os
    saved_path = os.path.join(STORAGE_ROOT, storage_key)
    with Image.open(saved_path) as checked_img:
        saved_exif = checked_img.getexif()
        assert len(saved_exif) == 0, "EXIF tags were not stripped!"

def test_image_validation_rejects_malformed_bytes(db_session):
    h = Household(name="MalHH")
    db_session.add(h)
    db_session.commit()

    # Arbitrary binary / text payload
    fake_payload = b"<html><script>alert(1)</script></html>"
    with pytest.raises(InvalidImageError):
        sanitize_and_store_image(db_session, h.id, fake_payload)

def test_image_size_limit_rejection(db_session):
    h = Household(name="SizeHH")
    db_session.add(h)
    db_session.commit()

    # 100 bytes over limit of 50 bytes
    payload = b"\xff\xd8\xff" + b"0" * 100
    with pytest.raises(ImageTooLargeError):
        sanitize_and_store_image(db_session, h.id, payload, max_bytes=50)
