from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, EmailStr, Field
from app.schemas.product import ProductResponse


class PassportEventCreate(BaseModel):
    event_type: str = Field(..., max_length=48)
    title: str = Field(..., min_length=2, max_length=200)
    description: Optional[str] = None
    event_date: Optional[datetime] = None
    is_verified: bool = False  # Enforced false for user-submitted unverified notes; verified only via system/admin/document proof
    verification_source: Optional[str] = Field(default=None, max_length=150)
    contains_sensitive_data: bool = False


class PassportEventResponse(BaseModel):
    id: int
    product_id: int
    event_type: str
    title: str
    description: Optional[str] = None
    event_date: datetime
    is_verified: bool
    verification_source: Optional[str] = None
    contains_sensitive_data: bool
    metadata_json: Optional[Any] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class OwnershipTransferCreate(BaseModel):
    to_owner_name: Optional[str] = Field(default=None, max_length=150)
    to_owner_email: EmailStr
    transfer_notes: Optional[str] = Field(default=None, max_length=1000)


class OwnershipTransferResponse(BaseModel):
    id: int
    product_id: int
    from_user_id: Optional[int] = None
    to_user_id: Optional[int] = None
    from_owner_name: str
    to_owner_name: str
    to_owner_email: Optional[str] = None
    transfer_date: datetime
    accepted_at: Optional[datetime] = None
    responded_at: Optional[datetime] = None
    transfer_notes: Optional[str] = None
    status: str
    is_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class PendingTransferResponse(BaseModel):
    id: int
    product_id: int
    product_uid: str
    product_name: str
    brand: str
    model_number: Optional[str] = None
    category: str
    warranty_status: str
    from_owner_name: str
    to_owner_name: str
    transfer_notes: Optional[str] = None
    status: str
    is_sample_or_demo: bool = False
    created_at: datetime


class PassportShareToggle(BaseModel):
    share_enabled: bool


class PassportResponse(BaseModel):
    product: ProductResponse
    events: List[PassportEventResponse]
    transfers: List[OwnershipTransferResponse]
    verified_events_count: int
    total_events_count: int


class PublicPassportProduct(BaseModel):
    product_uid: str
    name: str
    brand: str
    model_number: Optional[str] = None
    category: str
    purchase_date: Optional[str] = None
    condition_status: str
    health_score: int
    health_grade: str
    warranty_status: str
    warranty_end_date: Optional[str] = None
    warranty_type: Optional[str] = None
    # Note: invoice_number, purchase_price, seller_name, serial_number (partially masked), owner email are intentionally omitted or masked!
    masked_serial_number: Optional[str] = None


class PublicPassportEvent(BaseModel):
    event_type: str
    title: str
    description: Optional[str] = None
    event_date: datetime
    is_verified: bool
    verification_source: Optional[str] = None


class PublicPassportResponse(BaseModel):
    product: PublicPassportProduct
    events: List[PublicPassportEvent]
    transfers_count: int
    privacy_notice: str
