from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.alert import Alert
from app.models.product import Product
from app.models.user import User
from app.schemas.alert import (
    AlertCreate,
    AlertUpdate,
    AlertResponse,
    AlertPreferencesResponse,
    RecallCheckResponse,
)
from app.services.alert_service import (
    resolve_user_remind_days,
    resolve_user_remind_days_with_source,
    sync_warranty_expiry_alerts_for_user,
)
from app.services.recall_service import check_official_recalls

router = APIRouter(prefix="/alerts", tags=["Alerts & Recalls"])


def _serialize_alert(a: Alert) -> AlertResponse:
    return AlertResponse(
        id=a.id,
        user_id=a.user_id,
        product_id=a.product_id,
        product_name=f"{a.product.brand} {a.product.name}" if a.product else None,
        alert_type=a.alert_type,
        severity=a.severity,
        title=a.title,
        message=a.message,
        trigger_date=a.trigger_date,
        remind_days_before=a.remind_days_before,
        is_read=a.is_read,
        is_dismissed=a.is_dismissed,
        source_name=a.source_name,
        created_at=a.created_at,
    )


@router.get("/preferences", response_model=AlertPreferencesResponse)
def get_alert_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    days, is_default = resolve_user_remind_days_with_source(db, current_user.id)
    return AlertPreferencesResponse(remind_days_before=days, is_default=is_default)


@router.get("", response_model=List[AlertResponse])
def list_alerts(
    include_dismissed: bool = Query(default=False),
    remind_days_before: Optional[int] = Query(default=None, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sync_warranty_expiry_alerts_for_user(
        db,
        current_user.id,
        default_remind_days=remind_days_before,
        persist_window=remind_days_before is not None,
    )
    query = (
        db.query(Alert)
        .options(joinedload(Alert.product))
        .filter(Alert.user_id == current_user.id)
    )
    if not include_dismissed:
        query = query.filter(Alert.is_dismissed == False)
    alerts = query.order_by(Alert.is_read.asc(), Alert.created_at.desc()).all()
    return [_serialize_alert(a) for a in alerts]


@router.post("", response_model=AlertResponse, status_code=status.HTTP_201_CREATED)
def create_custom_alert(
    payload: AlertCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.product_id is not None:
        product = db.query(Product).filter(Product.id == payload.product_id, Product.user_id == current_user.id).first()
        if not product:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")

    alert = Alert(
        user_id=current_user.id,
        product_id=payload.product_id,
        alert_type=payload.alert_type,
        severity=payload.severity,
        title=payload.title.strip(),
        message=payload.message.strip(),
        trigger_date=payload.trigger_date,
        remind_days_before=payload.remind_days_before,
        source_name="User Reminder",
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return _serialize_alert(alert)


@router.post("/sync")
def sync_alerts(
    remind_days_before: int = Query(default=30, ge=1, le=365),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    created = sync_warranty_expiry_alerts_for_user(
        db,
        current_user.id,
        default_remind_days=remind_days_before,
        persist_window=True,
    )
    effective_window = resolve_user_remind_days(db, current_user.id)
    return {
        "message": f"Synchronized warranty alerts ({effective_window}-day window).",
        "new_alerts": created,
        "remind_days_before": effective_window,
    }


@router.patch("/{alert_id}", response_model=AlertResponse)
def update_alert(
    alert_id: int,
    payload: AlertUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alert = db.query(Alert).options(joinedload(Alert.product)).filter(Alert.id == alert_id).first()
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    if alert.user_id != current_user.id and current_user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")

    if payload.is_read is not None:
        alert.is_read = payload.is_read
    if payload.is_dismissed is not None:
        alert.is_dismissed = payload.is_dismissed
    if payload.remind_days_before is not None:
        alert.remind_days_before = payload.remind_days_before

    db.commit()
    db.refresh(alert)
    return _serialize_alert(alert)


@router.get("/recalls", response_model=RecallCheckResponse)
def check_recalls(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    products = db.query(Product).filter(Product.user_id == current_user.id, Product.is_archived == False).all()
    return check_official_recalls(products)
