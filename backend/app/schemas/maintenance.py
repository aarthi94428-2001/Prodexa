from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field


class MaintenanceCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=180)
    maintenance_type: str = Field(default="Routine", max_length=64)
    performed_at: date
    next_due_date: Optional[date] = None
    provider: Optional[str] = Field(default=None, max_length=150)
    cost: Optional[float] = Field(default=None, ge=0)
    notes: Optional[str] = None


class MaintenanceResponse(BaseModel):
    id: int
    product_id: int
    user_id: int
    title: str
    maintenance_type: str
    performed_at: date
    next_due_date: Optional[date] = None
    provider: Optional[str] = None
    cost: Optional[float] = None
    notes: Optional[str] = None
    is_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}
