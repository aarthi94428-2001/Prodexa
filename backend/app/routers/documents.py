import logging
from pathlib import Path
from typing import List
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse, RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import get_current_user
from app.db.database import get_db
from app.models.document import Document
from app.models.product import Product
from app.models.user import User
from app.schemas.document import DocumentResponse, OCRScanResponse
from app.services.ai_extraction_service import extract_structured_receipt_fields
from app.services.audit_service import log_audit
from app.services.ocr_service import extract_text_from_document
from app.services.passport_service import add_passport_event
from app.services.storage_service import (
    ALLOWED_DOC_TYPES,
    CANONICAL_EXT_BY_MIME,
    delete_stored_file,
    get_cloudinary_signed_url,
    get_local_file_path,
    read_upload_bytes_limited,
    resolve_safe_local_path,
    sanitize_upload_filename,
    store_document_bytes,
    validate_upload_file,
)

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/documents", tags=["Documents & AI Scanner"])


def _serialize_doc(doc: Document) -> DocumentResponse:
    settings = get_settings()
    return DocumentResponse(
        id=doc.id,
        user_id=doc.user_id,
        product_id=doc.product_id,
        doc_type=doc.doc_type,
        original_filename=doc.original_filename,
        mime_type=doc.mime_type,
        file_size_bytes=doc.file_size_bytes,
        storage_provider=doc.storage_provider,
        ocr_status=doc.ocr_status,
        ocr_text=doc.ocr_text,
        is_verified=doc.is_verified,
        created_at=doc.created_at,
        download_url=f"{settings.API_V1_PREFIX}/documents/{doc.id}/download",
    )


