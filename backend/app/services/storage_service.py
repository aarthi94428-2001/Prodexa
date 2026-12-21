import io
import logging
import os
import re
import time
import uuid
import warnings
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Optional, Set, Tuple
from fastapi import HTTPException, UploadFile, status
from PIL import Image, ImageFile, UnidentifiedImageError
from pypdf import PdfReader
from sqlalchemy.orm import Session

from app.core.config import get_settings

logger = logging.getLogger(__name__)

ALLOWED_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".pdf"}
ALLOWED_DOC_TYPES = {"receipt", "warranty_card", "repair_invoice", "manual", "other"}
ALLOWED_MIME_TYPES = {
    "image/png",
    "image/jpeg",
    "image/jpg",
    "image/webp",
    "application/pdf",
}

EXTENSION_CANONICAL_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".pdf": "application/pdf",
}

MIME_NORMALIZATION = {
    "image/png": "image/png",
    "image/jpeg": "image/jpeg",
    "image/jpg": "image/jpeg",
    "image/webp": "image/webp",
    "application/pdf": "application/pdf",
}

CANONICAL_EXT_BY_MIME = {
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "application/pdf": ".pdf",
}

# Bound image dimensions cleanly before pixel decoding to prevent decompression bombs
MAX_IMAGE_PIXELS = 16_000_000
MAX_PDF_PAGES = 100
READ_CHUNK_BYTES = 65_536

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f]+")
_UNSAFE_FILENAME_RE = re.compile(r'[<>:"/\\|?*;]+')


async def read_upload_bytes_limited(file: UploadFile, max_bytes: Optional[int] = None) -> bytes:
    """
    Read an UploadFile in bounded chunks so oversized payloads fail with HTTP 413
    before buffering unbounded data into memory.
    """
    settings = get_settings()
    limit = max_bytes if max_bytes is not None else settings.max_upload_bytes
    chunks = []
    total = 0

    while True:
        chunk = await file.read(READ_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > limit:
            raise HTTPException(
                status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
            )
        chunks.append(chunk)

    return b"".join(chunks)


def sanitize_upload_filename(raw_filename: Optional[str], canonical_ext: str) -> str:
    """
    Strip directory paths, control characters, and header-breaking symbols while keeping
    a readable basename matching the verified file extension.
    """
    ext = canonical_ext.lower() if canonical_ext else ".bin"
    base = (raw_filename or "").replace("\\", "/").rsplit("/", 1)[-1]
    base = _CONTROL_CHARS_RE.sub("", base).strip()
    base = _UNSAFE_FILENAME_RE.sub("_", base)
    stem = Path(base).stem.strip(" .") if base else ""
    stem = re.sub(r"\s+", " ", stem)[:120].strip()
    if not stem:
        stem = "document"
    return f"{stem}{ext}"


def _verify_image_bytes(content: bytes, expected_pil_format: str) -> None:
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            previous_truncated = ImageFile.LOAD_TRUNCATED_IMAGES
            ImageFile.LOAD_TRUNCATED_IMAGES = False
            try:
                with Image.open(io.BytesIO(content)) as img:
                    if (img.format or "").upper() != expected_pil_format:
                        raise ValueError("Image format mismatch.")
                    width, height = img.size
                    if width <= 0 or height <= 0 or (width * height) > MAX_IMAGE_PIXELS:
                        raise ValueError("Image dimensions exceed safe limits.")
                    img.verify()

                with Image.open(io.BytesIO(content)) as img_load:
                    img_load.load()
            finally:
                ImageFile.LOAD_TRUNCATED_IMAGES = previous_truncated
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded image appears corrupted, malformed, or unsupported.",
        ) from exc


def _verify_pdf_bytes(content: bytes) -> None:
    try:
        reader = PdfReader(io.BytesIO(content), strict=False)
        if reader.is_encrypted:
            raise ValueError("Encrypted PDFs are not supported.")
        page_count = len(reader.pages)
        if page_count < 1 or page_count > MAX_PDF_PAGES:
            raise ValueError("PDF page count out of supported range.")
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded PDF appears corrupted, malformed, or unsupported.",
        ) from exc


def detect_and_verify_file_content(content: bytes) -> Tuple[str, str]:
    """
    Inspect magic bytes and verify structural validity of the file contents.
    Returns (canonical_mime, canonical_ext).
    """
    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if content.startswith(b"\x89PNG\r\n\x1a\n"):
        _verify_image_bytes(content, "PNG")
        return "image/png", ".png"

    if content.startswith(b"\xff\xd8\xff"):
        _verify_image_bytes(content, "JPEG")
        return "image/jpeg", ".jpg"

    if len(content) >= 12 and content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        _verify_image_bytes(content, "WEBP")
        return "image/webp", ".webp"

    if content.startswith(b"%PDF-"):
        _verify_pdf_bytes(content)
        return "application/pdf", ".pdf"

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail="Unsupported or invalid file content. Only genuine PNG, JPG, WEBP, and PDF files are allowed.",
    )


