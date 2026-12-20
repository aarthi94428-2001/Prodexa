import json
import logging
import re
from datetime import date, datetime
from typing import Tuple, Dict, Any, Optional
from google import genai
from google.genai import types

from app.core.config import get_settings
from app.schemas.document import ExtractedReceiptFields

logger = logging.getLogger("prodexa.ai")

EXTRACTION_PROMPT = """You are a strict receipt and warranty invoice extraction engine for Prodexa.
Extract ONLY facts explicitly visible in the provided receipt text or document.
CRITICAL RULES:
1. NEVER invent, guess, extrapolate, or assume missing values.
2. If a field is not clearly stated, return null for that field.
3. Return purchase_date and warranty_end_date in YYYY-MM-DD format ONLY if explicitly visible; otherwise null. Do NOT compute warranty_end_date if only duration is stated.
4. Return purchase_price as a numeric float (e.g. 1299.00) if clearly visible; otherwise null.
5. Return warranty_duration_months as an integer number of months ONLY if warranty duration is explicitly stated (e.g., "1 year warranty" -> 12, "24 months" -> 24); otherwise null.
6. Return category as one of: Electronics, Appliances, Computing, Mobile, Audio, Home & Kitchen, Tools, Automotive, Other — only if clearly determinable from the product name, otherwise null.
7. Return warranty_type as one of: Manufacturer, Extended, Seller, None — only if clearly stated, otherwise null.
8. Output strict JSON matching these exact keys:
{
  "product_name": string | null,
  "brand": string | null,
  "category": string | null,
  "model_number": string | null,
  "serial_number": string | null,
  "purchase_date": string | null,
  "purchase_price": number | null,
  "currency": string | null,
  "seller_name": string | null,
  "invoice_number": string | null,
  "warranty_type": string | null,
  "warranty_provider": string | null,
  "warranty_duration_months": integer | null,
  "warranty_end_date": string | null,
  "warranty_coverage_terms": string | null,
  "warranty_exclusions": string | null
}
"""


def _clean_str(val: Any) -> Optional[str]:
    if not isinstance(val, str):
        return None
    cleaned = val.strip()
    if not cleaned or cleaned.lower() in {"null", "none", "n/a", "na", "unknown"}:
        return None
    return cleaned


def _safe_parse_date(val: Optional[str]) -> Optional[date]:
    if not val or not isinstance(val, str):
        return None
    val = re.sub(r"\s+", " ", val.strip())
    if not val:
        return None
    if re.match(r"^\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}", val):
        val = val[:10]
    formats = (
        "%Y-%m-%d",
        "%d-%m-%Y",
        "%d/%m/%Y",
        "%m/%d/%Y",
        "%Y/%m/%d",
        "%d-%b-%Y",
        "%d %b %Y",
        "%d-%B-%Y",
        "%d %B %Y",
        "%b %d, %Y",
        "%B %d, %Y",
        "%d.%m.%Y",
    )
    for fmt in formats:
        try:
            return datetime.strptime(val, fmt).date()
        except ValueError:
            continue
    return None


