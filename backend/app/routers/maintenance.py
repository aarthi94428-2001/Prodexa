from datetime import datetime, timezone
from typing import List
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.maintenance_record import MaintenanceRecord
from app.models.passport_event import PassportEvent
from app.models.user import User
from app.routers.products import get_owned_product
from app.schemas.maintenance import MaintenanceCreate, MaintenanceResponse
from app.services.health_score_service import sync_product_health
from app.services.passport_service import add_passport_event

router = APIRouter(prefix="/maintenance", tags=["Maintenance"])


@router.get("/product/{product_id}", response_model=List[MaintenanceResponse])
def list_maintenance(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    records = (
        db.query(MaintenanceRecord)
        .filter(MaintenanceRecord.product_id == product.id)
        .order_by(MaintenanceRecord.performed_at.desc())
        .all()
    )
    return [MaintenanceResponse.model_validate(r) for r in records]


@router.post("/product/{product_id}", response_model=MaintenanceResponse, status_code=status.HTTP_201_CREATED)
def create_maintenance(
    product_id: int,
    payload: MaintenanceCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    rec = MaintenanceRecord(
        product_id=product.id,
        user_id=current_user.id,
        title=payload.title.strip(),
        maintenance_type=payload.maintenance_type,
        performed_at=payload.performed_at,
        next_due_date=payload.next_due_date,
        provider=payload.provider,
        cost=payload.cost,
        notes=payload.notes,
        is_verified=False,
    )
    db.add(rec)
    db.flush()

    add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type="maintenance",
        title=f"Maintenance: {rec.title}",
        description=rec.notes or f"Type: {rec.maintenance_type}",
        event_date=datetime.combine(rec.performed_at, datetime.min.time(), tzinfo=timezone.utc),
        is_verified=False,
    )

    db.refresh(product)
    sync_product_health(product)
    db.commit()
    db.refresh(rec)
    return MaintenanceResponse.model_validate(rec)


@router.delete("/{record_id}")
def delete_maintenance(
    record_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rec = db.query(MaintenanceRecord).filter(MaintenanceRecord.id == record_id).first()
    if not rec:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Maintenance record not found.")

    product = get_owned_product(db, rec.product_id, current_user)
    event_date = datetime.combine(rec.performed_at, datetime.min.time(), tzinfo=timezone.utc)
    event_title = f"Maintenance: {rec.title}"
    event_desc = rec.notes or f"Type: {rec.maintenance_type}"
    matching_event = (
        db.query(PassportEvent)
        .filter(
            PassportEvent.product_id == rec.product_id,
            PassportEvent.event_type == "maintenance",
            PassportEvent.title == event_title,
            PassportEvent.description == event_desc,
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
                event_type="maintenance",
                title=f"Maintenance Record Removed: {rec.title}",
                description="Associated maintenance record was deleted by the owner; prior verified event retained for audit history.",
                is_verified=False,
            )

    db.delete(rec)
    db.flush()
    db.refresh(product)
    sync_product_health(product)
    db.commit()
    return {"message": "Maintenance record deleted."}
