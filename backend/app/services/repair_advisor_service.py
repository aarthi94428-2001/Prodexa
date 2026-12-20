from datetime import date
from typing import List, Optional, Tuple
from fastapi import HTTPException, status

from app.models.product import Product
from app.schemas.advisor import RepairVsReplaceResponse, AdvisorFactor
from app.services.currency_service import format_currency, normalize_currency
from app.services.health_score_service import compute_product_health
from app.services.verification_guard_service import assess_product_sample_or_demo


def _compute_recorded_warranty_status(product: Product) -> Tuple[str, bool, Optional[date]]:
    warranty = product.warranty
    if not warranty or not warranty.end_date:
        return "Unknown", False, None
    days_left = (warranty.end_date - date.today()).days
    if days_left < 0:
        return "Expired", False, warranty.end_date
    if days_left <= 30:
        return "Expiring Soon", True, warranty.end_date
    return "Active", True, warranty.end_date


def analyze_repair_vs_replace(
    product: Product,
    repair_estimate: float,
    replacement_price: float,
    expected_extra_years_after_repair: float,
    warranty_covers_repair: bool,
    requested_currency: Optional[str] = None,
) -> RepairVsReplaceResponse:
    """
    Transparent cost-vs-lifecycle comparison using ONLY user-supplied quotes and recorded lifecycle data.
    Never fabricates market prices, never treats unknown age as new, and checks warranty/currency consistency.
    """
    product_currency = normalize_currency(product.currency)
    if requested_currency is not None and normalize_currency(requested_currency) != product_currency:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"Currency mismatch: {product.brand} {product.name} is recorded in {product_currency}, "
                f"not {normalize_currency(requested_currency)}. Enter quotes in {product_currency}."
            ),
        )

    recorded_warranty_status, recorded_warranty_supports, warranty_end_date = (
        _compute_recorded_warranty_status(product)
    )

    if repair_estimate == 0 and not (warranty_covers_repair and recorded_warranty_supports):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                f"A zero ({format_currency(0, product_currency)}) repair estimate is only permitted when "
                f"warranty coverage applies and the recorded warranty is active "
                f"(recorded status: {recorded_warranty_status})."
            ),
        )

    warranty_mismatch = False
    if warranty_covers_repair and recorded_warranty_supports:
        effective_warranty_coverage = True
        warranty_check_note = (
            f"Confirmed: recorded warranty is {recorded_warranty_status} through {warranty_end_date.isoformat()}."
        )
    elif warranty_covers_repair and not recorded_warranty_supports:
        effective_warranty_coverage = False
        warranty_mismatch = True
        if recorded_warranty_status == "Expired" and warranty_end_date:
            warranty_check_note = (
                f"Warranty mismatch: you indicated warranty coverage, but the recorded warranty expired on "
                f"{warranty_end_date.isoformat()}. Evaluated as out-of-warranty."
            )
        else:
            warranty_check_note = (
                "Warranty mismatch: you indicated warranty coverage, but no active warranty end date is recorded. "
                "Evaluated as out-of-warranty until warranty terms are verified."
            )
    elif recorded_warranty_supports and warranty_end_date:
        effective_warranty_coverage = False
        warranty_check_note = (
            f"Recorded warranty is {recorded_warranty_status} through {warranty_end_date.isoformat()}, "
            "though you marked this repair as not covered (e.g., exclusion or out-of-scope damage)."
        )
    else:
        effective_warranty_coverage = False
        warranty_check_note = f"Out of warranty (recorded status: {recorded_warranty_status})."

    # Lifecycle & health signals
    repairs = list(product.repair_records or [])
    prior_repairs_count = len(repairs)
    prior_repair_spend = round(sum(float(r.cost or 0) for r in repairs), 2)
    unresolved_repairs_count = sum(1 for r in repairs if (r.outcome or "Resolved") != "Resolved")
    severe_repairs_count = sum(1 for r in repairs if (r.severity or "") in ("Major", "Critical"))

    maintenance_records_count = len(product.maintenance_records or [])
    health = compute_product_health(product)
    health_score = health.score
    health_grade = health.grade

    # Age must stay None when purchase_date is missing (or invalid future date)
    age_years: Optional[float] = None
    age_unknown_future = False
    if product.purchase_date:
        days_since_purchase = (date.today() - product.purchase_date).days
        if days_since_purchase >= 0:
            age_years = round(days_since_purchase / 365.25, 2)
        else:
            age_unknown_future = True

    repair_ratio = round(repair_estimate / replacement_price, 3)
    cumulative_spend = round(prior_repair_spend + repair_estimate, 2)
    cumulative_ratio = round(cumulative_spend / replacement_price, 3)
    annualized_cost = round(repair_estimate / expected_extra_years_after_repair, 2)

    is_sample, sample_reason = assess_product_sample_or_demo(
        product,
        owner=getattr(product, "owner", None),
        documents=list(product.documents or []),
    )

    repair_fmt = format_currency(repair_estimate, product_currency)
    replacement_fmt = format_currency(replacement_price, product_currency)
    cumulative_fmt = format_currency(cumulative_spend, product_currency)
    prior_spend_fmt = format_currency(prior_repair_spend, product_currency)
    annualized_fmt = format_currency(annualized_cost, product_currency)

    age_display = (
        f"{age_years:.1f} years"
        if age_years is not None
        else ("Unknown (future purchase date recorded)" if age_unknown_future else "Unknown (purchase date not recorded)")
    )

    factors: List[AdvisorFactor] = [
        AdvisorFactor(
            label="Repair-to-Replacement Ratio",
            value=f"{repair_ratio * 100:.1f}% ({repair_fmt} vs {replacement_fmt})",
            weight_note="Repairs at or above 60% of replacement price favor replacement; <= 35% favors repair if lifecycle signals agree.",
        ),
        AdvisorFactor(
            label="Cumulative Repair Spend",
            value=f"{cumulative_ratio * 100:.1f}% ({cumulative_fmt} across {prior_repairs_count + 1} repair(s))",
            weight_note=f"Prior logged repair spend: {prior_spend_fmt}. Reaching >= 75% across 2+ prior repairs favors replacement.",
        ),
        AdvisorFactor(
            label="Recorded Repair Severity & Resolution",
            value=f"{prior_repairs_count} prior ({unresolved_repairs_count} unresolved, {severe_repairs_count} Major/Critical)",
            weight_note="Ongoing/unresolved or Major/Critical prior repairs increase risk when repair cost reaches >= 45% of replacement.",
        ),
        AdvisorFactor(
            label="Recorded Product Age",
            value=age_display,
            weight_note="Unknown purchase dates are never treated as zero age; confirmed age < 5.0 years is required for the strong Repair rule.",
        ),
        AdvisorFactor(
            label="Recorded Health Score & Maintenance",
            value=f"{health_score}/100 ({health_grade}) • {maintenance_records_count} maintenance log(s)",
            weight_note="Computed by Prodexa's deterministic lifecycle rule engine from age, condition, repairs, open claims, and maintenance.",
        ),
        AdvisorFactor(
            label="Warranty Coverage Verification",
            value=f"{recorded_warranty_status}" + (" (Mismatch)" if warranty_mismatch else ""),
            weight_note=warranty_check_note,
        ),
        AdvisorFactor(
            label="Annualized Cost of Repair",
            value=f"{annualized_fmt} / yr",
            weight_note=f"Based on your {expected_extra_years_after_repair:.1f}-year extension estimate in {product_currency}.",
        ),
    ]

    signals_used: List[str] = [
        f"Currency: {product_currency} (quoted repair {repair_fmt} vs replacement {replacement_fmt})",
        f"Warranty: recorded status {recorded_warranty_status}; user warranty checkbox={'Yes' if warranty_covers_repair else 'No'}"
        + (" — MISMATCH DETECTED" if warranty_mismatch else ""),
        f"Product age: {age_display}",
        f"Health Score: {health_score}/100 ({health_grade})",
        f"Repair history: {prior_repairs_count} prior ({prior_spend_fmt}), {unresolved_repairs_count} unresolved, {severe_repairs_count} Major/Critical",
        f"Maintenance history: {maintenance_records_count} logged record(s)",
    ]
    if is_sample:
        signals_used.append(f"Sample/demo status: Testing Only ({sample_reason})")

    # Transparent rule evaluation
    replace_reasons: List[str] = []
    if repair_ratio >= 0.60:
        replace_reasons.append(f"single repair ratio {repair_ratio * 100:.1f}% >= 60%")
    if cumulative_ratio >= 0.75 and prior_repairs_count >= 2:
        replace_reasons.append(
            f"cumulative spend {cumulative_ratio * 100:.1f}% >= 75% across {prior_repairs_count} prior repairs"
        )
    if repair_ratio >= 0.45 and (
        unresolved_repairs_count >= 1 or severe_repairs_count >= 1 or health_score < 55
    ):
        risk_parts = []
        if unresolved_repairs_count >= 1:
            risk_parts.append(f"{unresolved_repairs_count} unresolved repair(s)")
        if severe_repairs_count >= 1:
            risk_parts.append(f"{severe_repairs_count} Major/Critical repair(s)")
        if health_score < 55:
            risk_parts.append(f"low health score ({health_score}/100 {health_grade})")
        replace_reasons.append(
            f"repair ratio {repair_ratio * 100:.1f}% >= 45% alongside {', '.join(risk_parts)}"
        )

    if effective_warranty_coverage and repair_estimate < replacement_price:
        recommendation = "Repair"
        decision_rule = (
            "Confirmed Active Warranty Coverage (recorded warranty supports coverage and quoted out-of-pocket repair is below replacement price)"
        )
        confidence_note = "Favorable — confirmed active warranty coverage"
        explanation = (
            f"Recorded warranty is {recorded_warranty_status} (through {warranty_end_date.isoformat()}) and matches your "
            f"warranty coverage indication, keeping your quoted repair cost ({repair_fmt}) below replacement ({replacement_fmt}). "
            f"Recorded Health Score is {health_score}/100 ({health_grade}) with {maintenance_records_count} maintenance log(s)."
        )
    elif replace_reasons:
        recommendation = "Replace"
        decision_rule = "Replacement Trigger: " + "; ".join(replace_reasons)
        confidence_note = "Economic and lifecycle signals favor replacement"
        mismatch_prefix = f"{warranty_check_note} " if warranty_mismatch else ""
        explanation = (
            f"{mismatch_prefix}Replacement is favored because: {'; '.join(replace_reasons)}. "
            f"Quoted repair is {repair_fmt} vs {replacement_fmt} replacement (cumulative {cumulative_fmt}, "
            f"Health Score {health_score}/100 {health_grade}, {maintenance_records_count} maintenance record(s))."
        )
    elif (
        not warranty_mismatch
        and repair_ratio <= 0.35
        and prior_repairs_count <= 1
        and unresolved_repairs_count == 0
        and severe_repairs_count == 0
        and age_years is not None
        and age_years < 5.0
        and health_score >= 55
    ):
        recommendation = "Repair"
        decision_rule = (
            "Favorable Repair Rule: repair <= 35% of replacement, verified age < 5.0 yrs, "
            "<= 1 resolved non-severe prior repair, and Health Score >= 55"
        )
        confidence_note = "Strong economic and lifecycle case for repair"
        explanation = (
            f"The quoted repair ({repair_fmt}) is {repair_ratio * 100:.1f}% of replacement ({replacement_fmt}), "
            f"verified age is {age_years:.1f} years (< 5.0), prior repairs are limited ({prior_repairs_count}, all resolved and non-severe), "
            f"and Health Score is {health_score}/100 ({health_grade}) with {maintenance_records_count} maintenance log(s). "
            f"Annualized cost over {expected_extra_years_after_repair:.1f} extra year(s) is {annualized_fmt}/yr."
        )
    else:
        recommendation = "Evaluate Carefully"
        caution_reasons: List[str] = []
        if warranty_mismatch:
            caution_reasons.append(f"warranty coverage mismatch ({recorded_warranty_status})")
        if effective_warranty_coverage and repair_estimate >= replacement_price:
            caution_reasons.append("quoted repair cost equals or exceeds replacement price despite warranty")
        if age_years is None:
            caution_reasons.append("product age is unknown (missing or unverified purchase date)")
        elif age_years >= 5.0:
            caution_reasons.append(f"recorded age is {age_years:.1f} years (>= 5.0 yrs)")
        if 0.35 < repair_ratio < 0.60:
            caution_reasons.append(f"moderate repair ratio ({repair_ratio * 100:.1f}%)")
        if unresolved_repairs_count > 0:
            caution_reasons.append(f"{unresolved_repairs_count} unresolved repair(s) on record")
        if severe_repairs_count > 0:
            caution_reasons.append(f"{severe_repairs_count} Major/Critical prior repair(s)")
        if prior_repairs_count >= 2:
            caution_reasons.append(f"{prior_repairs_count} prior repairs logged")
        if health_score < 55:
            caution_reasons.append(f"low Health Score ({health_score}/100 {health_grade})")
        if not caution_reasons:
            caution_reasons.append("moderate cost-to-lifecycle trade-off")

        decision_rule = "Careful Evaluation Zone: " + "; ".join(caution_reasons)
        confidence_note = "Borderline or incomplete lifecycle signals — review carefully"
        explanation = (
            f"{warranty_check_note} Careful evaluation is advised due to: {'; '.join(caution_reasons)}. "
            f"Recorded Health Score is {health_score}/100 ({health_grade}) with {maintenance_records_count} maintenance log(s) "
            f"and annualized repair cost of {annualized_fmt}/yr."
        )

    if is_sample:
        confidence_note = f"Testing Only (Sample/Demo Product) — {confidence_note}"
        disclaimer = (
            f"TESTING ONLY — NOT A GENUINE FINANCIAL RECOMMENDATION: This product is flagged as a sample/demo record "
            f"({sample_reason}). Results are calculated solely for workflow testing in {product_currency} and do not "
            "represent real financial advice or verified market pricing."
        )
    else:
        disclaimer = (
            f"All amounts are in {product_currency} and derived strictly from your entered quotes and recorded lifecycle data. "
            "Prodexa does not pull or fabricate live market pricing."
        )

    return RepairVsReplaceResponse(
        product_id=product.id,
        product_name=f"{product.brand} {product.name}",
        currency=product_currency,
        recommendation=recommendation,
        confidence_note=confidence_note,
        decision_rule=decision_rule,
        signals_used=signals_used,
        repair_to_replacement_ratio=repair_ratio,
        product_age_years=age_years,
        prior_repairs_count=prior_repairs_count,
        prior_repair_spend=prior_repair_spend,
        unresolved_repairs_count=unresolved_repairs_count,
        severe_repairs_count=severe_repairs_count,
        maintenance_records_count=maintenance_records_count,
        health_score=health_score,
        health_grade=health_grade,
        recorded_warranty_status=recorded_warranty_status,
        effective_warranty_coverage=effective_warranty_coverage,
        warranty_mismatch=warranty_mismatch,
        warranty_check_note=warranty_check_note,
        cumulative_repair_ratio=cumulative_ratio,
        is_sample_or_demo=is_sample,
        sample_or_demo_reason=sample_reason,
        factors=factors,
        explanation=explanation,
        disclaimer=disclaimer,
    )