def _conservative_regex_fallback(raw_text: str) -> Tuple[ExtractedReceiptFields, Dict[str, Any]]:
    """
    Conservative pattern matcher used ONLY when Gemini is unavailable.
    Only extracts explicitly labeled fields and never fabricates missing data.
    """
    fields = ExtractedReceiptFields()
    confidence: Dict[str, Any] = {}
    if not raw_text:
        return fields, confidence

    # Explicit Invoice / Receipt Number
    inv_match = re.search(r"(?:invoice|inv|receipt)\s*(?:no\.?|#|number)?\s*[:\-\n]\s*([A-Z0-9\-/]{4,40})", raw_text, re.I)
    if inv_match:
        fields.invoice_number = inv_match.group(1).strip()
        confidence["invoice_number"] = "regex_explicit"

    # Explicit Serial Number
    sn_match = re.search(r"(?:serial\s*(?:no\.?|number)?|S/N)\s*[:\-]\s*([A-Z0-9\-]{5,40})", raw_text, re.I)
    if sn_match:
        fields.serial_number = sn_match.group(1).strip()
        confidence["serial_number"] = "regex_explicit"

    # Explicit Model Number
    mod_match = re.search(r"(?:model\s*(?:no\.?|number)?)\s*[:\-]\s*([A-Z0-9\-/]{3,40})", raw_text, re.I)
    if mod_match:
        fields.model_number = mod_match.group(1).strip()
        confidence["model_number"] = "regex_explicit"

    # Explicit Warranty End Date (only if explicitly labeled; never calculated)
    end_match = re.search(
        r"warranty\s*end\s*date\s*[:\-]?\s*(\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}[-/][A-Za-z]{3,9}[-/]\d{4}|\d{2}[/-]\d{2}[/-]\d{4})",
        raw_text,
        re.I,
    )
    if end_match:
        parsed_end = _safe_parse_date(end_match.group(1))
        if parsed_end:
            fields.warranty_end_date = parsed_end
            confidence["warranty_end_date"] = "regex_explicit"

    # Explicit Purchase / Invoice Date
    date_match = re.search(
        r"(?:purchase|invoice)\s*date\s*[:\-\s]+(\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}[-/\s][A-Za-z]{3,9}[-/\s]\d{4}|\d{2}[/-]\d{2}[/-]\d{4})",
        raw_text,
        re.I,
    ) or re.search(r"(\d{4}[-/]\d{2}[-/]\d{2}|\d{1,2}-[A-Za-z]{3,9}-\d{4}|\d{2}[/-]\d{2}[/-]\d{4})", raw_text)
    if date_match:
        parsed = _safe_parse_date(date_match.group(1))
        if parsed:
            fields.purchase_date = parsed
            confidence["purchase_date"] = "regex_date"

    # Explicit Total amount
    total_match = re.search(r"(?:total|grand\s*total|amount\s*paid)\s*[:\-]?\s*([$€£₹]|USD|EUR|INR|GBP)?\s*([0-9,]+\.[0-9]{2})", raw_text, re.I)
    if total_match:
        sym = total_match.group(1) or ""
        try:
            fields.purchase_price = float(total_match.group(2).replace(",", ""))
            sym_map = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}
            if sym in sym_map:
                fields.currency = sym_map[sym]
            elif sym.upper() in ("USD", "EUR", "GBP", "INR"):
                fields.currency = sym.upper()
            confidence["purchase_price"] = "regex_total"
        except ValueError:
            pass

    # Explicit warranty duration
    war_match = re.search(r"(?:duration\s*[:\-]?\s*)?(\d{1,2})\s*(year|yr|years|yrs|month|months)(?:\s*warranty)?", raw_text, re.I)
    if war_match and ("warranty" in raw_text.lower() or "duration" in war_match.group(0).lower()):
        num = int(war_match.group(1))
        unit = war_match.group(2).lower()
        fields.warranty_duration_months = num * 12 if unit.startswith("y") else num
        confidence["warranty_duration_months"] = "regex_explicit"

    # Explicit Coverage & Exclusions lines
    cov_match = re.search(r"(?:^|\n)\s*coverage(?:\s*terms)?\s*[:\-]?\s*(.+)", raw_text, re.I)
    if cov_match:
        fields.warranty_coverage_terms = cov_match.group(1).strip()
        confidence["warranty_coverage_terms"] = "regex_explicit"

    exc_match = re.search(r"(?:^|\n)\s*exclusions?\s*[:\-]?\s*(.+)", raw_text, re.I)
    if exc_match:
        fields.warranty_exclusions = exc_match.group(1).strip()
        confidence["warranty_exclusions"] = "regex_explicit"

    return fields, confidence


def _parse_gemini_json(raw_text: str) -> Dict[str, Any]:
    cleaned = (raw_text or "").strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.I)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    parsed = json.loads(cleaned)
    if isinstance(parsed, list) and len(parsed) == 1 and isinstance(parsed[0], dict):
        return parsed[0]
    if not isinstance(parsed, dict):
        raise ValueError("AI response was not a JSON object")
    return parsed


def _sanitize_error_message(exc: Exception, api_key: str) -> str:
    msg = str(exc)
    if api_key and api_key.strip():
        msg = msg.replace(api_key.strip(), "[REDACTED]")
    msg = re.sub(r"AIza[0-9A-Za-z\-_]{10,}", "[REDACTED]", msg)
    msg = re.sub(r"(key=)[^&\s\"']+", r"\1[REDACTED]", msg, flags=re.I)
    return f"{type(exc).__name__}: {msg[:180]}"


