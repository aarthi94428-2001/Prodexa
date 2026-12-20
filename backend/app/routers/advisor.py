from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.user import User
from app.routers.products import get_owned_product
from app.schemas.advisor import (
    RepairVsReplaceRequest,
    RepairVsReplaceResponse,
    ResaleEstimateRequest,
    ResaleEstimateResponse,
)
from app.services.repair_advisor_service import analyze_repair_vs_replace
from app.services.resale_service import estimate_indicative_resale

router = APIRouter(prefix="/advisor", tags=["Repair & Resale Advisor"])


@router.post("/repair-vs-replace", response_model=RepairVsReplaceResponse)
def repair_vs_replace(
    payload: RepairVsReplaceRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, payload.product_id, current_user)
    return analyze_repair_vs_replace(
        product=product,
        repair_estimate=payload.repair_estimate,
        replacement_price=payload.replacement_price,
        expected_extra_years_after_repair=payload.expected_extra_years_after_repair,
        warranty_covers_repair=payload.warranty_covers_repair,
        requested_currency=payload.currency,
    )


@router.post("/resale-estimate", response_model=ResaleEstimateResponse)
def resale_estimate(
    payload: ResaleEstimateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, payload.product_id, current_user)
    return estimate_indicative_resale(
        product=product,
        user_condition=payload.user_condition,
        user_reference_market_price=payload.user_reference_market_price,
        include_accessories=payload.include_accessories,
        requested_currency=payload.currency,
    )
