from datetime import date
from typing import List
from app.models.product import Product
from app.schemas.product import HealthBreakdown, HealthFactor


def compute_product_health(product: Product) -> HealthBreakdown:
    """
    Transparent, deterministic rule-based Product Health Score (0-100).
    Uses ONLY recorded age, condition status, repair history, open claims, and maintenance history.
    Never claims to diagnose physical hardware condition.
    """
    base_score = 100
    score = base_score
    factors: List[HealthFactor] = []
    suggestions: List[str] = []

    today = date.today()

    # 1. Age factor
    if product.purchase_date:
        if product.purchase_date > today:
            factors.append(
                HealthFactor(
                    factor="Product Age",
                    impact=0,
                    detail="Recorded purchase date is in the future; lifecycle age skipped until corrected.",
                )
            )
            suggestions.append("Verify the purchase date — future dates are not treated as product age.")
        else:
            age_years = (today - product.purchase_date).days / 365.25
            if age_years > 5:
                delta = -20
                factors.append(HealthFactor(factor="Product Age", impact=delta, detail=f"Recorded age is {age_years:.1f} years (>5 years)."))
                score += delta
            elif age_years > 3:
                delta = -12
                factors.append(HealthFactor(factor="Product Age", impact=delta, detail=f"Recorded age is {age_years:.1f} years (3–5 years)."))
                score += delta
            elif age_years > 1:
                delta = -5
                factors.append(HealthFactor(factor="Product Age", impact=delta, detail=f"Recorded age is {age_years:.1f} years (1–3 years)."))
                score += delta
            else:
                factors.append(HealthFactor(factor="Product Age", impact=0, detail=f"Recorded age is {age_years:.1f} years (<1 year)."))
    else:
        factors.append(HealthFactor(factor="Product Age", impact=0, detail="Purchase date not recorded; age penalty skipped."))
        suggestions.append("Record the purchase date to improve lifecycle age tracking accuracy.")

    # 2. Recorded condition status
    condition_penalties = {
        "Excellent": 0,
        "Good": -3,
        "Fair": -12,
        "Needs Repair": -28,
    }
    cond = product.condition_status or "Good"
    cond_delta = condition_penalties.get(cond, -5)
    factors.append(HealthFactor(factor="Recorded Condition", impact=cond_delta, detail=f"Owner-reported condition status: {cond}."))
    score += cond_delta
    if cond in ("Fair", "Needs Repair"):
        suggestions.append("Review repair vs. replacement economics before committing to out-of-warranty service.")

    # 3. Repair history
    repairs = list(product.repair_records or [])
    if repairs:
        severity_penalties = {"Minor": 0, "Moderate": -3, "Major": -7, "Critical": -12}
        total_repair_impact = 0
        unresolved_count = 0
        for rep in repairs:
            rep_delta = -6 + severity_penalties.get(rep.severity, -3)
            if rep.outcome != "Resolved":
                rep_delta -= 5
                unresolved_count += 1
            total_repair_impact += rep_delta
        factors.append(
            HealthFactor(
                factor="Repair History",
                impact=total_repair_impact,
                detail=f"{len(repairs)} recorded repair(s) ({unresolved_count} unresolved/ongoing).",
            )
        )
        score += total_repair_impact
        if len(repairs) >= 2:
            suggestions.append("Multiple repairs logged; monitor cumulative repair spend against replacement cost.")
    else:
        factors.append(HealthFactor(factor="Repair History", impact=0, detail="No repairs recorded."))

    # 4. Open warranty claims
    claims = list(product.claims or [])
    open_claims = [c for c in claims if c.status in ("Draft", "Submitted", "Under Review")]
    if open_claims:
        claim_delta = -5 * len(open_claims)
        factors.append(
            HealthFactor(
                factor="Open Claims / Issues",
                impact=claim_delta,
                detail=f"{len(open_claims)} active or pending warranty claim(s).",
            )
        )
        score += claim_delta
        suggestions.append("Track open warranty claim status and ensure all required proof-of-purchase documents are attached.")

    # 5. Maintenance bonus
    maintenance_list = list(product.maintenance_records or [])
    if maintenance_list:
        bonus = min(12, len(maintenance_list) * 3)
        factors.append(
            HealthFactor(
                factor="Preventive Maintenance",
                impact=bonus,
                detail=f"{len(maintenance_list)} maintenance record(s) logged (+3 each, capped at +12).",
            )
        )
        score += bonus
    else:
        factors.append(HealthFactor(factor="Preventive Maintenance", impact=0, detail="No preventive maintenance records logged yet."))
        suggestions.append("Log routine cleaning, inspections, or firmware updates to maintain an accurate lifecycle record.")

    # Warranty check suggestion
    if not product.warranty or not product.warranty.end_date:
        suggestions.append("Add warranty expiration details to enable timely expiry alerts and preliminary claim checks.")

    final_score = max(0, min(100, int(round(score))))
    if final_score >= 80:
        grade = "Healthy"
    elif final_score >= 55:
        grade = "Monitor"
    else:
        grade = "Attention Needed"

    if not suggestions:
        suggestions.append("Keep receipts and maintenance logs updated in the Digital Product Passport.")

    return HealthBreakdown(
        score=final_score,
        grade=grade,
        base_score=base_score,
        factors=factors,
        explanation=(
            f"Score starts at {base_score} and adjusts deterministically for recorded age, owner-reported condition ({cond}), "
            f"{len(repairs)} repair record(s), {len(open_claims)} open claim(s), and {len(maintenance_list)} maintenance log(s)."
        ),
        limitations=(
            "This is a rule-based lifecycle index derived strictly from user-recorded dates, condition labels, maintenance logs, "
            "and repair/claim history. It does not perform physical diagnostics or measure actual internal hardware wear."
        ),
        suggestions=suggestions,
    )


def sync_product_health(product: Product) -> HealthBreakdown:
    breakdown = compute_product_health(product)
    product.health_score = breakdown.score
    product.health_grade = breakdown.grade
    return breakdown
