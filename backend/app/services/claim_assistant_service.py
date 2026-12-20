from datetime import date, datetime
import logging
from typing import List, Optional
from google import genai
from google.genai import types

from app.core.config import get_settings
from app.core.security import create_claim_analysis_token
from app.models.product import Product
from app.models.user import User
from app.schemas.claim import ChecklistItem, ClaimDraftResponse
from app.services.verification_guard_service import assess_product_sample_or_demo

logger = logging.getLogger("prodexa.ai")


DISCLAIMER = (
    "Preliminary Assessment Only: This check evaluates recorded dates and attached documents in Prodexa. "
    "Final warranty coverage and claim approval are determined solely by the manufacturer, seller, or warranty provider."
)
SAMPLE_DEMO_ELIGIBILITY = "Sample/Demo Record – Eligibility Not Assessed"
SAMPLE_DEMO_DISCLAIMER = (
    "Sample/Demo Notice: The sample invoice, serial number, and product details on this record are for testing only "
    "and do not establish actual purchase or warranty proof. This record cannot be submitted as a genuine manufacturer claim."
)
DEMO_EMAIL_LABEL = "TESTING ONLY – NOT FOR MANUFACTURER SUBMISSION"


def ensure_demo_claim_email_label(draft_text: Optional[str]) -> str:
    """Ensure sample/demo claim email drafts visibly retain the testing-only disclaimer label."""
    cleaned = (draft_text or "").strip()
    if DEMO_EMAIL_LABEL in cleaned:
        return cleaned
    banner = f"[{DEMO_EMAIL_LABEL}]"
    return f"{banner}\n\n{cleaned}" if cleaned else banner


def evaluate_preliminary_claim(
    product: Product,
    owner: User,
    issue_summary: str,
    issue_description: str,
    issue_date: Optional[datetime] = None,
) -> ClaimDraftResponse:
    warranty = product.warranty
    docs = list(product.documents or [])
    effective_owner = getattr(product, "owner", None) or owner
    is_sample, sample_reason = assess_product_sample_or_demo(
        product,
        owner=effective_owner,
        documents=docs,
    )
    check_date = issue_date.date() if issue_date else date.today()

    has_receipt = any(d.doc_type in ("receipt", "warranty_card") for d in docs)
    has_serial = bool(product.serial_number and product.serial_number.strip())
    has_purchase_date = product.purchase_date is not None

    checklist: List[ChecklistItem] = [
        ChecklistItem(
            item="Proof of Purchase / Receipt",
            present=False if is_sample else has_receipt,
            detail=(
                "Sample/demo document detected — testing only, does not establish genuine proof of purchase."
                if is_sample
                else (
                    "Receipt or warranty document attached."
                    if has_receipt
                    else "No receipt or warranty document uploaded yet."
                )
            ),
        ),
        ChecklistItem(
            item="Product Serial Number",
            present=False if is_sample else has_serial,
            detail=(
                f"Sample/demo serial recorded ({product.serial_number}) — testing only, not valid manufacturer serial proof."
                if is_sample and has_serial
                else (
                    f"Recorded: {product.serial_number}"
                    if has_serial
                    else "Missing serial number (often required by manufacturers)."
                )
            ),
        ),
        ChecklistItem(
            item="Purchase Date",
            present=has_purchase_date,
            detail=f"Recorded: {product.purchase_date.isoformat()}" if has_purchase_date else "Purchase date not recorded.",
        ),
        ChecklistItem(
            item="Warranty Terms / End Date",
            present=bool(warranty and warranty.end_date),
            detail=(
                f"{warranty.warranty_type} warranty ending {warranty.end_date.isoformat()}"
                if (warranty and warranty.end_date)
                else "Warranty end date not recorded."
            ),
        ),
    ]

    settings = get_settings()
    ai_assisted = False

    if is_sample:
        preliminary = SAMPLE_DEMO_ELIGIBILITY
        reason = (
            f"Detected sample/demo record ({sample_reason}). The sample invoice and product details are for testing only "
            "and do not establish actual purchase or warranty proof. Saving is restricted to a clearly labelled demo Draft; "
            "submitting as a genuine manufacturer claim is blocked."
        )
        disclaimer_text = SAMPLE_DEMO_DISCLAIMER
        draft = ensure_demo_claim_email_label(
            _build_template_email(product, owner, issue_summary, issue_description, warranty, is_sample=True)
        )
    else:
        disclaimer_text = DISCLAIMER
        if not warranty or not warranty.end_date:
            preliminary = "Insufficient Warranty Data"
            reason = (
                "Warranty end date is not recorded for this product. Upload warranty documentation or enter the warranty "
                "duration/end date to evaluate preliminary date eligibility."
            )
        elif check_date <= warranty.end_date:
            if has_receipt and has_serial:
                preliminary = "Potentially Eligible (Preliminary)"
                reason = (
                    f"Recorded warranty ({warranty.warranty_type}) is active through {warranty.end_date.isoformat()}, and both "
                    "proof of purchase and serial number are on file. Subject to manufacturer coverage terms and physical inspection."
                )
            else:
                preliminary = "Potentially Eligible — Missing Documentation"
                missing = [c.item for c in checklist if not c.present]
                reason = (
                    f"Recorded warranty is active through {warranty.end_date.isoformat()}, but the following required details are missing: "
                    + ", ".join(missing)
                    + "."
                )
        else:
            days_past = (check_date - warranty.end_date).days
            preliminary = "Likely Out of Warranty (Preliminary)"
            reason = (
                f"Recorded warranty expired on {warranty.end_date.isoformat()} ({days_past} day(s) prior to the reported issue date). "
                "Standard manufacturer coverage may no longer apply unless extended coverage or consumer statutory rights exist."
            )

        # Generate editable claim email draft
        draft = _build_template_email(product, owner, issue_summary, issue_description, warranty)

        if settings.gemini_configured:
            try:
                client = genai.Client(api_key=settings.GEMINI_API_KEY.strip())
                prompt = f"""Draft a clear, polite, professional warranty claim email using ONLY the verified facts below.
Do NOT invent any serial numbers, invoice numbers, dates, warranty terms, or claim approval guarantees.
If a field is 'Not provided', leave a clear bracketed placeholder like [Insert Serial Number].

Facts:
- Owner Name: {owner.full_name}
- Owner Email: {owner.email}
- Product: {product.brand} {product.name}
- Model Number: {product.model_number or '[Insert Model Number]'}
- Serial Number: {product.serial_number or '[Insert Serial Number]'}
- Purchase Date: {product.purchase_date.isoformat() if product.purchase_date else '[Insert Purchase Date]'}
- Seller: {product.seller_name or '[Insert Seller Name]'}
- Invoice Number: {product.invoice_number or '[Insert Invoice Number]'}
- Warranty Provider: {(warranty.provider if warranty and warranty.provider else product.brand)}
- Warranty Type: {(warranty.warranty_type if warranty else 'Manufacturer')}
- Recorded Warranty End Date: {(warranty.end_date.isoformat() if warranty and warranty.end_date else 'Not recorded')}
- Issue Summary: {issue_summary}
- Issue Description: {issue_description}

Return only the plain-text email (Subject line + Body)."""

                resp = client.models.generate_content(
                    model=settings.GEMINI_MODEL.strip(),
                    contents=prompt,
                    config=types.GenerateContentConfig(temperature=0.2),
                )
                if resp.text and resp.text.strip():
                    draft = resp.text.strip()
                    ai_assisted = True
            except Exception as exc:
                logger.warning("Gemini claim email draft failed (%s); using structured template fallback.", type(exc).__name__)
                ai_assisted = False

    analysis_token = create_claim_analysis_token(
        user_id=owner.id,
        product_id=product.id,
        issue_summary=issue_summary,
        issue_description=issue_description,
    )

    return ClaimDraftResponse(
        analysis_token=analysis_token,
        is_sample_or_demo=is_sample,
        sample_or_demo_reason=sample_reason,
        preliminary_eligibility=preliminary,
        eligibility_reason=reason,
        disclaimer=disclaimer_text,
        document_checklist=checklist,
        claim_email_draft=draft,
        ai_assisted=ai_assisted,
    )


