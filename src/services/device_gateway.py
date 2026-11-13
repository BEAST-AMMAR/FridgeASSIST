"""
FridgeASSIST 2.0 - Device Gateway Service
Cryptographic Machine Authentication & Replay Protection (FA-05, T2)
"""

import time
import hmac
import hashlib
import secrets
import threading
from datetime import datetime, timezone
from typing import Optional, Tuple, Dict
from sqlalchemy.orm import Session
from fastapi import HTTPException, status

from src.db.models import Device, Household


class NonceReplayGuard:
    """
    Sliding window cache for nonces to prevent replay attacks.
    Maintains (device_id, nonce) pairs with an expiration epoch.
    Thread-safe with periodic eviction of expired entries.
    """
    def __init__(self, ttl_seconds: int = 600):
        self._ttl = ttl_seconds
        self._cache: Dict[Tuple[str, str], float] = {}
        self._lock = threading.Lock()
        self._last_prune = time.time()

    def check_and_record(self, device_id: str, nonce: str) -> bool:
        """
        Returns True if the nonce is fresh and recorded.
        Returns False if the nonce is a duplicate (replay detected).
        """
        now = time.time()
        key = (device_id, nonce)

        with self._lock:
            # Periodic prune every 60 seconds
            if now - self._last_prune > 60:
                self._prune(now)

            if key in self._cache:
                expires_at = self._cache[key]
                if now < expires_at:
                    return False  # Replay detected
                # Expired entry, allow re-use after TTL
                del self._cache[key]

            self._cache[key] = now + self._ttl
            return True

    def _prune(self, now: float) -> None:
        self._last_prune = now
        expired = [k for k, exp in self._cache.items() if now >= exp]
        for k in expired:
            del self._cache[k]

    def clear(self) -> None:
        with self._lock:
            self._cache.clear()
            self._last_prune = time.time()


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

        # 3. Replay Protection via Nonce Cache
        if not self.replay_guard.check_and_record(device_id, nonce):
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
