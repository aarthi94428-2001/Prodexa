from datetime import date, datetime
from typing import Optional, List, Any
from pydantic import BaseModel, Field


class WarrantyInput(BaseModel):
    warranty_type: str = Field(default="Manufacturer", max_length=64)
    provider: Optional[str] = Field(default=None, max_length=150)
    duration_months: Optional[int] = Field(default=None, ge=0, le=240)
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    coverage_terms: Optional[str] = None
    exclusions: Optional[str] = None
    support_contact: Optional[str] = Field(default=None, max_length=180)
    is_verified: bool = False


class WarrantyResponse(BaseModel):
    id: int
    product_id: int
    warranty_type: str
    provider: Optional[str] = None
    duration_months: Optional[int] = None
    start_date: Optional[date] = None
    end_date: Optional[date] = None
    coverage_terms: Optional[str] = None
    exclusions: Optional[str] = None
    support_contact: Optional[str] = None
    is_verified: bool
    status: str = "Unknown"
    days_remaining: Optional[int] = None

    model_config = {"from_attributes": True}


class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    brand: str = Field(..., min_length=1, max_length=120)
    model_number: Optional[str] = Field(default=None, max_length=120)
    serial_number: Optional[str] = Field(default=None, max_length=150)
    category: str = Field(default="Electronics", max_length=80)
    purchase_date: Optional[date] = None
    purchase_price: Optional[float] = Field(default=None, ge=0)
    currency: str = Field(default="USD", max_length=10)
    seller_name: Optional[str] = Field(default=None, max_length=180)
    invoice_number: Optional[str] = Field(default=None, max_length=120)
    condition_status: str = Field(default="Good", max_length=40)
    notes: Optional[str] = None
    extraction_source: str = Field(default="manual", max_length=32)
    document_id: Optional[int] = None
    warranty: Optional[WarrantyInput] = None


class ProductUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    brand: Optional[str] = Field(default=None, min_length=1, max_length=120)
    model_number: Optional[str] = Field(default=None, max_length=120)
    serial_number: Optional[str] = Field(default=None, max_length=150)
    category: Optional[str] = Field(default=None, max_length=80)
    purchase_date: Optional[date] = None
    purchase_price: Optional[float] = Field(default=None, ge=0)
    currency: Optional[str] = Field(default=None, max_length=10)
    seller_name: Optional[str] = Field(default=None, max_length=180)
    invoice_number: Optional[str] = Field(default=None, max_length=120)
    condition_status: Optional[str] = Field(default=None, max_length=40)
    notes: Optional[str] = None
    is_archived: Optional[bool] = None
    warranty: Optional[WarrantyInput] = None


class ProductResponse(BaseModel):
    id: int
    product_uid: str
    user_id: int
    name: str
    brand: str
    model_number: Optional[str] = None
    serial_number: Optional[str] = None
    category: str
    purchase_date: Optional[date] = None
    purchase_price: Optional[float] = None
    currency: str
    seller_name: Optional[str] = None
    invoice_number: Optional[str] = None
    condition_status: str
    notes: Optional[str] = None
    extraction_source: str
    share_enabled: bool
    share_token: Optional[str] = None
    health_score: int
    health_grade: str
    is_archived: bool
    is_sample_or_demo: bool = False
    sample_or_demo_reason: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    warranty: Optional[WarrantyResponse] = None

    model_config = {"from_attributes": True}


class HealthFactor(BaseModel):
    factor: str
    impact: int
    detail: str


class HealthBreakdown(BaseModel):
    score: int
    grade: str
    base_score: int
    factors: List[HealthFactor]
    explanation: str
    limitations: str
    suggestions: List[str]


class ProductDetailResponse(ProductResponse):
    health_breakdown: HealthBreakdown
    documents_count: int = 0
    repairs_count: int = 0
    maintenance_count: int = 0
    claims_count: int = 0