def _build_template_email(
    product: Product,
    owner: User,
    issue_summary: str,
    issue_description: str,
    warranty,
    *,
    is_sample: bool = False,
) -> str:
    provider = warranty.provider if (warranty and warranty.provider) else f"{product.brand} Support"
    serial = product.serial_number or "[Insert Serial Number]"
    model = product.model_number or "[Insert Model Number]"
    pdate = product.purchase_date.isoformat() if product.purchase_date else "[Insert Purchase Date]"
    inv = product.invoice_number or "[Insert Invoice Number]"
    seller = product.seller_name or "[Insert Seller Name]"

    subject_prefix = "[DEMO DRAFT] " if is_sample else ""
    sample_notice = (
        f"[{DEMO_EMAIL_LABEL}]\n"
        "Note: Generated from sample/demo product data for workflow testing only. "
        "Does not establish genuine purchase or warranty proof.\n\n"
        if is_sample
        else ""
    )

    return (
        f"{sample_notice}"
        f"Subject: {subject_prefix}Warranty Service Request – {product.brand} {product.name} ({issue_summary})\n\n"
        f"Dear {provider} Support Team,\n\n"
        f"I am writing to request warranty service evaluation for my {product.brand} {product.name}.\n\n"
        f"Product & Purchase Details:\n"
        f"- Product Name: {product.brand} {product.name}\n"
        f"- Model Number: {model}\n"
        f"- Serial Number: {serial}\n"
        f"- Purchase Date: {pdate}\n"
        f"- Seller / Retailer: {seller}\n"
        f"- Invoice / Receipt Number: {inv}\n\n"
        f"Reported Issue:\n"
        f"- Summary: {issue_summary}\n"
        f"- Details: {issue_description}\n\n"
        f"I have attached my proof of purchase and relevant supporting documentation for your review. "
        f"Please let me know the next steps for inspection or repair authorization.\n\n"
        f"Sincerely,\n"
        f"{owner.full_name}\n"
        f"{owner.email}"
    )
