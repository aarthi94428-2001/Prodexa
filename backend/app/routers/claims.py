from datetime import datetime, timezone
from typing import List
import uuid
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.security import get_current_user, verify_claim_analysis_token
from app.db.database import get_db
from app.models.claim_status_history import ClaimStatusHistory
from app.models.product import Product
from app.models.user import User
from app.models.warranty_claim import WarrantyClaim
from app.routers.products import get_owned_product
from app.schemas.claim import (
    ALLOWED_CLAIM_STATUSES,
    ClaimAnalyzeRequest,
    ClaimCreate,
    ClaimUpdate,
    ClaimResponse,
    ClaimDraftResponse,
    ClaimStatusHistoryResponse,
)
from app.services.audit_service import log_audit
from app.services.claim_assistant_service import (
    ensure_demo_claim_email_label,
    evaluate_preliminary_claim,
)
from app.services.claim_lifecycle_service import (
    apply_claim_status_change,
    record_claim_creation,
)
from app.services.health_score_service import sync_product_health
from app.services.passport_service import add_passport_event
from app.services.verification_guard_service import assess_product_sample_or_demo

router = APIRouter(prefix="/claims", tags=["Warranty Claims"])


def _serialize_claim(claim: WarrantyClaim) -> ClaimResponse:
    is_sample = False
    sample_reason = None
    if claim.product:
        is_sample, sample_reason = assess_product_sample_or_demo(
            claim.product,
            owner=getattr(claim.product, "owner", None),
            documents=list(claim.product.documents or []),
        )
    return ClaimResponse(
        id=claim.id,
        claim_number=claim.claim_number,
        product_id=claim.product_id,
        product_name=f"{claim.product.brand} {claim.product.name}" if claim.product else None,
        product_uid=claim.product.product_uid if claim.product else None,
        is_sample_or_demo=is_sample,
        sample_or_demo_reason=sample_reason,
        user_id=claim.user_id,
        issue_summary=claim.issue_summary,
        issue_description=claim.issue_description,
        issue_date=claim.issue_date,
        preliminary_eligibility=claim.preliminary_eligibility,
        eligibility_reason=claim.eligibility_reason,
        document_checklist=claim.document_checklist,
        claim_email_draft=claim.claim_email_draft,
        status=claim.status,
        admin_notes=claim.admin_notes,
        submitted_at=claim.submitted_at,
        resolved_at=claim.resolved_at,
        is_flagged=claim.is_flagged,
        created_at=claim.created_at,
        updated_at=claim.updated_at,
    )


@router.post("/analyze", response_model=ClaimDraftResponse)
def analyze_claim_draft(
    payload: ClaimAnalyzeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, payload.product_id, current_user)
    return evaluate_preliminary_claim(
        product=product,
        owner=current_user,
        issue_summary=payload.issue_summary,
        issue_description=payload.issue_description,
        issue_date=payload.issue_date,
    )