def extract_structured_receipt_fields(
    raw_text: str,
    file_bytes: Optional[bytes] = None,
    mime_type: Optional[str] = None,
) -> Tuple[ExtractedReceiptFields, str, str, Dict[str, Any]]:
    """
    Returns (fields, ai_status, ai_message, field_confidence).
    ai_status in {"completed", "unconfigured", "fallback", "failed"}
    """
    settings = get_settings()

    if not settings.gemini_configured:
        fields, confidence = _conservative_regex_fallback(raw_text)
        return (
            fields,
            "unconfigured",
            "GEMINI_API_KEY is not configured. Using conservative pattern matching on extracted text; please review and complete fields manually.",
            confidence,
        )

    api_key = settings.GEMINI_API_KEY.strip()
    try:
        client = genai.Client(api_key=api_key)
        contents = [EXTRACTION_PROMPT]
        if raw_text.strip():
            contents.append(f"OCR / Document Text:\n{raw_text[:12000]}")
        elif file_bytes and mime_type:
            contents.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type))
        else:
            return (
                ExtractedReceiptFields(),
                "failed",
                "No OCR text or readable document content available for AI extraction. Please enter details manually.",
                {},
            )

        # If OCR text was sparse on an image/PDF, also attach document bytes when available so Gemini can inspect directly
        if raw_text.strip() and len(raw_text.strip()) < 80 and file_bytes and mime_type:
            contents.append(types.Part.from_bytes(data=file_bytes, mime_type=mime_type))

        response = client.models.generate_content(
            model=settings.GEMINI_MODEL.strip(),
            contents=contents,
            config=types.GenerateContentConfig(
                temperature=0.0,
                response_mime_type="application/json",
            ),
        )

        data = _parse_gemini_json(response.text or "")

        parsed_date = _safe_parse_date(_clean_str(data.get("purchase_date")))
        parsed_end_date = _safe_parse_date(_clean_str(data.get("warranty_end_date")))
        raw_price = data.get("purchase_price")
        price_val: Optional[float] = None
        if raw_price is not None:
            try:
                p = float(raw_price)
                if p >= 0:
                    price_val = round(p, 2)
            except (TypeError, ValueError):
                price_val = None

        raw_war = data.get("warranty_duration_months")
        war_val: Optional[int] = None
        if raw_war is not None:
            try:
                w = int(raw_war)
                if 0 <= w <= 240:
                    war_val = w
            except (TypeError, ValueError):
                war_val = None

        fields = ExtractedReceiptFields(
            product_name=_clean_str(data.get("product_name")),
            brand=_clean_str(data.get("brand")),
            category=_clean_str(data.get("category")),
            model_number=_clean_str(data.get("model_number")),
            serial_number=_clean_str(data.get("serial_number")),
            purchase_date=parsed_date,
            purchase_price=price_val,
            currency=_clean_str(data.get("currency")),
            seller_name=_clean_str(data.get("seller_name")),
            invoice_number=_clean_str(data.get("invoice_number")),
            warranty_type=_clean_str(data.get("warranty_type")),
            warranty_provider=_clean_str(data.get("warranty_provider")),
            warranty_duration_months=war_val,
            warranty_end_date=parsed_end_date,
            warranty_coverage_terms=_clean_str(data.get("warranty_coverage_terms")),
            warranty_exclusions=_clean_str(data.get("warranty_exclusions")),
        )
        confidence = {k: "gemini_verified_from_doc" for k, v in fields.model_dump().items() if v is not None}
        return (
            fields,
            "completed",
            "Fields extracted via Gemini AI from document. Please verify all values before saving.",
            confidence,
        )
    except Exception as exc:
        fields, confidence = _conservative_regex_fallback(raw_text)
        safe_err = _sanitize_error_message(exc, api_key)
        logger.warning("Gemini bill extraction failed (%s); falling back to conservative OCR matching.", safe_err)
        return (
            fields,
            "fallback",
            f"Gemini extraction encountered an error ({safe_err}). Falling back to conservative text matching; please verify and complete fields manually.",
            confidence,
        )
