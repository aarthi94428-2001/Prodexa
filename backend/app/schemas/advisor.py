import math
from typing import Optional, List, Literal
from pydantic import BaseModel, Field, model_validator

ALLOWED_RESALE_CONDITIONS = ("Excellent", "Good", "Fair", "Needs Repair")


class RepairVsReplaceRequest(BaseModel):
    product_id: int
    repair_estimate: float = Field(..., ge=0)
    replacement_price: float = Field(..., gt=0)
    expected_extra_years_after_repair: float = Field(default=2.0, gt=0, le=15)
    warranty_covers_repair: bool = False
    currency: Optional[str] = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def validate_financial_inputs(self):
        if not math.isfinite(self.repair_estimate) or not math.isfinite(self.replacement_price):
            raise ValueError("Repair estimate and replacement price must be finite numbers.")
        if not math.isfinite(self.expected_extra_years_after_repair):
            raise ValueError("Expected extra years must be a finite number.")
        if not self.warranty_covers_repair and self.repair_estimate <= 0:
            raise ValueError(
                "Repair estimate must be greater than 0 unless the repair is covered by an active warranty."
            )
        return self


class AdvisorFactor(BaseModel):
    label: str
    value: str
    weight_note: str


class RepairVsReplaceResponse(BaseModel):
    product_id: int
    product_name: str
    currency: str = "USD"
    recommendation: str  # "Repair" | "Replace" | "Evaluate Carefully"
    confidence_note: str
    decision_rule: str = ""
    signals_used: List[str] = []
    repair_to_replacement_ratio: float
    product_age_years: Optional[float] = None
    prior_repairs_count: int
    prior_repair_spend: float
    unresolved_repairs_count: int = 0
    severe_repairs_count: int = 0
    maintenance_records_count: int = 0
    health_score: int = 100
    health_grade: str = "Healthy"
    recorded_warranty_status: str = "Unknown"
    effective_warranty_coverage: bool = False
    warranty_mismatch: bool = False
    warranty_check_note: str = ""
    cumulative_repair_ratio: float
    is_sample_or_demo: bool = False
    sample_or_demo_reason: Optional[str] = None
    factors: List[AdvisorFactor]
    explanation: str
    disclaimer: str


class ResaleEstimateRequest(BaseModel):
    product_id: int
    user_condition: Optional[Literal["Excellent", "Good", "Fair", "Needs Repair"]] = None
    user_reference_market_price: Optional[float] = Field(default=None, gt=0)
    include_accessories: bool = True
    currency: Optional[str] = Field(default=None, max_length=10)

    @model_validator(mode="after")
    def validate_reference_price(self):
        if self.user_reference_market_price is not None and not math.isfinite(
            self.user_reference_market_price
        ):
            raise ValueError("Reference market price must be a finite number.")
        return self


class ResaleEstimateResponse(BaseModel):
    product_id: int
    product_name: str
    sufficient_data: bool
    missing_fields: List[str] = []
    indicative_low: Optional[float] = None
    indicative_high: Optional[float] = None
    indicative_midpoint: Optional[float] = None
    currency: str
    is_sample_or_demo: bool = False
    sample_or_demo_reason: Optional[str] = None
    assumptions: List[str]
    disclaimer: str