@router.post("/scan-receipt", response_model=OCRScanResponse)
async def scan_receipt_and_extract(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    content = await read_upload_bytes_limited(file)
    safe_ext, safe_mime = validate_upload_file(file, content)
    safe_filename = sanitize_upload_filename(file.filename, safe_ext)

    provider, storage_key, storage_url = store_document_bytes(
        content=content,
        original_filename=safe_filename,
        mime_type=safe_mime,
        user_id=current_user.id,
    )

    try:
        ocr_text, ocr_engine, ocr_status = extract_text_from_document(content, safe_mime)
        extracted_fields, ai_status, ai_message, field_confidence = extract_structured_receipt_fields(
            raw_text=ocr_text,
            file_bytes=content,
            mime_type=safe_mime,
        )

        doc = Document(
            user_id=current_user.id,
            product_id=None,
            doc_type="receipt",
            original_filename=safe_filename,
            mime_type=safe_mime,
            file_size_bytes=len(content),
            storage_provider=provider,
            storage_key=storage_key,
            storage_url=storage_url,
            ocr_text=ocr_text or None,
            ocr_status=ocr_status,
            is_verified=False,
        )
        db.add(doc)
        db.flush()

        log_audit(
            db,
            action="RECEIPT_SCANNED",
            resource_type="document",
            resource_id=str(doc.id),
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            details=f"Scanned {doc.original_filename} (ocr={ocr_status}, ai={ai_status}).",
        )
        db.commit()
        db.refresh(doc)
    except Exception:
        db.rollback()
        delete_stored_file(provider, storage_key, safe_mime)
        raise

    return OCRScanResponse(
        document=_serialize_doc(doc),
        raw_ocr_text=ocr_text,
        ocr_engine=ocr_engine,
        ocr_status=ocr_status,
        ai_status=ai_status,
        ai_message=ai_message,
        extracted_fields=extracted_fields,
        field_confidence=field_confidence,
        requires_user_review=True,
    )


@router.post("/upload", response_model=DocumentResponse, status_code=status.HTTP_201_CREATED)
async def upload_product_document(
    product_id: int = Form(...),
    doc_type: str = Form("receipt"),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    normalized_doc_type = (doc_type or "receipt").strip().lower()
    if normalized_doc_type not in ALLOWED_DOC_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported document type. Allowed: {', '.join(sorted(ALLOWED_DOC_TYPES))}.",
        )

    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if product.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not authorized to upload to this product.")

    content = await read_upload_bytes_limited(file)
    safe_ext, safe_mime = validate_upload_file(file, content)
    safe_filename = sanitize_upload_filename(file.filename, safe_ext)

    provider, storage_key, storage_url = store_document_bytes(
        content=content,
        original_filename=safe_filename,
        mime_type=safe_mime,
        user_id=current_user.id,
    )

    try:
        ocr_text, _, ocr_status = extract_text_from_document(content, safe_mime)

        doc = Document(
            user_id=current_user.id,
            product_id=product.id,
            doc_type=normalized_doc_type,
            original_filename=safe_filename,
            mime_type=safe_mime,
            file_size_bytes=len(content),
            storage_provider=provider,
            storage_key=storage_key,
            storage_url=storage_url,
            ocr_text=ocr_text or None,
            ocr_status=ocr_status,
            is_verified=False,
        )
        db.add(doc)
        db.flush()

        add_passport_event(
            db,
            product_id=product.id,
            actor_user_id=current_user.id,
            event_type="document",
            title=f"Document Attached ({normalized_doc_type}): {doc.original_filename}",
            description=f"Uploaded file ({len(content) // 1024} KB). Pending verification.",
            is_verified=False,
            contains_sensitive_data=normalized_doc_type in ("receipt", "repair_invoice"),
        )
        log_audit(
            db,
            action="DOCUMENT_UPLOADED",
            resource_type="document",
            resource_id=str(doc.id),
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            details=f"Uploaded {doc.original_filename} ({normalized_doc_type}) to product {product.product_uid}.",
        )
        db.commit()
        db.refresh(doc)
    except Exception:
        db.rollback()
        delete_stored_file(provider, storage_key, safe_mime)
        raise
    return _serialize_doc(doc)


@router.get("/product/{product_id}", response_model=List[DocumentResponse])
def list_product_documents(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = db.query(Product).filter(Product.id == product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if product.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    docs = db.query(Document).filter(Document.product_id == product_id).order_by(Document.created_at.desc()).all()
    return [_serialize_doc(d) for d in docs]


def _authorize_document_access(db: Session, doc: Document, current_user: User) -> None:
    if current_user.role == "admin":
        return
    if doc.product_id is not None:
        product = db.query(Product).filter(Product.id == doc.product_id).first()
        if not product or product.user_id != current_user.id:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return
    if doc.user_id != current_user.id:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")


@router.get("/{document_id}/download")
def download_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    _authorize_document_access(db, doc, current_user)

    if doc.storage_provider == "cloudinary":
        signed = get_cloudinary_signed_url(doc.storage_key, doc.mime_type)
        if signed:
            return RedirectResponse(url=signed, headers={"Cache-Control": "private, no-store"})
        if doc.storage_url and doc.storage_url.startswith("https://res.cloudinary.com/"):
            return RedirectResponse(url=doc.storage_url, headers={"Cache-Control": "private, no-store"})
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Remote file unavailable.")

    path = get_local_file_path(doc.storage_key)
    canonical_ext = CANONICAL_EXT_BY_MIME.get(doc.mime_type, Path(doc.storage_key).suffix or ".bin")
    safe_name = sanitize_upload_filename(doc.original_filename, canonical_ext)
    return FileResponse(
        path=str(path),
        media_type=doc.mime_type,
        filename=safe_name,
        headers={
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")
    _authorize_document_access(db, doc, current_user)

    other_refs = (
        db.query(Document)
        .filter(
            Document.id != doc.id,
            Document.storage_provider == doc.storage_provider,
            Document.storage_key == doc.storage_key,
        )
        .count()
    )
    provider = doc.storage_provider
    storage_key = doc.storage_key
    mime_type = doc.mime_type
    doc_id = doc.id
    orig_name = doc.original_filename

    if other_refs == 0 and provider == "local":
        resolve_safe_local_path(storage_key)

    db.delete(doc)
    db.commit()

    file_deleted = False
    if other_refs > 0:
        cleanup_status = "retained_shared"
    else:
        file_deleted = delete_stored_file(provider, storage_key, mime_type)
        cleanup_status = "deleted" if file_deleted else "failed"

    log_audit(
        db,
        action="DOCUMENT_DELETED",
        resource_type="document",
        resource_id=str(doc_id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Deleted document #{doc_id} ({orig_name}, cleanup={cleanup_status}).",
    )
    if other_refs == 0 and not file_deleted:
        logger.error("Physical file cleanup failed for deleted document #%s (provider=%s, key=%s).", doc_id, provider, storage_key)
        log_audit(
            db,
            action="DOCUMENT_FILE_CLEANUP_FAILED",
            resource_type="document",
            resource_id=str(doc_id),
            actor_user_id=current_user.id,
            actor_email=current_user.email,
            details=f"Physical file cleanup failed for deleted document #{doc_id} ({orig_name}, provider={provider}).",
        )
    db.commit()

    return {
        "message": (
            "Document deleted."
            if cleanup_status != "failed"
            else "Document record deleted, but physical file cleanup failed and was logged for review."
        ),
        "file_deleted": bool(file_deleted),
        "cleanup_status": cleanup_status,
    }