@router.get("", response_model=List[ClaimResponse])
def list_my_claims(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claims = (
        db.query(WarrantyClaim)
        .options(
            joinedload(WarrantyClaim.product).joinedload(Product.owner),
            joinedload(WarrantyClaim.product).selectinload(Product.documents),
        )
        .filter(WarrantyClaim.user_id == current_user.id)
        .order_by(WarrantyClaim.created_at.desc())
        .all()
    )
    return [_serialize_claim(c) for c in claims]


@router.post("", response_model=ClaimResponse, status_code=status.HTTP_201_CREATED)
def create_claim(
    payload: ClaimCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.status not in ALLOWED_CLAIM_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid claim status. Allowed: {', '.join(ALLOWED_CLAIM_STATUSES)}",
        )

    product = get_owned_product(db, payload.product_id, current_user)
    is_sample, _ = assess_product_sample_or_demo(
        product,
        owner=getattr(product, "owner", None) or current_user,
        documents=list(product.documents or []),
    )
    if is_sample and payload.status != "Draft":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Sample or demo products cannot be submitted or logged as genuine manufacturer claims. "
                "You may only save a clearly labelled demo Draft for testing."
            ),
        )

    verify_claim_analysis_token(
        payload.analysis_token,
        user_id=current_user.id,
        product_id=product.id,
        issue_summary=payload.issue_summary,
        issue_description=payload.issue_description,
    )
    evaluation = evaluate_preliminary_claim(
        product=product,
        owner=current_user,
        issue_summary=payload.issue_summary,
        issue_description=payload.issue_description,
        issue_date=payload.issue_date,
    )

    email_draft = payload.claim_email_draft or evaluation.claim_email_draft
    if is_sample:
        email_draft = ensure_demo_claim_email_label(email_draft)

    claim_num = f"CLM-{datetime.now(timezone.utc).year}-{uuid.uuid4().hex[:6].upper()}"
    now = datetime.now(timezone.utc)
    claim = WarrantyClaim(
        claim_number=claim_num,
        product_id=product.id,
        user_id=current_user.id,
        issue_summary=payload.issue_summary.strip(),
        issue_description=payload.issue_description.strip(),
        issue_date=payload.issue_date or now,
        preliminary_eligibility=evaluation.preliminary_eligibility,
        eligibility_reason=evaluation.eligibility_reason,
        document_checklist=[item.model_dump() for item in evaluation.document_checklist],
        claim_email_draft=email_draft,
        status=payload.status,
        submitted_at=now if payload.status == "Submitted" else None,
        resolved_at=now if payload.status == "Resolved" else None,
    )
    db.add(claim)
    db.flush()

    add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type="claim",
        title=(
            f"Demo Draft Claim {claim.claim_number} (Testing Only)"
            if is_sample
            else f"Warranty Claim {claim.claim_number} ({claim.status})"
        ),
        description=claim.issue_summary,
        is_verified=False,
    )

    record_claim_creation(
        db,
        claim=claim,
        actor_user=current_user,
        notes=(
            "Demo Draft saved for testing only (sample/demo record — not for manufacturer submission)."
            if is_sample
            else None
        ),
    )

    db.refresh(product)
    sync_product_health(product)

    log_audit(
        db,
        action="CLAIM_CREATED",
        resource_type="warranty_claim",
        resource_id=str(claim.id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Created claim {claim.claim_number} for {product.product_uid} with status {claim.status}.",
    )
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


def _get_owned_claim(db: Session, claim_id: int, user: User) -> WarrantyClaim:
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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warranty claim not found.")
    if claim.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
    return claim


@router.get("/{claim_id}", response_model=ClaimResponse)
def get_claim_detail(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_owned_claim(db, claim_id, current_user)
    return _serialize_claim(claim)


@router.get("/{claim_id}/history", response_model=List[ClaimStatusHistoryResponse])
def get_claim_status_history(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_owned_claim(db, claim_id, current_user)
    rows = (
        db.query(ClaimStatusHistory)
        .options(joinedload(ClaimStatusHistory.changed_by))
        .filter(ClaimStatusHistory.claim_id == claim.id)
        .order_by(ClaimStatusHistory.created_at.asc(), ClaimStatusHistory.id.asc())
        .all()
    )
    return [
        ClaimStatusHistoryResponse(
            id=row.id,
            claim_id=row.claim_id,
            previous_status=row.previous_status,
            new_status=row.new_status,
            changed_by_user_id=row.changed_by_user_id,
            changed_by_name=row.changed_by.full_name if row.changed_by else None,
            notes=row.notes,
            created_at=row.created_at,
        )
        for row in rows
    ]


@router.patch("/{claim_id}", response_model=ClaimResponse)
def update_claim(
    claim_id: int,
    payload: ClaimUpdate,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = _get_owned_claim(db, claim_id, current_user)
    product = get_owned_product(db, claim.product_id, current_user)
    is_sample, _ = assess_product_sample_or_demo(
        product,
        owner=getattr(product, "owner", None) or current_user,
        documents=list(product.documents or []),
    )

    if payload.status is not None:
        if payload.status not in ALLOWED_CLAIM_STATUSES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid status. Allowed: {', '.join(ALLOWED_CLAIM_STATUSES)}",
            )
        if is_sample and payload.status != "Draft":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=(
                    "Sample or demo claims must remain in Draft status and cannot be submitted or resolved "
                    "as genuine manufacturer claims."
                ),
            )
        apply_claim_status_change(
            db,
            claim=claim,
            new_status=payload.status,
            actor_user=current_user,
            notes=payload.notes.strip() if payload.notes else None,
            audit_action="CLAIM_STATUS_UPDATED",
            ip_address=request.client.host if request.client else None,
            write_audit_log=True,
        )

    issue_changed = False
    if payload.issue_summary is not None:
        claim.issue_summary = payload.issue_summary.strip()
        issue_changed = True
    if payload.issue_description is not None:
        claim.issue_description = payload.issue_description.strip()
        issue_changed = True

    if issue_changed and claim.status == "Draft":
        re_eval = evaluate_preliminary_claim(
            product=product,
            owner=getattr(product, "owner", None) or current_user,
            issue_summary=claim.issue_summary,
            issue_description=claim.issue_description,
            issue_date=claim.issue_date,
        )
        claim.preliminary_eligibility = re_eval.preliminary_eligibility
        claim.eligibility_reason = re_eval.eligibility_reason
        claim.document_checklist = [item.model_dump() for item in re_eval.document_checklist]

    if payload.claim_email_draft is not None:
        claim.claim_email_draft = (
            ensure_demo_claim_email_label(payload.claim_email_draft)
            if is_sample
            else payload.claim_email_draft
        )

    db.flush()
    sync_product_health(product)
    db.commit()
    db.refresh(claim)
    return _serialize_claim(claim)


@router.delete("/{claim_id}")
def delete_claim(
    claim_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    claim = db.query(WarrantyClaim).filter(WarrantyClaim.id == claim_id).first()
    if not claim:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Warranty claim not found.")
    if claim.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    product = get_owned_product(db, claim.product_id, current_user)
    db.delete(claim)
    db.flush()
    db.refresh(product)
    sync_product_health(product)
    db.commit()
    return {"message": "Warranty claim deleted."}
