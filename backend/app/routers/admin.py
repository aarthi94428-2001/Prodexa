from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.config import get_settings
from app.core.security import require_admin
from app.db.database import get_db
from app.models.alert import Alert
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.models.ownership_transfer import OwnershipTransfer
from app.models.passport_event import PassportEvent
from app.models.product import Product
from app.models.repair_record import RepairRecord
from app.models.user import User
from app.models.warranty_claim import WarrantyClaim
from app.routers.claims import _serialize_claim
from app.routers.products import serialize_product
from app.schemas.admin import (
    AdminStatsResponse,
    AdminUserUpdate,
    AdminClaimModeration,
    AdminVerificationAction,
    AdminDocumentSummary,
    AdminProductPassportOverview,
    AuditLogResponse,
)
from app.schemas.auth import UserResponse
from app.schemas.claim import ALLOWED_CLAIM_STATUSES, ClaimResponse
from app.schemas.passport import PassportEventResponse, OwnershipTransferResponse
from app.schemas.product import ProductResponse
from app.services.audit_service import log_audit
from app.services.claim_lifecycle_service import apply_claim_status_change
from app.services.health_score_service import sync_product_health
from app.services.storage_service import (
    cleanup_abandoned_unlinked_documents,
    cleanup_unreferenced_local_files,
)
from app.services.verification_guard_service import (
    assess_document_sample_or_demo,
    assess_event_sample_or_demo,
    assess_product_sample_or_demo,
)

router = APIRouter(prefix="/admin", tags=["Admin Governance"])


@router.get("/stats", response_model=AdminStatsResponse)
def get_admin_stats(
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    total_users = db.query(User).count()
    active_users = db.query(User).filter(User.is_active == True).count()
    total_products = db.query(Product).count()
    total_documents = db.query(Document).count()
    total_claims = db.query(WarrantyClaim).count()
    total_repairs = db.query(RepairRecord).count()
    total_alerts = db.query(Alert).count()
    avg_health = db.query(func.avg(Product.health_score)).scalar() or 0.0

    rows = db.query(WarrantyClaim.status, func.count(WarrantyClaim.id)).group_by(WarrantyClaim.status).all()
    claims_by_status = {status_name: count for status_name, count in rows}

    return AdminStatsResponse(
        total_users=total_users,
        active_users=active_users,
        total_products=total_products,
        total_documents=total_documents,
        total_claims=total_claims,
        claims_by_status=claims_by_status,
        total_repairs=total_repairs,
        total_alerts=total_alerts,
        average_health_score=round(float(avg_health), 1),
    )


@router.get("/users", response_model=List[UserResponse])
def list_all_users(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=250),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.created_at.desc()).offset(skip).limit(limit).all()
    return [UserResponse.model_validate(u) for u in users]


