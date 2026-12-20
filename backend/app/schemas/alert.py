from datetime import datetime
from typing import Optional, List
from pydantic import BaseModel, Field


class AlertCreate(BaseModel):
    product_id: Optional[int] = None
    alert_type: str = Field(default="warranty_expiry", max_length=48)
    severity: str = Field(default="info", max_length=24)
    title: str = Field(..., min_length=2, max_length=200)
    message: str = Field(..., min_length=2)
    trigger_date: Optional[datetime] = None
    remind_days_before: Optional[int] = Field(default=30, ge=0, le=365)


class AlertUpdate(BaseModel):
    is_read: Optional[bool] = None
    is_dismissed: Optional[bool] = None
    remind_days_before: Optional[int] = Field(default=None, ge=0, le=365)


class AlertResponse(BaseModel):
    id: int
    user_id: int
    product_id: Optional[int] = None
    product_name: Optional[str] = None
    alert_type: str
    severity: str
    title: str
    message: str
    trigger_date: Optional[datetime] = None
    remind_days_before: Optional[int] = None
    is_read: bool
    is_dismissed: bool
    source_name: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AlertPreferencesResponse(BaseModel):
    remind_days_before: int
    is_default: bool = True


class RecallCheckResponse(BaseModel):
    configured: bool
    status: str  # "unavailable" | "checked"
    source_name: Optional[str] = None
    message: str
    checked_products_count: int
    alerts: List[dict] = []
