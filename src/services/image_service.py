import os
import io
import uuid
import hashlib
from typing import Tuple, Optional
from PIL import Image
from sqlalchemy.orm import Session
from src.db.models import StoredImage, utc_now

STORAGE_ROOT = os.getenv("STORAGE_ROOT", "./data/storage")
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB

# Allowed Magic Byte Signatures
MAGIC_BYTES = {
    b"\xff\xd8\xff": "image/jpeg",
    b"\x89PNG\r\n\x1a\n": "image/png",
    b"RIFF": "image/webp"  # Starts with RIFF and has WEBP at offset 8
}

class InvalidImageError(Exception):
    """Raised when an uploaded file is not a supported or valid image."""
    pass

class ImageTooLargeError(Exception):
    """Raised when an uploaded image exceeds maximum allowed size."""
    pass

def verify_magic_bytes(header: bytes) -> str:
    """Validate initial bytes against known image magic signatures."""
    if header.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if header.startswith(b"RIFF") and len(header) >= 12 and header[8:12] == b"WEBP":
        return "image/webp"
    raise InvalidImageError("File header does not match allowed image formats (JPEG, PNG, WebP).")

def sanitize_and_store_image(
    db: Session,
    household_id: str,
    raw_bytes: bytes,
    max_bytes: int = MAX_UPLOAD_BYTES
) -> Tuple[StoredImage, str]:
    """
    Sanitize an uploaded image:
    1. Enforce size limit.
    2. Check magic bytes.
    3. Decode with Pillow, re-encode to clean JPEG, and strip all EXIF metadata.
    4. Compute SHA-256 hash.
    5. Save to private storage with opaque UUID key.
    6. Record in StoredImage table.
    
    Returns (StoredImage record, relative storage key).
    """
    if len(raw_bytes) > max_bytes:
        raise ImageTooLargeError(f"Image size ({len(raw_bytes)} bytes) exceeds limit ({max_bytes} bytes).")

    verify_magic_bytes(raw_bytes[:16])

    # Decode through Pillow to strip EXIF and re-encode
    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            # Convert to RGB (normalizes RGBA/palette images)
            clean_img = img.convert("RGB")
            
            output_buffer = io.BytesIO()
            # Saving without exif parameter drops all EXIF tags entirely
            clean_img.save(output_buffer, format="JPEG", quality=90, optimize=True)
            sanitized_bytes = output_buffer.getvalue()
    except Exception as e:
        raise InvalidImageError(f"Failed to decode and sanitize image: {e}")

    # Compute SHA-256 of sanitized image
    sha256_hash = hashlib.sha256(sanitized_bytes).hexdigest()

    # Ensure private storage directory exists
    os.makedirs(STORAGE_ROOT, exist_ok=True)

    # Save to storage with opaque UUID filename
    storage_key = f"{uuid.uuid4().hex}.jpg"
    file_path = os.path.join(STORAGE_ROOT, storage_key)

    with open(file_path, "wb") as f:
        f.write(sanitized_bytes)

    # Create DB record
    stored_img = StoredImage(
        household_id=household_id,
        storage_key=storage_key,
        sha256=sha256_hash,
        mime_type="image/jpeg",
        size_bytes=len(sanitized_bytes),
        created_at=utc_now()
    )
    db.add(stored_img)
    db.commit()
    db.refresh(stored_img)

    return stored_img, storage_key


class StoredImageResult:
    """Lightweight value object for processed image results when DB is decoupled."""
    def __init__(self, id: str, storage_path: str, sha256: str, size_bytes: int):
        self.id = id
        self.storage_path = storage_path
        self.sha256 = sha256
        self.size_bytes = size_bytes


class ImageService:
    """
    Object-oriented facade for sanitized image intake and storage.
    Enforces magic bytes, strips metadata, and writes to private storage.
    """
    def __init__(self, storage_root: str = STORAGE_ROOT, max_upload_bytes: int = MAX_UPLOAD_BYTES):
        self.storage_root = storage_root
        self.max_upload_bytes = max_upload_bytes

    def process_and_store(
        self,
        raw_bytes: bytes,
        filename: str = "upload.jpg",
        db: Optional[Session] = None,
        household_id: Optional[str] = None
    ) -> StoredImageResult:
        if db is not None and household_id is not None:
            stored_img, key = sanitize_and_store_image(
                db=db,
                household_id=household_id,
                raw_bytes=raw_bytes,
                max_bytes=self.max_upload_bytes
            )
            return StoredImageResult(
                id=stored_img.id,
                storage_path=key,
                sha256=stored_img.sha256,
                size_bytes=stored_img.size_bytes
            )

        # Standalone filesystem processing without explicit db session
        if len(raw_bytes) > self.max_upload_bytes:
            raise ImageTooLargeError(f"Image size exceeds limit ({self.max_upload_bytes} bytes).")

        verify_magic_bytes(raw_bytes[:16])

        with Image.open(io.BytesIO(raw_bytes)) as img:
            clean_img = img.convert("RGB")
            buf = io.BytesIO()
            clean_img.save(buf, format="JPEG", quality=90, optimize=True)
            sanitized = buf.getvalue()

        digest = hashlib.sha256(sanitized).hexdigest()
        os.makedirs(self.storage_root, exist_ok=True)
        img_id = str(uuid.uuid4())
        key = f"{img_id}.jpg"
        file_path = os.path.join(self.storage_root, key)

        with open(file_path, "wb") as f:
            f.write(sanitized)

        return StoredImageResult(
            id=img_id,
            storage_path=key,
            sha256=digest,
            size_bytes=len(sanitized)
        )
