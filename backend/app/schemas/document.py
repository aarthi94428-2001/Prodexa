from datetime import date, datetime
from typing import Optional, Dict, Any
from pydantic import BaseModel


class DocumentResponse(BaseModel):
    id: int
    user_id: int
    product_id: Optional[int] = None
    doc_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    storage_provider: str
    ocr_status: str
    ocr_text: Optional[str] = None
    is_verified: bool
    created_at: datetime
    download_url: Optional[str] = None

    model_config = {"from_attributes": True}


class ExtractedReceiptFields(BaseModel):
    product_name: Optional[str] = None
    brand: Optional[str] = None
    category: Optional[str] = None
    model_number: Optional[str] = None
    serial_number: Optional[str] = None
    purchase_date: Optional[date] = None
    purchase_price: Optional[float] = None
    currency: Optional[str] = None
    seller_name: Optional[str] = None
    invoice_number: Optional[str] = None
    warranty_type: Optional[str] = None
    warranty_provider: Optional[str] = None
    warranty_duration_months: Optional[int] = None
    warranty_end_date: Optional[date] = None
    warranty_coverage_terms: Optional[str] = None
    warranty_exclusions: Optional[str] = None


class OCRScanResponse(BaseModel):
    document: DocumentResponse
    raw_ocr_text: str
    ocr_engine: str
    ocr_status: str
    ai_status: str
    ai_message: Optional[str] = None
    extracted_fields: ExtractedReceiptFields
    field_confidence: Dict[str, Any] = {}
    requires_user_review: bool = True
