from datetime import datetime, timezone
from typing import List
import secrets
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.ownership_transfer import OwnershipTransfer
from app.models.passport_event import PassportEvent
from app.models.product import Product
from app.models.user import User
from app.routers.products import get_owned_product, serialize_product, _compute_warranty_status
from app.schemas.passport import (
    PassportEventCreate,
    PassportEventResponse,
    OwnershipTransferCreate,
    OwnershipTransferResponse,
    PendingTransferResponse,
    PassportShareToggle,
    PassportResponse,
    PublicPassportResponse,
    PublicPassportProduct,
    PublicPassportEvent,
)
from app.services.alert_service import sync_warranty_expiry_alerts_for_user
from app.services.audit_service import log_audit
from app.services.passport_service import add_passport_event, mask_serial
from app.services.verification_guard_service import assess_product_sample_or_demo

router = APIRouter(prefix="/passport", tags=["Digital Product Passport"])


def _serialize_transfer(t: OwnershipTransfer, current_user: User) -> OwnershipTransferResponse:
    can_view_email = (
        current_user.role == "admin"
        or current_user.id in (t.from_user_id, t.to_user_id)
    )
    return OwnershipTransferResponse(
        id=t.id,
        product_id=t.product_id,
        from_user_id=t.from_user_id,
        to_user_id=t.to_user_id,
        from_owner_name=t.from_owner_name,
        to_owner_name=t.to_owner_name,
        to_owner_email=t.to_owner_email if can_view_email else None,
        transfer_date=t.transfer_date,
        accepted_at=t.accepted_at,
        responded_at=t.responded_at,
        transfer_notes=t.transfer_notes,
        status=t.status,
        is_verified=t.is_verified,
        created_at=t.created_at,
    )