def validate_upload_file(file: UploadFile, content: bytes) -> Tuple[str, str]:
    settings = get_settings()
    filename = file.filename or ""
    ext = Path(filename.replace("\\", "/")).suffix.lower()
    raw_mime = (file.content_type or "").split(";", 1)[0].strip().lower()

    if len(content) == 0:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds maximum allowed size of {settings.MAX_UPLOAD_SIZE_MB} MB.",
        )

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file type. Allowed formats: PNG, JPG, JPEG, WEBP, PDF.",
        )

    if raw_mime and raw_mime != "application/octet-stream" and raw_mime not in ALLOWED_MIME_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported file MIME type. Allowed formats: PNG, JPG, JPEG, WEBP, PDF.",
        )

    detected_mime, canonical_ext = detect_and_verify_file_content(content)

    expected_ext_mime = EXTENSION_CANONICAL_MIME[ext]
    if expected_ext_mime != detected_mime:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File contents do not match the filename extension.",
        )

    if raw_mime and raw_mime != "application/octet-stream":
        normalized_declared = MIME_NORMALIZATION.get(raw_mime)
        if normalized_declared != detected_mime:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="File contents do not match the declared MIME type.",
            )

    return canonical_ext, detected_mime


def store_document_bytes(
    content: bytes,
    original_filename: str,
    mime_type: str,
    user_id: int,
) -> Tuple[str, str, Optional[str]]:
    """
    Stores uploaded document in Cloudinary when configured, otherwise in a private local upload directory.
    Returns (storage_provider, storage_key, storage_url).
    """
    settings = get_settings()
    canonical_mime = MIME_NORMALIZATION.get((mime_type or "").lower())
    if not canonical_mime:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Unsupported document content type.",
        )
    ext = CANONICAL_EXT_BY_MIME[canonical_mime]
    unique_id = uuid.uuid4().hex

    if settings.cloudinary_configured:
        try:
            import cloudinary
            import cloudinary.uploader

            cloudinary.config(
                cloud_name=settings.CLOUDINARY_CLOUD_NAME,
                api_key=settings.CLOUDINARY_API_KEY,
                api_secret=settings.CLOUDINARY_API_SECRET,
                secure=True,
            )
            resource_type = "raw" if canonical_mime == "application/pdf" else "image"
            public_id = f"{settings.CLOUDINARY_FOLDER}/user_{user_id}/{unique_id}"
            result = cloudinary.uploader.upload(
                content,
                public_id=public_id,
                resource_type=resource_type,
                type="authenticated",
                overwrite=False,
            )
            return "cloudinary", result["public_id"], result.get("secure_url")
        except Exception as exc:
            # Fall back to local private storage rather than losing user upload if Cloudinary rejects/timeouts
            logger.warning(
                "Cloudinary upload failed; falling back to private local storage (error_type=%s).",
                type(exc).__name__,
            )

    upload_root = Path(settings.LOCAL_UPLOAD_DIR).resolve()
    user_dir = (upload_root / f"user_{user_id}").resolve()
    try:
        user_dir.relative_to(upload_root)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid upload destination.") from exc
    user_dir.mkdir(parents=True, exist_ok=True)
    local_filename = f"{unique_id}{ext}"
    full_path = (user_dir / local_filename).resolve()
    full_path.relative_to(upload_root)
    with open(full_path, "wb") as f:
        f.write(content)

    relative_key = f"user_{user_id}/{local_filename}"
    return "local", relative_key, None


def resolve_safe_local_path(storage_key: str) -> Path:
    if not storage_key or not isinstance(storage_key, str):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid file reference.")
    normalized = storage_key.replace("\\", "/")
    if normalized.startswith("/") or ":" in normalized or ".." in Path(normalized).parts:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid file path.")

    settings = get_settings()
    base = Path(settings.LOCAL_UPLOAD_DIR).resolve()
    target = (base / normalized).resolve()
    try:
        target.relative_to(base)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid file path.") from exc
    return target


_resolve_safe_local_path = resolve_safe_local_path


def get_local_file_path(storage_key: str) -> Path:
    target = _resolve_safe_local_path(storage_key)
    if not target.exists() or not target.is_file():
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Stored file not found.")
    return target


def get_cloudinary_signed_url(storage_key: str, mime_type: str) -> Optional[str]:
    settings = get_settings()
    if not settings.cloudinary_configured:
        return None
    try:
        import cloudinary
        import cloudinary.utils

        cloudinary.config(
            cloud_name=settings.CLOUDINARY_CLOUD_NAME,
            api_key=settings.CLOUDINARY_API_KEY,
            api_secret=settings.CLOUDINARY_API_SECRET,
            secure=True,
        )
        resource_type = "raw" if mime_type == "application/pdf" else "image"
        url, _ = cloudinary.utils.cloudinary_url(
            storage_key,
            resource_type=resource_type,
            type="authenticated",
            sign_url=True,
            secure=True,
        )
        return url
    except Exception as exc:
        logger.error(
            "Failed to generate Cloudinary signed URL for key=%s (error_type=%s).",
            storage_key,
            type(exc).__name__,
        )
        return None


