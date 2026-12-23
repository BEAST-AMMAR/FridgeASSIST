import os
import uuid
import hashlib
import secrets
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple, Dict, Any, List
import jwt
import bcrypt
from fastapi import Depends, HTTPException, Header, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from src.db.session import get_db
from src.db.models import User, RefreshToken, HouseholdMember, gen_uuid_str, utc_now
from src.repositories.household_repository import is_household_member

logger = logging.getLogger("FridgeASSIST.Auth")

DEFAULT_HOUSEHOLD_ID = "demo-household"
DEFAULT_USER_ID = "demo-user"

# Security Configurations (accept both JWT_SECRET_KEY and JWT_SECRET)
ENVIRONMENT = os.getenv("ENVIRONMENT", "development").strip().lower()
_raw_jwt_secret = os.getenv("JWT_SECRET_KEY") or os.getenv("JWT_SECRET")

if ENVIRONMENT == "production":
    if (
        not _raw_jwt_secret
        or len(_raw_jwt_secret) < 32
        or "insecure" in _raw_jwt_secret.lower()
        or "change-me" in _raw_jwt_secret.lower()
    ):
        raise RuntimeError(
            "Set a cryptographically strong JWT_SECRET_KEY / JWT_SECRET (>= 32 chars) in production."
        )
    JWT_SECRET_KEY = _raw_jwt_secret
else:
    if not _raw_jwt_secret:
        logger.warning("JWT_SECRET_KEY not set in development; using ephemeral per-process secret.")
        JWT_SECRET_KEY = secrets.token_hex(32)
    else:
        JWT_SECRET_KEY = _raw_jwt_secret

JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")
ACCESS_TOKEN_EXPIRE_MINUTES = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "15"))
REFRESH_TOKEN_EXPIRE_DAYS = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "14"))

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

def hash_password(password: str) -> str:
    """Hash a plaintext password using modern direct bcrypt."""
    # Truncate at 72 bytes as per bcrypt specification
    pwd_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pwd_bytes, salt).decode("utf-8")

def verify_password(plain_password: str, hashed_password: str) -> bool:
    """Verify plaintext password against bcrypt hash."""
    pwd_bytes = plain_password.encode("utf-8")[:72]
    try:
        hashed_bytes = hashed_password.encode("utf-8")
        return bcrypt.checkpw(pwd_bytes, hashed_bytes)
    except Exception:
        return False

def hash_token(raw_token: str) -> str:
    """Deterministic SHA-256 hash of refresh token for safe storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

def create_access_token(data: Dict[str, Any], expires_delta: Optional[timedelta] = None) -> str:
    """Generate a signed JWT access token."""
    to_encode = data.copy()
    now = datetime.now(timezone.utc)
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({"exp": expire, "iat": now})
    encoded_jwt = jwt.encode(to_encode, JWT_SECRET_KEY, algorithm=JWT_ALGORITHM)
    return encoded_jwt

def create_refresh_token(
    db: Session, 
    user_id: str, 
    family_id: Optional[str] = None
) -> Tuple[str, RefreshToken]:
    """
    Generate an opaque, rotating refresh token tied to a token family.
    Stores the token hash in the database.
    """
    raw_token = f"fr_ref_{uuid.uuid4().hex}_{uuid.uuid4().hex}"
    token_h = hash_token(raw_token)
    fam_id = family_id or gen_uuid_str()
    expires_at = datetime.now(timezone.utc) + timedelta(days=REFRESH_TOKEN_EXPIRE_DAYS)

    db_token = RefreshToken(
        user_id=user_id,
        family_id=fam_id,
        token_hash=token_h,
        expires_at=expires_at,
        created_at=datetime.now(timezone.utc)
    )
    db.add(db_token)
    db.commit()
    db.refresh(db_token)
    return raw_token, db_token

def make_aware(dt: Optional[datetime]) -> Optional[datetime]:
    """Ensure datetime has UTC tzinfo across both PostgreSQL and SQLite."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt

def rotate_refresh_token(db: Session, raw_token: str) -> Tuple[str, str, RefreshToken]:
    """
    Rotate a refresh token:
    - If valid: revokes current token and creates a new one in the same family.
    - If already revoked: detects token replay/theft, revoking ALL tokens in that family!
    Returns (new_access_token, new_raw_refresh_token, new_db_token).
    """
    token_h = hash_token(raw_token)
    now = datetime.now(timezone.utc)

    db_token = db.query(RefreshToken).filter(RefreshToken.token_hash == token_h).first()
    if not db_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid refresh token."
        )

    # Replay attack detection (token was already used/revoked)
    if db_token.revoked_at is not None:
        # Invalidate entire family!
        db.query(RefreshToken).filter(
            RefreshToken.family_id == db_token.family_id,
            RefreshToken.revoked_at.is_(None)
        ).update({"revoked_at": now})
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. All sessions in this family revoked."
        )

    if make_aware(db_token.expires_at) < now:
        db_token.revoked_at = now
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token expired."
        )

    # Normal rotation: Revoke old token and issue replacement
    new_raw_token, new_db_token = create_refresh_token(db, db_token.user_id, family_id=db_token.family_id)
    db_token.revoked_at = now
    db_token.replaced_by = new_db_token.id
    db.commit()

    # Generate new access token
    user = db.query(User).filter(User.id == db_token.user_id).first()
    if not user or user.deleted_at is not None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account inactive.")

    new_access_token = create_access_token({"sub": user.id, "email": user.email, "role": user.role})
    return new_access_token, new_raw_token, new_db_token

def get_current_user(
    token: str = Depends(oauth2_scheme), 
    db: Session = Depends(get_db)
) -> User:
    """Dependency to validate JWT and resolve active authenticated user."""
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
        user_id: str = payload.get("sub")
        if user_id is None:
            raise credentials_exception
    except jwt.PyJWTError:
        raise credentials_exception

    user = db.query(User).filter(User.id == user_id, User.deleted_at.is_(None)).first()
    if user is None:
        raise credentials_exception
    return user


def resolve_request_scope(
    authorization: Optional[str] = None,
    requested_household_id: Optional[str] = None,
    db: Optional[Session] = None,
    require_authenticated: bool = False,
) -> Tuple[str, str]:
    """
    Strictly resolves (user_id, household_id) with IDOR protection.
    - If Authorization header is present, it MUST be a valid Bearer JWT; invalid tokens return 401.
    - Authenticated users can ONLY access households where is_household_member(db, hh, user.id) is True (else 403).
    - Unauthenticated requests CANNOT access any non-demo household (401), and are rejected in production
      unless ALLOW_DEMO_MODE=true.
    """
    if authorization is not None:
        if not authorization.startswith("Bearer "):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid authorization header format",
                headers={"WWW-Authenticate": "Bearer"},
            )
        token = authorization.split(" ", 1)[1].strip()
        try:
            payload = jwt.decode(token, JWT_SECRET_KEY, algorithms=[JWT_ALGORITHM])
            uid = payload.get("sub")
        except jwt.PyJWTError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if not uid or db is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Could not validate credentials",
                headers={"WWW-Authenticate": "Bearer"},
            )

        user = db.query(User).filter(User.id == uid, User.deleted_at.is_(None)).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="User account inactive or not found",
                headers={"WWW-Authenticate": "Bearer"},
            )

        if requested_household_id:
            if not is_household_member(db, requested_household_id, user.id):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Forbidden household scope",
                )
            return user.id, requested_household_id

        membership = (
            db.query(HouseholdMember)
            .filter(HouseholdMember.user_id == user.id)
            .first()
        )
        if not membership:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="User has no household membership",
            )
        return user.id, membership.household_id

    # No Authorization header supplied
    env = os.getenv("ENVIRONMENT", "development").strip().lower()
    allow_demo = os.getenv("ALLOW_DEMO_MODE", "true" if env != "production" else "false").strip().lower() == "true"
    force_auth = require_authenticated or os.getenv("REQUIRE_AUTH", "false").strip().lower() == "true"

    if force_auth or not allow_demo:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if requested_household_id and requested_household_id != DEFAULT_HOUSEHOLD_ID:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required for non-demo household",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return DEFAULT_USER_ID, DEFAULT_HOUSEHOLD_ID