@router.patch("/users/{user_id}", response_model=UserResponse)
def update_user_account(
    user_id: int,
    payload: AdminUserUpdate,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found.")

    if user.id == admin.id and (payload.is_active is False or (payload.role and payload.role != "admin")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Administrators cannot deactivate or demote their own active session.",
        )

    if payload.role is not None:
        if payload.role not in ("user", "admin"):
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Role must be 'user' or 'admin'.")
        user.role = payload.role
    if payload.is_active is not None:
        user.is_active = payload.is_active

    log_audit(
        db,
        action="ADMIN_USER_UPDATED",
        resource_type="user",
        resource_id=str(user.id),
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=f"Updated user {user.email}: role={user.role}, is_active={user.is_active}.",
    )
    db.commit()
    db.refresh(user)
    return UserResponse.model_validate(user)


@router.get("/products", response_model=List[ProductResponse])
def list_all_products(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=250),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    products = (
        db.query(Product)
        .options(
            joinedload(Product.warranty),
            joinedload(Product.owner),
            selectinload(Product.documents),
        )
        .order_by(Product.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [serialize_product(p) for p in products]


@router.get("/products/{product_id}/inspection", response_model=AdminProductPassportOverview)
def inspect_product_passport(
    product_id: int,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    settings = get_settings()
    product = (
        db.query(Product)
        .options(joinedload(Product.warranty), joinedload(Product.owner))
        .filter(Product.id == product_id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    events = (
        db.query(PassportEvent)
        .filter(PassportEvent.product_id == product.id)
        .order_by(PassportEvent.event_date.desc(), PassportEvent.id.desc())
        .all()
    )
    docs = (
        db.query(Document)
        .filter(Document.product_id == product.id)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .all()
    )
    transfers = (
        db.query(OwnershipTransfer)
        .filter(OwnershipTransfer.product_id == product.id)
        .order_by(OwnershipTransfer.transfer_date.desc())
        .all()
    )

    prod_is_sample, prod_sample_reason = assess_product_sample_or_demo(
        product,
        owner=product.owner,
        documents=docs,
    )

    doc_summaries = []
    for d in docs:
        doc_is_sample, _ = assess_document_sample_or_demo(d, product=product, owner=product.owner)
        doc_summaries.append(
            AdminDocumentSummary(
                id=d.id,
                product_id=d.product_id,
                doc_type=d.doc_type,
                original_filename=d.original_filename,
                mime_type=d.mime_type,
                file_size_bytes=d.file_size_bytes,
                storage_provider=d.storage_provider,
                ocr_status=d.ocr_status,
                is_verified=d.is_verified,
                is_sample_or_demo=doc_is_sample,
                created_at=d.created_at,
                download_url=f"{settings.API_V1_PREFIX}/documents/{d.id}/download",
            )
        )

    verified_events_count = sum(1 for e in events if e.is_verified)
    verified_docs_count = sum(1 for d in docs if d.is_verified)

    return AdminProductPassportOverview(
        product=serialize_product(product),
        owner_display_name=product.owner.full_name if product.owner else "Owner",
        is_sample_or_demo=prod_is_sample,
        sample_or_demo_reason=prod_sample_reason,
        events=[PassportEventResponse.model_validate(e) for e in events],
        documents=doc_summaries,
        transfers=[OwnershipTransferResponse.model_validate(t) for t in transfers],
        verified_events_count=verified_events_count,
        total_events_count=len(events),
        verified_documents_count=verified_docs_count,
        total_documents_count=len(docs),
    )


def _reject_if_sample_or_demo(is_sample: bool, reason: str | None) -> None:
    if is_sample:
        detail = (
            "Fictional sample or demo records cannot be verified or modified via verification controls."
        )
        if reason:
            detail = f"{detail} ({reason})"
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def _load_product_context(db: Session, product_id: int | None):
    if product_id is None:
        return None, None, []
    product = (
        db.query(Product)
        .options(joinedload(Product.owner), joinedload(Product.documents))
        .filter(Product.id == product_id)
        .first()
    )
    if not product:
        return None, None, []
    return product, product.owner, list(product.documents or [])


@router.post("/events/{event_id}/verify")
def verify_passport_event(
    event_id: int,
    payload: AdminVerificationAction,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not payload.confirmed_genuine:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed_genuine=true) is required to verify a passport event.",
        )

    event = db.query(PassportEvent).filter(PassportEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passport event not found.")

    product, owner, prod_docs = _load_product_context(db, event.product_id)
    is_sample, sample_reason = assess_event_sample_or_demo(
        event, product=product, owner=owner, documents=prod_docs
    )
    _reject_if_sample_or_demo(is_sample, sample_reason)

    if event.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passport event is already verified.",
        )

    if payload.evidence_document_id is not None:
        evidence_doc = db.query(Document).filter(Document.id == payload.evidence_document_id).first()
        if not evidence_doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Evidence document not found.")
        if evidence_doc.product_id != event.product_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Evidence document does not belong to the same product as this event.",
            )
        ev_prod, ev_owner, _ = _load_product_context(db, evidence_doc.product_id)
        ev_doc_sample, ev_doc_reason = assess_document_sample_or_demo(
            evidence_doc, product=ev_prod, owner=ev_owner
        )
        _reject_if_sample_or_demo(ev_doc_sample, ev_doc_reason)

    source_label = payload.verification_source or f"Admin Verified ({admin.email})"
    event.is_verified = True
    event.verification_source = source_label

    log_audit(
        db,
        action="ADMIN_PASSPORT_EVENT_VERIFIED",
        resource_type="passport_event",
        resource_id=str(event.id),
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=f"Verified passport event #{event.id} on product #{event.product_id}.",
        metadata_json={
            "product_id": event.product_id,
            "event_type": event.event_type,
            "reason": payload.reason,
            "verification_source": source_label,
            "evidence_document_id": payload.evidence_document_id,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(event)
    return {
        "message": "Passport event verified.",
        "event_id": event.id,
        "is_verified": event.is_verified,
        "verification_source": event.verification_source,
        "event": PassportEventResponse.model_validate(event),
    }


@router.post("/events/{event_id}/revoke")
def revoke_passport_event_verification(
    event_id: int,
    payload: AdminVerificationAction,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    event = db.query(PassportEvent).filter(PassportEvent.id == event_id).first()
    if not event:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passport event not found.")

    product, owner, prod_docs = _load_product_context(db, event.product_id)
    is_sample, sample_reason = assess_event_sample_or_demo(
        event, product=product, owner=owner, documents=prod_docs
    )
    _reject_if_sample_or_demo(is_sample, sample_reason)

    if not event.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Passport event is not currently verified.",
        )

    previous_source = event.verification_source
    event.is_verified = False
    event.verification_source = None

    log_audit(
        db,
        action="ADMIN_PASSPORT_EVENT_REVOKED",
        resource_type="passport_event",
        resource_id=str(event.id),
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=f"Revoked verification on passport event #{event.id} (product #{event.product_id}).",
        metadata_json={
            "product_id": event.product_id,
            "event_type": event.event_type,
            "reason": payload.reason,
            "previous_verification_source": previous_source,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(event)
    return {
        "message": "Passport event verification revoked.",
        "event_id": event.id,
        "is_verified": event.is_verified,
        "verification_source": event.verification_source,
        "event": PassportEventResponse.model_validate(event),
    }


@router.post("/documents/{document_id}/verify")
def verify_document(
    document_id: int,
    payload: AdminVerificationAction,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if not payload.confirmed_genuine:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Explicit confirmation (confirmed_genuine=true) is required to verify a document.",
        )

    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    product, owner, _ = _load_product_context(db, doc.product_id)
    if owner is None:
        owner = db.query(User).filter(User.id == doc.user_id).first()
    is_sample, sample_reason = assess_document_sample_or_demo(doc, product=product, owner=owner)
    _reject_if_sample_or_demo(is_sample, sample_reason)

    if doc.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document is already verified.",
        )

    doc.is_verified = True
    log_audit(
        db,
        action="ADMIN_DOCUMENT_VERIFIED",
        resource_type="document",
        resource_id=str(doc.id),
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=f"Verified document #{doc.id} ({doc.doc_type}) on product #{doc.product_id}.",
        metadata_json={
            "product_id": doc.product_id,
            "doc_type": doc.doc_type,
            "reason": payload.reason,
            "verification_source": payload.verification_source,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(doc)
    return {
        "message": "Document verified.",
        "document_id": doc.id,
        "is_verified": doc.is_verified,
    }


@router.post("/documents/{document_id}/revoke")
def revoke_document_verification(
    document_id: int,
    payload: AdminVerificationAction,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    doc = db.query(Document).filter(Document.id == document_id).first()
    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    product, owner, _ = _load_product_context(db, doc.product_id)
    if owner is None:
        owner = db.query(User).filter(User.id == doc.user_id).first()
    is_sample, sample_reason = assess_document_sample_or_demo(doc, product=product, owner=owner)
    _reject_if_sample_or_demo(is_sample, sample_reason)

    if not doc.is_verified:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Document is not currently verified.",
        )

    doc.is_verified = False
    log_audit(
        db,
        action="ADMIN_DOCUMENT_REVOKED",
        resource_type="document",
        resource_id=str(doc.id),
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=f"Revoked verification on document #{doc.id} (product #{doc.product_id}).",
        metadata_json={
            "product_id": doc.product_id,
            "doc_type": doc.doc_type,
            "reason": payload.reason,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(doc)
    return {
        "message": "Document verification revoked.",
        "document_id": doc.id,
        "is_verified": doc.is_verified,
    }


@router.get("/claims", response_model=List[ClaimResponse])
def list_all_claims(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=250),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    claims = (
        db.query(WarrantyClaim)
        .options(
            joinedload(WarrantyClaim.product).joinedload(Product.owner),
            joinedload(WarrantyClaim.product).selectinload(Product.documents),
        )
        .order_by(WarrantyClaim.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [_serialize_claim(c) for c in claims]


@router.patch("/claims/{claim_id}", response_model=ClaimResponse)
def moderate_claim(
    claim_id: int,
    payload: AdminClaimModeration,
    request: Request,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    claim = (
        db.query(WarrantyClaim)
        .options(
            joinedload(WarrantyClaim.product).joinedload(Product.owner),
            joinedload(WarrantyClaim.product).selectinload(Product.documents),
        )
        .filter(WarrantyClaim.id == claim_id)
        .first()
    )
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Claim not found.")

    target_status = payload.status if payload.status is not None else claim.status
    if target_status not in ALLOWED_CLAIM_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid status. Allowed: {', '.join(ALLOWED_CLAIM_STATUSES)}",
        )

    is_sample = False
    if claim.product:
        is_sample, _ = assess_product_sample_or_demo(
            claim.product,
            owner=getattr(claim.product, "owner", None),
            documents=list(claim.product.documents or []),
        )
    if is_sample and target_status != "Draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Sample or demo claims must remain in Draft status. Admins may add notes or update flags, "
                "but cannot transition sample claims to non-Draft statuses."
            ),
        )

    old_status = claim.status
    if payload.admin_notes is not None:
        claim.admin_notes = payload.admin_notes
    if payload.is_flagged is not None:
        claim.is_flagged = payload.is_flagged

    status_changed = apply_claim_status_change(
        db,
        claim=claim,
        new_status=target_status,
        actor_user=admin,
        notes=payload.admin_notes,
        write_audit_log=False,
    )
    if status_changed and claim.product:
        db.flush()
        sync_product_health(claim.product)

    now = datetime.now(timezone.utc)
    log_audit(
        db,
        action="ADMIN_CLAIM_MODERATED",
        resource_type="warranty_claim",
        resource_id=str(claim.id),
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=(
            f"Moderated claim {claim.claim_number}: "
            f"status={old_status}->{claim.status}, flagged={claim.is_flagged}."
        ),
        metadata_json={
            "claim_number": claim.claim_number,
            "product_id": claim.product_id,
            "old_status": old_status,
            "new_status": claim.status,
            "actor_email": admin.email,
            "timestamp": now.isoformat(),
            "flagged": claim.is_flagged,
        },
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


@router.get("/audit-logs", response_model=List[AuditLogResponse])
def list_audit_logs(
    limit: int = 100,
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    logs = db.query(AuditLog).order_by(AuditLog.created_at.desc()).limit(min(limit, 250)).all()
    return [AuditLogResponse.model_validate(entry) for entry in logs]


@router.post("/documents/cleanup-orphans")
def cleanup_orphaned_document_uploads(
    request: Request,
    min_file_age_seconds: int = Query(default=3600, ge=0, le=86400 * 30),
    clean_stale_unlinked_docs: bool = Query(default=False),
    max_unlinked_age_hours: int = Query(default=24, ge=1, le=24 * 365),
    admin: User = Depends(require_admin),
    db: Session = Depends(get_db),
):
    unlinked_summary = (
        cleanup_abandoned_unlinked_documents(db, max_age_hours=max_unlinked_age_hours)
        if clean_stale_unlinked_docs
        else {"deleted_document_count": 0, "deleted_document_ids": []}
    )
    file_summary = cleanup_unreferenced_local_files(db, min_age_seconds=min_file_age_seconds)

    log_audit(
        db,
        action="ADMIN_ORPHAN_CLEANUP",
        resource_type="document",
        resource_id=None,
        actor_user_id=admin.id,
        actor_email=admin.email,
        details=(
            f"Orphan cleanup: removed {file_summary['deleted_count']} unreferenced disk files "
            f"and {unlinked_summary['deleted_document_count']} stale unlinked documents."
        ),
        ip_address=request.client.host if request.client else None,
    )
    db.commit()
    return {
        "unreferenced_files": file_summary,
        "stale_unlinked_documents": unlinked_summary,
    }
