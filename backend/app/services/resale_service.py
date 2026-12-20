from datetime import date
from typing import List, Optional
from fastapi import HTTPException, status

from app.models.product import Product
from app.schemas.advisor import ResaleEstimateResponse
from app.services.currency_service import format_currency, normalize_currency
from app.services.verification_guard_service import assess_product_sample_or_demo


def estimate_indicative_resale(
    product: Product,
    user_condition: Optional[str] = None,
    user_reference_market_price: Optional[float] = None,
    include_accessories: bool = True,
    requested_currency: Optional[str] = None,
) -> ResaleEstimateResponse:
    """
    Provides an indicative resale estimate ONLY when sufficient user-entered data exists.
    Explains every assumption and never presents guesses as live market prices.
    """
    product_currency = normalize_currency(product.currency)
    if requested_currency is not None and normalize_currency(requested_currency) != product_currency:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Currency mismatch: {product.brand} {product.name} is recorded in {product_currency}, "
                f"not {normalize_currency(requested_currency)}. Enter reference price in {product_currency}."
            ),
        )

    is_sample, sample_reason = assess_product_sample_or_demo(
        product,
        owner=getattr(product, "owner", None),
        documents=list(product.documents or []),
    )

    missing: List[str] = []
    base_price = user_reference_market_price or product.purchase_price
    if base_price is None or base_price <= 0:
        missing.append("purchase_price or user_reference_market_price")
    if product.purchase_date is None:
        missing.append("purchase_date (needed to determine product age)")
    elif product.purchase_date > date.today():
        missing.append("valid non-future purchase_date (needed to determine product age)")

    if missing:
        return ResaleEstimateResponse(
            product_id=product.id,
            product_name=f"{product.brand} {product.name}",
            sufficient_data=False,
            missing_fields=missing,
            currency=product_currency,
            is_sample_or_demo=is_sample,
            sample_or_demo_reason=sample_reason,
            assumptions=[
                "Resale estimation is disabled when a valid purchase/reference price or purchase date is missing.",
                "Prodexa refuses to guess unrecorded prices or fabricate live marketplace quotes.",
            ],
            disclaimer=(
                "Provide both a purchase (or current reference) price and a valid purchase date to compute an indicative range."
            ),
        )

    age_years = (date.today() - product.purchase_date).days / 365.25
    # Simple, transparent geometric depreciation baseline (~18%/yr, floored at 15% of base)
    age_retention = max(0.15, 0.82 ** age_years)

    condition_multipliers = {
        "Excellent": 1.05,
        "Good": 0.92,
        "Fair": 0.72,
        "Needs Repair": 0.42,
    }
    if user_condition is not None:
        if user_condition not in condition_multipliers:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="Unsupported condition. Allowed values: Excellent, Good, Fair, Needs Repair.",
            )
        condition = user_condition
    else:
        condition = (
            product.condition_status
            if product.condition_status in condition_multipliers
            else "Good"
        )
    cond_mult = condition_multipliers[condition]

    repairs_count = len(product.repair_records or [])
    repair_mult = max(0.75, 1.0 - (0.04 * repairs_count))
    acc_mult = 1.04 if include_accessories else 0.96

    midpoint = round(base_price * age_retention * cond_mult * repair_mult * acc_mult, 2)
    low = round(midpoint * 0.88, 2)
    high = round(midpoint * 1.12, 2)

    price_source = (
        f"user-entered reference market price ({format_currency(user_reference_market_price, product_currency)})"
        if user_reference_market_price
        else f"recorded purchase price ({format_currency(product.purchase_price, product_currency)})"
    )

    assumptions: List[str] = []
    if is_sample:
        assumptions.append(
            f"TESTING ONLY: Sample/demo product detected ({sample_reason}). Outputs are strictly for demonstration."
        )
    assumptions.extend(
        [
            f"Base anchor ({product_currency}): {price_source}.",
            f"Recorded product age: {age_years:.1f} years -> baseline age retention factor {age_retention * 100:.1f}% (18% annual straight-curve depreciation assumption, 15% floor).",
            f"Condition adjustment ({condition}): {cond_mult * 100:.0f}%.",
            f"Repair history adjustment ({repairs_count} logged repair(s)): {repair_mult * 100:.0f}%.",
            f"Accessories / box factor: {'Included (+4%)' if include_accessories else 'Excluded (-4%)'}.",
            "Indicative spread: ±12% around midpoint.",
        ]
    )

    if is_sample:
        disclaimer = (
            f"TESTING ONLY — NOT A GENUINE MARKET VALUATION: Sample/demo product ({sample_reason}). "
            f"Computed strictly from sample/entered inputs in {product_currency} for testing only."
        )
    else:
        disclaimer = (
            f"Indicative Estimate Only ({product_currency}): Calculated mathematically from your entered price, recorded age, "
            "and condition. This is NOT a live marketplace valuation or guaranteed buyer offer."
        )

    return ResaleEstimateResponse(
        product_id=product.id,
        product_name=f"{product.brand} {product.name}",
        sufficient_data=True,
        missing_fields=[],
        indicative_low=low,
        indicative_high=high,
        indicative_midpoint=midpoint,
        currency=product_currency,
        is_sample_or_demo=is_sample,
        sample_or_demo_reason=sample_reason,
        assumptions=assumptions,
        disclaimer=disclaimer,
    )