@router.get("/product/{product_id}", response_model=PassportResponse)
def get_product_passport(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    events = (
        db.query(PassportEvent)
        .filter(PassportEvent.product_id == product.id)
        .order_by(PassportEvent.event_date.desc(), PassportEvent.id.desc())
        .all()
    )
    transfers = (
        db.query(OwnershipTransfer)
        .filter(OwnershipTransfer.product_id == product.id)
        .order_by(OwnershipTransfer.created_at.desc(), OwnershipTransfer.id.desc())
        .all()
    )
    verified_count = sum(1 for e in events if e.is_verified)

    return PassportResponse(
        product=serialize_product(product),
        events=[PassportEventResponse.model_validate(e) for e in events],
        transfers=[_serialize_transfer(t, current_user) for t in transfers],
        verified_events_count=verified_count,
        total_events_count=len(events),
    )


@router.post("/product/{product_id}/events", response_model=PassportEventResponse, status_code=status.HTTP_201_CREATED)
def add_custom_passport_event(
    product_id: int,
    payload: PassportEventCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    # Only verified records should be marked verified; user-submitted manual notes cannot self-verify
    is_verified = False
    event = add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type=payload.event_type,
        title=payload.title.strip(),
        description=payload.description,
        event_date=payload.event_date,
        is_verified=is_verified,
        contains_sensitive_data=payload.contains_sensitive_data,
    )
    db.commit()
    db.refresh(event)
    return PassportEventResponse.model_validate(event)


@router.post("/product/{product_id}/share")
def toggle_passport_sharing(
    product_id: int,
    payload: PassportShareToggle,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    was_enabled = bool(product.share_enabled)
    product.share_enabled = payload.share_enabled
    if payload.share_enabled:
        if not product.share_token or not was_enabled:
            product.share_token = secrets.token_urlsafe(24)
        product.share_approved_at = datetime.now(timezone.utc)
    else:
        product.share_token = None
        product.share_approved_at = None

    log_audit(
        db,
        action="PASSPORT_SHARE_UPDATED",
        resource_type="product",
        resource_id=str(product.id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Public passport sharing set to {payload.share_enabled} for {product.product_uid}.",
    )
    db.commit()
    db.refresh(product)

    return {
        "share_enabled": product.share_enabled,
        "share_token": product.share_token if product.share_enabled else None,
        "public_path": f"/passport/{product.share_token}" if product.share_enabled else None,
        "share_approved_at": product.share_approved_at,
    }


@router.post("/product/{product_id}/transfer", response_model=OwnershipTransferResponse, status_code=status.HTTP_201_CREATED)
def record_ownership_transfer(
    product_id: int,
    payload: OwnershipTransferCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    if product.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the current product owner can initiate an ownership transfer.",
        )

    recipient_email = payload.to_owner_email.strip().lower()
    if recipient_email == current_user.email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot transfer ownership of a product to your own account.",
        )

    target_user = db.query(User).filter(User.email == recipient_email).first()
    if not target_user or not target_user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recipient must have an existing active Prodexa account.",
        )

    if current_user.is_demo and not target_user.is_demo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo accounts cannot transfer products to non-demo accounts.",
        )

    existing_pending = (
        db.query(OwnershipTransfer)
        .filter(
            OwnershipTransfer.product_id == product.id,
            OwnershipTransfer.status == "Pending",
        )
        .first()
    )
    if existing_pending:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="A pending ownership transfer already exists for this product.",
        )

    clean_recipient_name = (payload.to_owner_name or "").strip()
    if payload.to_owner_name is not None and clean_recipient_name and len(clean_recipient_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Recipient display name must be at least 2 characters.",
        )
    recipient_display = clean_recipient_name or target_user.full_name

    now = datetime.now(timezone.utc)
    transfer = OwnershipTransfer(
        product_id=product.id,
        from_user_id=current_user.id,
        to_user_id=target_user.id,
        from_owner_name=current_user.full_name,
        to_owner_name=recipient_display,
        to_owner_email=target_user.email,
        transfer_date=now,
        transfer_notes=payload.transfer_notes.strip() if payload.transfer_notes else None,
        status="Pending",
        is_verified=False,
    )
    db.add(transfer)
    db.flush()

    add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type="ownership_transfer",
        title=f"Ownership Transfer Requested: {current_user.full_name} → {recipient_display}",
        description=transfer.transfer_notes or "Pending explicit acceptance by recipient.",
        is_verified=False,
        contains_sensitive_data=True,
    )

    log_audit(
        db,
        action="OWNERSHIP_TRANSFER_REQUESTED",
        resource_type="ownership_transfer",
        resource_id=str(transfer.id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Requested ownership transfer of {product.product_uid} to {target_user.email}.",
        metadata_json={
            "transfer_id": transfer.id,
            "product_id": product.id,
            "from_user_id": current_user.id,
            "to_user_id": target_user.id,
            "status": "Pending",
        },
    )
    db.commit()
    db.refresh(transfer)
    return _serialize_transfer(transfer, current_user)


@router.get("/transfers/pending", response_model=List[PendingTransferResponse])
def list_pending_transfers(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = (
        db.query(OwnershipTransfer)
        .options(
            joinedload(OwnershipTransfer.product).joinedload(Product.warranty),
            joinedload(OwnershipTransfer.product).joinedload(Product.owner),
            joinedload(OwnershipTransfer.product).selectinload(Product.documents),
        )
        .filter(
            OwnershipTransfer.to_user_id == current_user.id,
            OwnershipTransfer.status == "Pending",
        )
        .order_by(OwnershipTransfer.created_at.desc(), OwnershipTransfer.id.desc())
        .all()
    )

    result: List[PendingTransferResponse] = []
    for t in rows:
        p = t.product
        if not p:
            continue
        w_status, _ = _compute_warranty_status(p.warranty)
        is_sample, _ = assess_product_sample_or_demo(
            p,
            owner=getattr(p, "owner", None),
            documents=list(p.documents or []),
        )
        result.append(
            PendingTransferResponse(
                id=t.id,
                product_id=p.id,
                product_uid=p.product_uid,
                product_name=p.name,
                brand=p.brand,
                model_number=p.model_number,
                category=p.category,
                warranty_status=w_status,
                from_owner_name=t.from_owner_name,
                to_owner_name=t.to_owner_name,
                transfer_notes=t.transfer_notes,
                status=t.status,
                is_sample_or_demo=is_sample,
                created_at=t.created_at,
            )
        )
    return result


@router.post("/transfers/{transfer_id}/accept", response_model=OwnershipTransferResponse)
def accept_ownership_transfer(
    transfer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    transfer = db.query(OwnershipTransfer).filter(OwnershipTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer request not found.")
    if transfer.to_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the designated recipient can accept this transfer request.",
        )
    if transfer.status != "Pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Transfer request cannot be accepted (current status: {transfer.status}).",
        )

    product = (
        db.query(Product)
        .options(joinedload(Product.owner))
        .filter(Product.id == transfer.product_id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if product.user_id != transfer.from_user_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Product ownership has changed since this transfer request was created.",
        )
    if product.owner and product.owner.is_demo and not current_user.is_demo:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Demo accounts cannot transfer products to non-demo accounts.",
        )

    now = datetime.now(timezone.utc)
    previous_owner_id = transfer.from_user_id

    updated_transfer_rows = (
        db.query(OwnershipTransfer)
        .filter(
            OwnershipTransfer.id == transfer_id,
            OwnershipTransfer.to_user_id == current_user.id,
            OwnershipTransfer.status == "Pending",
        )
        .update(
            {
                OwnershipTransfer.status: "Accepted",
                OwnershipTransfer.accepted_at: now,
                OwnershipTransfer.responded_at: now,
                OwnershipTransfer.transfer_date: now,
                OwnershipTransfer.to_owner_name: current_user.full_name,
            },
            synchronize_session=False,
        )
    )
    if updated_transfer_rows != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transfer request has already been processed.",
        )

    updated_product_rows = (
        db.query(Product)
        .filter(
            Product.id == product.id,
            Product.user_id == previous_owner_id,
        )
        .update(
            {
                Product.user_id: current_user.id,
                # Reset public sharing on ownership handoff so new owner explicitly controls sharing
                Product.share_enabled: False,
                Product.share_approved_at: None,
            },
            synchronize_session=False,
        )
    )
    if updated_product_rows != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Concurrent ownership update detected; transfer could not be completed.",
        )

    add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type="ownership_transfer",
        title=f"Ownership Transfer Accepted: {transfer.from_owner_name} → {current_user.full_name}",
        description="Recipient explicitly accepted product ownership.",
        event_date=now,
        is_verified=False,
        contains_sensitive_data=True,
    )

    log_audit(
        db,
        action="OWNERSHIP_TRANSFER_ACCEPTED",
        resource_type="ownership_transfer",
        resource_id=str(transfer_id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Accepted ownership transfer of {product.product_uid} from user #{previous_owner_id} to #{current_user.id}.",
        metadata_json={
            "transfer_id": transfer_id,
            "product_id": product.id,
            "previous_owner_id": previous_owner_id,
            "new_owner_id": current_user.id,
            "accepted_at": now.isoformat(),
        },
    )
    db.commit()

    if previous_owner_id is not None:
        sync_warranty_expiry_alerts_for_user(db, previous_owner_id)
    sync_warranty_expiry_alerts_for_user(db, current_user.id)

    db.expire_all()
    accepted = db.query(OwnershipTransfer).filter(OwnershipTransfer.id == transfer_id).first()
    return _serialize_transfer(accepted, current_user)


@router.post("/transfers/{transfer_id}/reject", response_model=OwnershipTransferResponse)
def reject_ownership_transfer(
    transfer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    transfer = db.query(OwnershipTransfer).filter(OwnershipTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer request not found.")
    if transfer.to_user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the designated recipient can reject this transfer request.",
        )
    if transfer.status != "Pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Transfer request cannot be rejected (current status: {transfer.status}).",
        )

    now = datetime.now(timezone.utc)
    updated_rows = (
        db.query(OwnershipTransfer)
        .filter(
            OwnershipTransfer.id == transfer_id,
            OwnershipTransfer.to_user_id == current_user.id,
            OwnershipTransfer.status == "Pending",
        )
        .update(
            {
                OwnershipTransfer.status: "Rejected",
                OwnershipTransfer.responded_at: now,
            },
            synchronize_session=False,
        )
    )
    if updated_rows != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transfer request has already been processed.",
        )

    add_passport_event(
        db,
        product_id=transfer.product_id,
        actor_user_id=current_user.id,
        event_type="ownership_transfer",
        title=f"Ownership Transfer Rejected by {current_user.full_name}",
        description="Recipient declined the ownership transfer request. Ownership unchanged.",
        event_date=now,
        is_verified=False,
        contains_sensitive_data=True,
    )

    log_audit(
        db,
        action="OWNERSHIP_TRANSFER_REJECTED",
        resource_type="ownership_transfer",
        resource_id=str(transfer_id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Recipient {current_user.email} rejected ownership transfer #{transfer_id}.",
        metadata_json={
            "transfer_id": transfer_id,
            "product_id": transfer.product_id,
            "rejected_at": now.isoformat(),
        },
    )
    db.commit()
    db.expire_all()
    rejected = db.query(OwnershipTransfer).filter(OwnershipTransfer.id == transfer_id).first()
    return _serialize_transfer(rejected, current_user)


@router.post("/transfers/{transfer_id}/cancel", response_model=OwnershipTransferResponse)
def cancel_ownership_transfer(
    transfer_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    transfer = db.query(OwnershipTransfer).filter(OwnershipTransfer.id == transfer_id).first()
    if not transfer:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Transfer request not found.")

    product = db.query(Product).filter(Product.id == transfer.product_id).first()
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    if transfer.from_user_id != current_user.id or product.user_id != current_user.id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only the initiating current owner can cancel this transfer request.",
        )
    if transfer.status != "Pending":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Transfer request cannot be cancelled (current status: {transfer.status}).",
        )

    now = datetime.now(timezone.utc)
    updated_rows = (
        db.query(OwnershipTransfer)
        .filter(
            OwnershipTransfer.id == transfer_id,
            OwnershipTransfer.from_user_id == current_user.id,
            OwnershipTransfer.status == "Pending",
        )
        .update(
            {
                OwnershipTransfer.status: "Cancelled",
                OwnershipTransfer.responded_at: now,
            },
            synchronize_session=False,
        )
    )
    if updated_rows != 1:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Transfer request has already been processed.",
        )

    add_passport_event(
        db,
        product_id=transfer.product_id,
        actor_user_id=current_user.id,
        event_type="ownership_transfer",
        title=f"Ownership Transfer Cancelled by {current_user.full_name}",
        description="Initiating owner cancelled the pending transfer request. Ownership unchanged.",
        event_date=now,
        is_verified=False,
        contains_sensitive_data=True,
    )

    log_audit(
        db,
        action="OWNERSHIP_TRANSFER_CANCELLED",
        resource_type="ownership_transfer",
        resource_id=str(transfer_id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Owner {current_user.email} cancelled ownership transfer #{transfer_id}.",
        metadata_json={
            "transfer_id": transfer_id,
            "product_id": transfer.product_id,
            "cancelled_at": now.isoformat(),
        },
    )
    db.commit()
    db.expire_all()
    cancelled = db.query(OwnershipTransfer).filter(OwnershipTransfer.id == transfer_id).first()
    return _serialize_transfer(cancelled, current_user)


@router.get("/public/{share_token}", response_model=PublicPassportResponse)
def view_public_shared_passport(share_token: str, db: Session = Depends(get_db)):
    product = (
        db.query(Product)
        .options(joinedload(Product.warranty))
        .filter(
            Product.share_token == share_token,
            Product.share_enabled == True,
            Product.is_archived == False,
        )
        .first()
    )
    if not product:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Shared Digital Product Passport not found or sharing has been disabled by the owner.",
        )

    w_status, _ = _compute_warranty_status(product.warranty)
    events = (
        db.query(PassportEvent)
        .filter(
            PassportEvent.product_id == product.id,
            PassportEvent.contains_sensitive_data == False,
        )
        .order_by(PassportEvent.event_date.desc())
        .all()
    )
    transfers_count = (
        db.query(OwnershipTransfer)
        .filter(
            OwnershipTransfer.product_id == product.id,
            OwnershipTransfer.status.in_(["Accepted", "Completed"]),
        )
        .count()
    )

    public_product = PublicPassportProduct(
        product_uid=product.product_uid,
        name=product.name,
        brand=product.brand,
        model_number=product.model_number,
        category=product.category,
        purchase_date=product.purchase_date.isoformat() if product.purchase_date else None,
        condition_status=product.condition_status,
        health_score=product.health_score,
        health_grade=product.health_grade,
        warranty_status=w_status,
        warranty_end_date=product.warranty.end_date.isoformat() if (product.warranty and product.warranty.end_date) else None,
        warranty_type=product.warranty.warranty_type if product.warranty else None,
        masked_serial_number=mask_serial(product.serial_number),
    )

    return PublicPassportResponse(
        product=public_product,
        events=[
            PublicPassportEvent(
                event_type=e.event_type,
                title=e.title,
                description=e.description,
                event_date=e.event_date,
                is_verified=e.is_verified,
                verification_source=e.verification_source,
            )
            for e in events
        ],
        transfers_count=transfers_count,
        privacy_notice=(
            "Privacy Protected View: Private invoice numbers, purchase prices, seller receipts, owner emails, "
            "and full serial numbers are hidden in public passport links."
        ),
    )
