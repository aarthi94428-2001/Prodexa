from typing import List, Optional, Dict
from pydantic import BaseModel
from app.schemas.product import HealthBreakdown


class CategoryCount(BaseModel):
    category: str
    count: int
    total_value: float


class HealthDistributionBucket(BaseModel):
    grade: str
    count: int


class MonthlyCostPoint(BaseModel):
    month: str
    repairs: float
    maintenance: float


class UpcomingExpiryItem(BaseModel):
    product_id: int
    product_uid: str
    product_name: str
    brand: str
    end_date: str
    days_remaining: int


class RecentActivityItem(BaseModel):
    id: int
    product_id: int
    product_name: str
    event_type: str
    title: str
    event_date: str
    is_verified: bool


class DashboardAnalyticsResponse(BaseModel):
    total_products: int
    active_warranties: int
    expiring_soon_warranties: int
    expired_warranties: int
    unknown_warranties: int
    total_repairs: int
    total_maintenance: int
    total_claims: int
    open_claims: int
    unread_alerts: int
    average_health_score: float
    total_asset_value: float
    total_repair_spend: float
    category_breakdown: List[CategoryCount]
    health_distribution: List[HealthDistributionBucket]
    monthly_service_costs: List[MonthlyCostPoint]
    upcoming_expiries: List[UpcomingExpiryItem]
    recent_activities: List[RecentActivityItem]


class ProductHealthSummary(BaseModel):
    product_id: int
    product_uid: str
    name: str
    brand: str
    category: str
    health_score: int
    health_grade: str
    breakdown: HealthBreakdown


class HealthInsightsResponse(BaseModel):
    average_score: float
    products: List[ProductHealthSummary]
