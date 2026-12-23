"""Authentication & Multi-Tenant Household Router."""

from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.db.models import User, Household
from src.services.auth_service import (
    DEFAULT_HOUSEHOLD_ID,
    DEFAULT_USER_ID,
    hash_password,
    verify_password,
    create_access_token,
    create_refresh_token,
    rotate_refresh_token,
    resolve_request_scope,
)
from src.repositories.household_repository import create_household, get_user_households

router = APIRouter(tags=["auth", "households"])


class RegisterRequest(BaseModel):
    email: str
    password: str
    display_name: str
    household_name: Optional[str] = None


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshRequest(BaseModel):
    refresh_token: str


class HouseholdCreateRequest(BaseModel):
    name: str
    tz: Optional[str] = "UTC"


@router.post("/api/v1/auth/register")
async def register_user(payload: RegisterRequest, db: Session = Depends(get_db)):
    """Registers a new user account, initializes their default household, and returns JWT tokens."""
    existing = db.query(User).filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None)).first()
    if existing:
        raise HTTPException(status_code=400, detail="An account with this email already exists.")

    hashed_pw = hash_password(payload.password)
    user = User(
        email=payload.email.strip().lower(),
        password_hash=hashed_pw,
        display_name=payload.display_name.strip(),
        tz="UTC",
    )
    db.add(user)
    db.flush()

    hh_name = payload.household_name.strip() if payload.household_name else f"{payload.display_name}'s Kitchen"
    household = create_household(db, user, hh_name)

    access_token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    raw_refresh, _ = create_refresh_token(db, user.id)

    return {
        "status": "success",
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
        },
        "household": {
            "id": household.id,
            "name": household.name,
        },
    }


@router.post("/api/v1/auth/login")
async def login_user(payload: LoginRequest, db: Session = Depends(get_db)):
    """Authenticates user credentials and issues access & rotating refresh tokens."""
    user = db.query(User).filter(User.email == payload.email.strip().lower(), User.deleted_at.is_(None)).first()
    if not user or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Invalid email or password.")

    households = get_user_households(db, user.id)
    active_hh = households[0] if households else None

    access_token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    raw_refresh, _ = create_refresh_token(db, user.id)

    return {
        "status": "success",
        "access_token": access_token,
        "refresh_token": raw_refresh,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "email": user.email,
            "display_name": user.display_name,
            "role": user.role,
        },
        "household": {
            "id": active_hh.id,
            "name": active_hh.name,
        } if active_hh else None,
        "households": [{"id": h.id, "name": h.name} for h in households],
    }


@router.post("/api/v1/auth/refresh")
async def refresh_session(payload: RefreshRequest, db: Session = Depends(get_db)):
    """Rotates refresh token and generates fresh access token with replay protection."""
    new_access, new_refresh, _ = rotate_refresh_token(db, payload.refresh_token)
    return {
        "access_token": new_access,
        "refresh_token": new_refresh,
        "token_type": "bearer",
    }


@router.get("/api/v1/auth/me")
async def get_my_profile(
    authorization: Optional[str] = Header(None),
    x_household_id: Optional[str] = Header(None, alias="X-Household-Id"),
    db: Session = Depends(get_db),
):
    """Retrieves current user profile and household list."""
    user_id, household_id = resolve_request_scope(authorization, x_household_id, db)
    user = db.query(User).filter(User.id == user_id).first()
    household = db.query(Household).filter(Household.id == household_id).first()
    households = get_user_households(db, user_id) if user else []

    return {
        "user": {
            "id": user.id if user else DEFAULT_USER_ID,
            "email": user.email if user else "demo@fridgeassist.local",
            "display_name": user.display_name if user else "Demo User",
        },
        "active_household": {
            "id": household.id if household else DEFAULT_HOUSEHOLD_ID,
            "name": household.name if household else "Demo Household",
        },
        "households": [{"id": h.id, "name": h.name} for h in households],
    }


@router.get("/api/v1/households")
async def list_households(
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Lists households for current authenticated user."""
    user_id, _ = resolve_request_scope(authorization, None, db)
    households = get_user_households(db, user_id)
    return [
        {"id": h.id, "name": h.name, "created_at": h.created_at.isoformat() if h.created_at else None}
        for h in households
    ]


@router.post("/api/v1/households")
async def create_new_household(
    payload: HouseholdCreateRequest,
    authorization: Optional[str] = Header(None),
    db: Session = Depends(get_db),
):
    """Creates a new household/fridge for the authenticated user."""
    user_id, _ = resolve_request_scope(authorization, None, db, require_authenticated=True)
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=401, detail="User required to create a household.")
    hh = create_household(db, user, payload.name, payload.tz or "UTC")
    return {"id": hh.id, "name": hh.name}
