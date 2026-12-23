import uuid
from datetime import datetime, timezone
from typing import Optional, List, Dict, Any
from sqlalchemy import (
    Column, String, Integer, Float, Boolean, DateTime, Date, 
    ForeignKey, Text, UniqueConstraint, Index, JSON
)
from sqlalchemy.orm import relationship
from .session import Base

def gen_uuid_str() -> str:
    return str(uuid.uuid4())

def utc_now() -> datetime:
    return datetime.now(timezone.utc)

class User(Base):
    __tablename__ = "users"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    email = Column(String(255), unique=True, nullable=False, index=True)
    password_hash = Column(String(255), nullable=False)
    display_name = Column(String(80), nullable=False)
    tz = Column(String(50), nullable=False, default="UTC")
    role = Column(String(20), nullable=False, default="user")  # 'user', 'admin'
    share_for_training = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    deleted_at = Column(DateTime(timezone=True), nullable=True)

    memberships = relationship("HouseholdMember", back_populates="user", cascade="all, delete-orphan")
    refresh_tokens = relationship("RefreshToken", back_populates="user", cascade="all, delete-orphan")

class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    family_id = Column(String(36), nullable=False, index=True)
    token_hash = Column(String(255), unique=True, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True)
    replaced_by = Column(String(36), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    user = relationship("User", back_populates="refresh_tokens")

class Household(Base):
    __tablename__ = "households"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    name = Column(String(80), nullable=False)
    tz = Column(String(50), nullable=False, default="UTC")
    quiet_start = Column(String(10), nullable=False, default="22:00")
    quiet_end = Column(String(10), nullable=False, default="07:00")
    expiring_days = Column(Integer, nullable=False, default=2)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    members = relationship("HouseholdMember", back_populates="household", cascade="all, delete-orphan")
    items = relationship("FoodItem", back_populates="household", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="household", cascade="all, delete-orphan")

class HouseholdMember(Base):
    __tablename__ = "household_members"

    household_id = Column(String(36), ForeignKey("households.id", ondelete="CASCADE"), primary_key=True)
    user_id = Column(String(36), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role = Column(String(20), nullable=False, default="member")  # 'owner', 'member'
    joined_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    household = relationship("Household", back_populates="members")
    user = relationship("User", back_populates="memberships")

class FoodItem(Base):
    __tablename__ = "food_items"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    household_id = Column(String(36), ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    category = Column(String(80), nullable=False, default="produce")
    qty = Column(Float, nullable=False, default=1.0)
    unit = Column(String(20), nullable=False, default="pcs")
    location = Column(String(20), nullable=False, default="fridge")  # 'fridge', 'freezer', 'pantry', 'other'
    purchase_date = Column(Date, nullable=True)
    opened_at = Column(DateTime(timezone=True), nullable=True)
    cooked = Column(Boolean, nullable=False, default=False)
    expiry_date = Column(Date, nullable=True)
    expiry_source = Column(String(40), nullable=False, default="foodkeeper")  # 'foodkeeper', 'user', 'estimate'
    reference_id = Column(String(50), nullable=True)
    status = Column(String(30), nullable=False, default="ok")  # 'ok', 'expiring_soon', 'expired', 'looks_spoiled'
    image_url = Column(String(255), nullable=True)
    confidence = Column(Float, nullable=True)
    version = Column(Integer, nullable=False, default=1)  # Optimistic concurrency lock
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    household = relationship("Household", back_populates="items")
    events = relationship("ItemEvent", back_populates="item", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="item", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_food_items_household_status", "household_id", "status"),
        Index("ix_food_items_expiry", "household_id", "expiry_date"),
    )

class ItemEvent(Base):
    __tablename__ = "item_events"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    item_id = Column(String(36), ForeignKey("food_items.id", ondelete="CASCADE"), nullable=False, index=True)
    type = Column(String(50), nullable=False)  # 'added', 'consumed', 'discarded_spoiled', 'discarded_other', 'moved'
    actor_user_id = Column(String(36), nullable=True)
    meta = Column(JSON, nullable=True)
    ts = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    item = relationship("FoodItem", back_populates="events")

class StoredImage(Base):
    __tablename__ = "images"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    household_id = Column(String(36), ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    storage_key = Column(String(255), unique=True, nullable=False)
    sha256 = Column(String(64), nullable=False, index=True)
    mime_type = Column(String(50), nullable=False, default="image/jpeg")
    size_bytes = Column(Integer, nullable=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
    expires_at = Column(DateTime(timezone=True), nullable=True)

class Alert(Base):
    __tablename__ = "alerts"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    household_id = Column(String(36), ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    item_id = Column(String(36), ForeignKey("food_items.id", ondelete="CASCADE"), nullable=True, index=True)
    rule = Column(String(50), nullable=False)  # 'expiring_soon', 'expired', 'visual_spoiled', 'iot_monitor'
    local_date = Column(Date, nullable=False)  # Local date for idempotent deduplication
    level = Column(String(20), nullable=False, default="info")  # 'info', 'warning', 'danger', 'success'
    title = Column(String(120), nullable=False)
    message = Column(Text, nullable=False)
    ack_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    household = relationship("Household", back_populates="alerts")
    item = relationship("FoodItem", back_populates="alerts")

    __table_args__ = (
        UniqueConstraint("item_id", "rule", "local_date", name="uq_alert_item_rule_date"),
    )

class Device(Base):
    __tablename__ = "devices"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    household_id = Column(String(36), ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(80), nullable=False)
    secret = Column(String(128), nullable=False)  # Pre-shared key for HMAC-SHA256
    active = Column(Boolean, nullable=False, default=True)
    last_seen_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    household = relationship("Household")

class ShelfLifeReference(Base):
    __tablename__ = "shelf_life_reference"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    source_id = Column(String(50), unique=True, nullable=False, index=True)
    name = Column(String(150), nullable=False, index=True)
    category = Column(String(100), nullable=False)
    keywords = Column(JSON, nullable=False)
    storage_days = Column(JSON, nullable=False)  # {"pantry": {"min": ..., "max": ...}, "fridge": ..., "freezer": ...}
    tips = Column(Text, nullable=True)


class UsedNonce(Base):
    """Persisted IoT replay-protection nonces with TTL expiration."""
    __tablename__ = "used_nonces"

    id = Column(String(36), primary_key=True, default=gen_uuid_str)
    device_id = Column(String(36), nullable=False, index=True)
    nonce = Column(String(128), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)

    __table_args__ = (
        UniqueConstraint("device_id", "nonce", name="uq_used_nonce_device_nonce"),
    )


class PendingScan(Base):
    """Persisted two-step scan proposals surviving worker restarts and multi-worker setups."""
    __tablename__ = "pending_scans"

    scan_id = Column(String(36), primary_key=True)
    household_id = Column(String(36), ForeignKey("households.id", ondelete="CASCADE"), nullable=False, index=True)
    payload_json = Column(JSON, nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utc_now)
