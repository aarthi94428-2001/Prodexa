from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.passport_event import PassportEvent
from app.models.repair_record import RepairRecord
from app.models.user import User
from app.routers.products import get_owned_product
from app.schemas.repair import RepairCreate, RepairResponse
from app.services.health_score_service import sync_product_health
from app.services.passport_service import add_passport_event

router = APIRouter(prefix="/repairs", tags=["Repairs"])


@router.get("/product/{product_id}", response_model=List[RepairResponse])
def list_repairs(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    records = (
        db.query(RepairRecord)
        .filter(RepairRecord.product_id == product.id)
        .order_by(RepairRecord.repair_date.desc())
        .all()
    )
    return [RepairResponse.model_validate(r) for r in records]


@router.post("/product/{product_id}", response_model=RepairResponse, status_code=status.HTTP_201_CREATED)
def create_repair(
    product_id: int,
    payload: RepairCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    rec = RepairRecord(
        product_id=product.id,
        user_id=current_user.id,
        issue_description=payload.issue_description.strip(),
        repair_action=payload.repair_action,
        repair_date=payload.repair_date,
        service_provider=payload.service_provider,
        cost=payload.cost,
        covered_by_warranty=payload.covered_by_warranty,
        severity=payload.severity,
        outcome=payload.outcome,
        is_verified=False,
    )
    db.add(rec)
    db.flush()

    add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type="repair",
        title=f"Repair Logged ({rec.severity}): {rec.outcome}",
        description=rec.issue_description,
        event_date=datetime.combine(rec.repair_date, datetime.min.time(), tzinfo=timezone.utc),
        is_verified=False,
    )

    db.refresh(product)
    sync_product_health(product)
    db.commit()
    db.refresh(rec)
    return RepairResponse.model_validate(rec)


@router.delete("/{record_id}")
def delete_repair(
    record_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.query(RepairRecord).filter(RepairRecord.id == record_id).first()
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Repair record not found.")

    product = get_owned_product(db, rec.product_id, current_user)
    event_date = datetime.combine(rec.repair_date, datetime.min.time(), tzinfo=timezone.utc)
    event_title = f"Repair Logged ({rec.severity}): {rec.outcome}"
    matching_event = (
        db.query(PassportEvent)
        .filter(
            PassportEvent.product_id == rec.product_id,
            PassportEvent.event_type == "repair",
            PassportEvent.title == event_title,
            PassportEvent.description == rec.issue_description,
            PassportEvent.event_date == event_date,
        )
        .order_by(PassportEvent.id.desc())
        .first()
    )
    if matching_event:
        if not matching_event.is_verified:
            db.delete(matching_event)
        else:
            add_passport_event(
                db,
                product_id=product.id,
                actor_user_id=current_user.id,
                event_type="repair",
                title=f"Repair Record Removed ({rec.severity})",
                description="Associated repair record was deleted by the owner; prior verified event retained for audit history.",
                is_verified=False,
            )

    db.delete(rec)
    db.flush()
    db.refresh(product)
    sync_product_health(product)
    db.commit()
    return {"message": "Repair record deleted."}