def delete_stored_file(storage_provider: str, storage_key: str, mime_type: str) -> bool:
    """
    Delete a stored file from Cloudinary or local storage with path-safety validation.
    Returns True only when deletion succeeds (or local/remote file is already absent),
    and False whenever deletion fails or is skipped due to invalid path/configuration.
    """
    settings = get_settings()
    if storage_provider == "cloudinary":
        if not settings.cloudinary_configured:
            logger.warning("Cloudinary not configured; cannot delete remote file key=%s", storage_key)
            return False
        try:
            import cloudinary
            import cloudinary.uploader

            cloudinary.config(
                cloud_name=settings.CLOUDINARY_CLOUD_NAME,
                api_key=settings.CLOUDINARY_API_KEY,
                api_secret=settings.CLOUDINARY_API_SECRET,
                secure=True,
            )
            resource_type = "raw" if mime_type == "application/pdf" else "image"
            result = cloudinary.uploader.destroy(storage_key, resource_type=resource_type, type="authenticated")
            status_val = result.get("result") if isinstance(result, dict) else None
            if status_val in ("ok", "not found"):
                return True
            logger.error("Cloudinary destroy returned unexpected result=%s for key=%s", status_val, storage_key)
            return False
        except Exception as exc:
            logger.error("Failed to delete Cloudinary file key=%s: %s", storage_key, exc)
            return False

    if storage_provider == "local":
        try:
            path = resolve_safe_local_path(storage_key)
        except HTTPException as exc:
            logger.error("Refused unsafe local file deletion key=%s: %s", storage_key, exc.detail)
            return False
        if not path.exists():
            logger.warning("Local stored file already absent for key=%s", storage_key)
            return True
        if not path.is_file():
            logger.error("Refused local deletion for non-file target key=%s", storage_key)
            return False
        try:
            os.remove(path)
            return True
        except OSError as exc:
            logger.error("Failed to delete local stored file key=%s: %s", storage_key, exc)
            return False

    logger.warning("Unsupported storage provider '%s' for deletion key=%s", storage_provider, storage_key)
    return False


def cleanup_unreferenced_local_files(db: Session, min_age_seconds: int = 3600) -> Dict[str, object]:
    """
    Safely remove files in LOCAL_UPLOAD_DIR that are NOT referenced by any Document row
    and are older than min_age_seconds. Referenced files are never removed.
    """
    from app.models.document import Document

    settings = get_settings()
    base = Path(settings.LOCAL_UPLOAD_DIR).resolve()
    if not base.exists() or not base.is_dir():
        return {
            "scanned_files": 0,
            "deleted_count": 0,
            "deleted_keys": [],
            "skipped_referenced": 0,
            "skipped_recent": 0,
        }

    referenced_rows = (
        db.query(Document.storage_key)
        .filter(Document.storage_provider == "local")
        .all()
    )
    referenced_keys: Set[str] = {
        str(row[0]).replace("\\", "/").lstrip("/")
        for row in referenced_rows
        if row and row[0]
    }

    now_ts = time.time()
    scanned = 0
    skipped_referenced = 0
    skipped_recent = 0
    deleted_keys = []

    for root, _, filenames in os.walk(base):
        for fname in filenames:
            candidate = Path(root) / fname
            try:
                resolved = candidate.resolve()
                rel = resolved.relative_to(base).as_posix()
            except ValueError:
                continue
            if not resolved.is_file():
                continue

            scanned += 1
            if rel in referenced_keys:
                skipped_referenced += 1
                continue

            try:
                age = now_ts - resolved.stat().st_mtime
            except OSError:
                continue

            if age < min_age_seconds:
                skipped_recent += 1
                continue

            try:
                os.remove(resolved)
                deleted_keys.append(rel)
            except OSError:
                continue

    return {
        "scanned_files": scanned,
        "deleted_count": len(deleted_keys),
        "deleted_keys": deleted_keys,
        "skipped_referenced": skipped_referenced,
        "skipped_recent": skipped_recent,
    }


def cleanup_abandoned_unlinked_documents(
    db: Session,
    max_age_hours: int = 24,
    user_id: Optional[int] = None,
) -> Dict[str, object]:
    """
    Remove stale unlinked scan documents (product_id IS NULL) older than max_age_hours.
    Only cleans up files when no other Document record references the same storage key.
    """
    from app.models.document import Document

    cutoff = datetime.now(timezone.utc) - timedelta(hours=max_age_hours)
    query = db.query(Document).filter(
        Document.product_id.is_(None),
        Document.created_at <= cutoff,
    )
    if user_id is not None:
        query = query.filter(Document.user_id == user_id)

    stale_docs = query.all()
    deleted_ids = []
    for doc in stale_docs:
        other_refs = (
            db.query(Document)
            .filter(
                Document.id != doc.id,
                Document.storage_provider == doc.storage_provider,
                Document.storage_key == doc.storage_key,
            )
            .count()
        )
        if other_refs == 0:
            delete_stored_file(doc.storage_provider, doc.storage_key, doc.mime_type)
        deleted_ids.append(doc.id)
        db.delete(doc)

    if deleted_ids:
        db.commit()

    return {
        "deleted_document_count": len(deleted_ids),
        "deleted_document_ids": deleted_ids,
    }
