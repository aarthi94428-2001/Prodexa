from datetime import date, datetime
from typing import Optional
from pydantic import BaseModel, Field


class RepairCreate(BaseModel):
    issue_description: str = Field(..., min_length=3)
    repair_action: Optional[str] = None
    repair_date: date
    service_provider: Optional[str] = Field(default=None, max_length=160)
    cost: float = Field(default=0.0, ge=0)
    covered_by_warranty: bool = False
    severity: str = Field(default="Moderate", max_length=32)
    outcome: str = Field(default="Resolved", max_length=64)


class RepairResponse(BaseModel):
    id: int
    product_id: int
    user_id: int
    issue_description: str
    repair_action: Optional[str] = None
    repair_date: date
    service_provider: Optional[str] = None
    cost: float
    covered_by_warranty: bool
    severity: str
    outcome: str
    is_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}
