import csv
import io
from collections import defaultdict
from datetime import date
from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session, joinedload

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.alert import Alert
from app.models.maintenance_record import MaintenanceRecord
from app.models.passport_event import PassportEvent
from app.models.product import Product
from app.models.repair_record import RepairRecord
from app.models.user import User
from app.models.warranty_claim import WarrantyClaim
from app.schemas.analytics import (
    DashboardAnalyticsResponse,
    CategoryCount,
    HealthDistributionBucket,
    MonthlyCostPoint,
    UpcomingExpiryItem,
    RecentActivityItem,
    HealthInsightsResponse,
    ProductHealthSummary,
)
from app.services.health_score_service import compute_product_health

router = APIRouter(prefix="/reports", tags=["Analytics & Reports"])


@router.get("/dashboard", response_model=DashboardAnalyticsResponse)
def get_dashboard_analytics(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    products = (
        db.query(Product)
        .options(
            joinedload(Product.warranty),
            joinedload(Product.repair_records),
            joinedload(Product.maintenance_records),
            joinedload(Product.claims),
        )
        .filter(Product.user_id == current_user.id, Product.is_archived == False)
        .all()
    )

    today = date.today()
    active_w = 0
    expiring_w = 0
    expired_w = 0
    unknown_w = 0
    upcoming_expiries = []

    cat_map = defaultdict(lambda: {"count": 0, "value": 0.0})
    health_buckets = {"Healthy": 0, "Monitor": 0, "Attention Needed": 0}
    total_asset_value = 0.0
    total_repair_spend = 0.0
    total_repairs = 0
    total_maintenance = 0
    total_claims = 0
    open_claims = 0
    scores = []
    monthly_costs = defaultdict(lambda: {"repairs": 0.0, "maintenance": 0.0})

    for p in products:
        val = float(p.purchase_price or 0.0)
        total_asset_value += val
        cat_map[p.category]["count"] += 1
        cat_map[p.category]["value"] += val

        breakdown = compute_product_health(p)
        scores.append(breakdown.score)
        health_buckets[breakdown.grade] = health_buckets.get(breakdown.grade, 0) + 1

        if p.warranty and p.warranty.end_date:
            days_left = (p.warranty.end_date - today).days
            if days_left < 0:
                expired_w += 1
            elif days_left <= 30:
                expiring_w += 1
                upcoming_expiries.append(
                    UpcomingExpiryItem(
                        product_id=p.id,
                        product_uid=p.product_uid,
                        product_name=p.name,
                        brand=p.brand,
                        end_date=p.warranty.end_date.isoformat(),
                        days_remaining=days_left,
                    )
                )
            else:
                active_w += 1
                if days_left <= 90:
                    upcoming_expiries.append(
                        UpcomingExpiryItem(
                            product_id=p.id,
                            product_uid=p.product_uid,
                            product_name=p.name,
                            brand=p.brand,
                            end_date=p.warranty.end_date.isoformat(),
                            days_remaining=days_left,
                        )
                    )
        else:
            unknown_w += 1

        for r in p.repair_records or []:
            total_repairs += 1
            cost = float(r.cost or 0.0)
            total_repair_spend += cost
            m_key = r.repair_date.strftime("%Y-%m")
            monthly_costs[m_key]["repairs"] += cost

        for m in p.maintenance_records or []:
            total_maintenance += 1
            cost = float(m.cost or 0.0)
            m_key = m.performed_at.strftime("%Y-%m")
            monthly_costs[m_key]["maintenance"] += cost

        for c in p.claims or []:
            total_claims += 1
            if c.status in ("Draft", "Submitted", "Under Review"):
                open_claims += 1

    unread_alerts = (
        db.query(Alert)
        .filter(Alert.user_id == current_user.id, Alert.is_read == False, Alert.is_dismissed == False)
        .count()
    )

    product_ids = [p.id for p in products]
    recent_activities = []
    if product_ids:
        events = (
            db.query(PassportEvent)
            .options(joinedload(PassportEvent.product))
            .filter(PassportEvent.product_id.in_(product_ids))
            .order_by(PassportEvent.event_date.desc(), PassportEvent.id.desc())
            .limit(10)
            .all()
        )
        for ev in events:
            recent_activities.append(
                RecentActivityItem(
                    id=ev.id,
                    product_id=ev.product_id,
                    product_name=f"{ev.product.brand} {ev.product.name}" if ev.product else "Product",
                    event_type=ev.event_type,
                    title=ev.title,
                    event_date=ev.event_date.isoformat(),
                    is_verified=ev.is_verified,
                )
            )

    upcoming_expiries.sort(key=lambda x: x.days_remaining)
    sorted_months = sorted(monthly_costs.keys())[-6:]

    return DashboardAnalyticsResponse(
        total_products=len(products),
        active_warranties=active_w,
        expiring_soon_warranties=expiring_w,
        expired_warranties=expired_w,
        unknown_warranties=unknown_w,
        total_repairs=total_repairs,
        total_maintenance=total_maintenance,
        total_claims=total_claims,
        open_claims=open_claims,
        unread_alerts=unread_alerts,
        average_health_score=round(sum(scores) / len(scores), 1) if scores else 0.0,
        total_asset_value=round(total_asset_value, 2),
        total_repair_spend=round(total_repair_spend, 2),
        category_breakdown=[
            CategoryCount(category=k, count=v["count"], total_value=round(v["value"], 2))
            for k, v in sorted(cat_map.items())
        ],
        health_distribution=[
            HealthDistributionBucket(grade=g, count=c) for g, c in health_buckets.items()
        ],
        monthly_service_costs=[
            MonthlyCostPoint(
                month=m,
                repairs=round(monthly_costs[m]["repairs"], 2),
                maintenance=round(monthly_costs[m]["maintenance"], 2),
            )
            for m in sorted_months
        ],
        upcoming_expiries=upcoming_expiries[:8],
        recent_activities=recent_activities,
    )


@router.get("/health-insights", response_model=HealthInsightsResponse)
def get_health_insights(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    products = (
        db.query(Product)
        .options(
            joinedload(Product.warranty),
            joinedload(Product.repair_records),
            joinedload(Product.maintenance_records),
            joinedload(Product.claims),
        )
        .filter(Product.user_id == current_user.id, Product.is_archived == False)
        .order_by(Product.health_score.asc())
        .all()
    )

    summaries = []
    for p in products:
        bd = compute_product_health(p)
        summaries.append(
            ProductHealthSummary(
                product_id=p.id,
                product_uid=p.product_uid,
                name=p.name,
                brand=p.brand,
                category=p.category,
                health_score=bd.score,
                health_grade=bd.grade,
                breakdown=bd,
            )
        )

    avg = round(sum(s.health_score for s in summaries) / len(summaries), 1) if summaries else 0.0
    return HealthInsightsResponse(average_score=avg, products=summaries)


@router.get("/export/csv")
def export_portfolio_csv(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    products = (
        db.query(Product)
        .options(joinedload(Product.warranty), joinedload(Product.repair_records))
        .filter(Product.user_id == current_user.id)
        .order_by(Product.created_at.desc())
        .all()
    )

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "Product UID",
        "Name",
        "Brand",
        "Model",
        "Serial Number",
        "Category",
        "Purchase Date",
        "Purchase Price",
        "Currency",
        "Seller",
        "Warranty Type",
        "Warranty End Date",
        "Health Score",
        "Health Grade",
        "Repairs Count",
    ])
    for p in products:
        writer.writerow([
            p.product_uid,
            p.name,
            p.brand,
            p.model_number or "",
            p.serial_number or "",
            p.category,
            p.purchase_date.isoformat() if p.purchase_date else "",
            p.purchase_price if p.purchase_price is not None else "",
            p.currency,
            p.seller_name or "",
            p.warranty.warranty_type if p.warranty else "",
            p.warranty.end_date.isoformat() if (p.warranty and p.warranty.end_date) else "",
            p.health_score,
            p.health_grade,
            len(p.repair_records or []),
        ])

    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=prodexa_lifecycle_report.csv"},
    )
