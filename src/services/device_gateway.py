"""
FridgeASSIST 2.0 - Device Gateway Service
Cryptographic Machine Authentication & Replay Protection (FA-05, T2)
"""

import time
import hmac
import hashlib
import secrets
import threading
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple, Dict
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException, status

from src.db.models import Device, Household, UsedNonce
from src.db.session import SessionLocal


class NonceReplayGuard:
    """
    Database-backed sliding window cache for nonces to prevent replay attacks
    across server restarts and multi-worker deployments.
    """
    def __init__(self, ttl_seconds: int = 600):
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._last_prune = time.time()

    def check_and_record(self, device_id: str, nonce: str, db: Optional[Session] = None) -> bool:
        """
        Returns True if the nonce is fresh and recorded.
        Returns False if the nonce is a duplicate (replay detected).
        """
        now_dt = datetime.now(timezone.utc)
        expires_at = now_dt + timedelta(seconds=self._ttl)
        owns_session = db is None
        session = db if db is not None else SessionLocal()

        try:
            with self._lock:
                if time.time() - self._last_prune > 60:
                    self._prune_db(session, now_dt)

            # Remove expired entry for this (device_id, nonce) if any
            existing = (
                session.query(UsedNonce)
                .filter(UsedNonce.device_id == device_id, UsedNonce.nonce == nonce)
                .first()
            )
            if existing:
                exp = existing.expires_at
                if exp.tzinfo is None:
                    exp = exp.replace(tzinfo=timezone.utc)
                if now_dt < exp:
                    return False
                session.delete(existing)
                session.flush()

            record = UsedNonce(
                device_id=device_id,
                nonce=nonce,
                expires_at=expires_at,
                created_at=now_dt,
            )
            session.add(record)
            session.commit()
            return True
        except IntegrityError:
            session.rollback()
            return False
        finally:
            if owns_session:
                session.close()

    def _prune_db(self, session: Session, now_dt: datetime) -> None:
        self._last_prune = time.time()
        try:
            session.query(UsedNonce).filter(UsedNonce.expires_at <= now_dt).delete(synchronize_session=False)
            session.commit()
        except Exception:
            session.rollback()

    def clear(self, db: Optional[Session] = None) -> None:
        owns_session = db is None
        session = db if db is not None else SessionLocal()
        try:
            session.query(UsedNonce).delete(synchronize_session=False)
            session.commit()
            self._last_prune = time.time()
        except Exception:
            session.rollback()
        finally:
            if owns_session:
                session.close()


# Singleton replay guard instance across the service
_global_replay_guard = NonceReplayGuard(ttl_seconds=600)


class DeviceGateway:
    """
    Manages IoT device registration, heartbeat, and cryptographic request verification.
    Protocol:
      Header X-Device-Id: str
      Header X-Timestamp: Unix epoch timestamp in seconds
      Header X-Nonce: Random hex string
      Header X-Signature: HMAC-SHA256(secret, f"{device_id}|{timestamp}|{nonce}|{sha256(body)}")
    """

    def __init__(self, replay_guard: Optional[NonceReplayGuard] = None):
        self.replay_guard = replay_guard or _global_replay_guard

    @staticmethod
    def compute_signature(device_id: str, timestamp_str: str, nonce: str, payload_bytes: bytes, secret: str) -> str:
        """
        Calculates the canonical HMAC-SHA256 signature for a request payload.
        """
        body_sha256 = hashlib.sha256(payload_bytes).hexdigest()
        canonical_str = f"{device_id}|{timestamp_str}|{nonce}|{body_sha256}"
        return hmac.new(
            secret.encode("utf-8"),
            canonical_str.encode("utf-8"),
            hashlib.sha256
        ).hexdigest()

    def register_device(self, db: Session, household_id: str, name: str) -> Tuple[Device, str]:
        """
        Registers a new IoT camera for a household and returns the Device and raw pre-shared secret.
        """
        household = db.query(Household).filter(Household.id == household_id).first()
        if not household:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Household {household_id} not found"
            )

        secret = secrets.token_hex(32)  # 256-bit entropy
        device = Device(
            household_id=household_id,
            name=name.strip(),
            secret=secret,
            active=True
        )
        db.add(device)
        db.commit()
        db.refresh(device)
        return device, secret

    def verify_request(
        self,
        db: Session,
        device_id: Optional[str],
        timestamp_str: Optional[str],
        nonce: Optional[str],
        signature: Optional[str],
        payload_bytes: bytes,
        max_drift_seconds: int = 300
    ) -> Device:
        """
        Cryptographically validates an incoming IoT request.
        Raises HTTPException on any validation failure.
        """
        # 1. Header Presence
        if not device_id or not timestamp_str or not nonce or not signature:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Missing required authentication headers (X-Device-Id, X-Timestamp, X-Nonce, X-Signature)"
            )

        # 2. Timestamp Drift Validation (+/- 300 seconds)
        try:
            req_time = float(timestamp_str)
        except ValueError:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid X-Timestamp header format"
            )

        now = time.time()
        if abs(now - req_time) > max_drift_seconds:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Timestamp outside acceptable drift window (+/- {max_drift_seconds}s)"
            )

        # 3. Replay Protection via Persisted Nonce Store
        if not self.replay_guard.check_and_record(device_id, nonce, db=db):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Nonce has already been used (replay attack detected)"
            )

        # 4. Device Lookup & Active Status
        device = db.query(Device).filter(Device.id == device_id).first()
        if not device:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=f"Unknown device: {device_id}"
            )

        if not device.active:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Device {device_id} is inactive or revoked"
            )

        # 5. Cryptographic HMAC Verification
        expected_sig = self.compute_signature(
            device_id=device_id,
            timestamp_str=timestamp_str,
            nonce=nonce,
            payload_bytes=payload_bytes,
            secret=device.secret
        )

        if not hmac.compare_digest(expected_sig, signature):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid cryptographic signature"
            )

        # 6. Update Heartbeat / Last Seen
        device.last_seen_at = datetime.now(timezone.utc)
        db.commit()

        return device
