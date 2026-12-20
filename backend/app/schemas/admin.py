from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, Field, field_validator

from app.schemas.passport import PassportEventResponse, OwnershipTransferResponse
from app.schemas.product import ProductResponse


class AdminStatsResponse(BaseModel):
    total_users: int
    active_users: int
    total_products: int
    total_documents: int
    total_claims: int
    claims_by_status: dict
    total_repairs: int
    total_alerts: int
    average_health_score: float


class AdminUserUpdate(BaseModel):
    role: Optional[str] = None
    is_active: Optional[bool] = None


class AdminClaimModeration(BaseModel):
    status: Optional[str] = None
    admin_notes: Optional[str] = None
    is_flagged: Optional[bool] = None


class AuditLogResponse(BaseModel):
    id: int
    actor_user_id: Optional[int] = None
    actor_email: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    details: Optional[str] = None
    metadata_json: Optional[Any] = None
    ip_address: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class AdminVerificationAction(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)
    verification_source: Optional[str] = Field(default=None, max_length=150)
    evidence_document_id: Optional[int] = Field(default=None, gt=0)
    confirmed_genuine: bool = False

    @field_validator("reason")
    @classmethod
    def validate_reason_non_empty(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 3:
            raise ValueError("Verification or revocation reason must be at least 3 non-whitespace characters.")
        return cleaned

    @field_validator("verification_source")
    @classmethod
    def normalize_verification_source(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        return cleaned or None


class AdminDocumentSummary(BaseModel):
    id: int
    product_id: Optional[int] = None
    doc_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    storage_provider: str
    ocr_status: str
    is_verified: bool
    is_sample_or_demo: bool = False
    created_at: datetime
    download_url: Optional[str] = None

    model_config = {"from_attributes": True}


class AdminProductPassportOverview(BaseModel):
    product: ProductResponse
    owner_display_name: str
    is_sample_or_demo: bool = False
    sample_or_demo_reason: Optional[str] = None
    events: List[PassportEventResponse]
    documents: List[AdminDocumentSummary]
    transfers: List[OwnershipTransferResponse]
    verified_events_count: int = Field(default=0, ge=0)
    total_events_count: int = Field(default=0, ge=0)
    verified_documents_count: int = Field(default=0, ge=0)
    total_documents_count: int = Field(default=0, ge=0)
