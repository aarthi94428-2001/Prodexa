from datetime import datetime
from typing import Optional, List, Any
from pydantic import BaseModel, Field


ALLOWED_CLAIM_STATUSES = [
    "Draft",
    "Submitted",
    "Under Review",
    "Approved",
    "Rejected",
    "Resolved",
]


class ClaimAnalyzeRequest(BaseModel):
    product_id: int
    issue_summary: str = Field(..., min_length=3, max_length=255)
    issue_description: str = Field(..., min_length=10)
    issue_date: Optional[datetime] = None


class ClaimCreate(ClaimAnalyzeRequest):
    analysis_token: str = Field(..., min_length=10)
    claim_email_draft: Optional[str] = None
    status: str = Field(default="Draft", max_length=32)


class ClaimUpdate(BaseModel):
    issue_summary: Optional[str] = Field(default=None, min_length=3, max_length=255)
    issue_description: Optional[str] = Field(default=None, min_length=10)
    claim_email_draft: Optional[str] = None
    status: Optional[str] = Field(default=None, max_length=32)
    notes: Optional[str] = Field(default=None, max_length=500)


class ClaimStatusHistoryResponse(BaseModel):
    id: int
    claim_id: int
    previous_status: Optional[str] = None
    new_status: str
    changed_by_user_id: Optional[int] = None
    changed_by_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChecklistItem(BaseModel):
    item: str
    present: bool
    detail: str


class ClaimDraftResponse(BaseModel):
    analysis_token: str = ""
    is_sample_or_demo: bool = False
    sample_or_demo_reason: Optional[str] = None
    preliminary_eligibility: str
    eligibility_reason: str
    disclaimer: str
    document_checklist: List[ChecklistItem]
    claim_email_draft: str
    ai_assisted: bool = False


class ClaimResponse(BaseModel):
    id: int
    claim_number: str
    product_id: int
    product_name: Optional[str] = None
    product_uid: Optional[str] = None
    is_sample_or_demo: bool = False
    sample_or_demo_reason: Optional[str] = None
    user_id: int
    issue_summary: str
    issue_description: str
    issue_date: Optional[datetime] = None
    preliminary_eligibility: str
    eligibility_reason: Optional[str] = None
    document_checklist: Optional[Any] = None
    claim_email_draft: Optional[str] = None
    status: str
    admin_notes: Optional[str] = None
    submitted_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None
    is_flagged: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
