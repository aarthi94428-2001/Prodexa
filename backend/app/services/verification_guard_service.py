import re
from typing import Iterable, Optional, Tuple

from app.models.document import Document
from app.models.passport_event import PassportEvent
from app.models.product import Product
from app.models.user import User

_DEMO_UID_RE = re.compile(r"^PRX-\d{4}-DEMO", re.IGNORECASE)
_SAMPLE_PREFIX_RE = re.compile(r"^(SAMPLE|DEMO)[-_]", re.IGNORECASE)
_WORD_MARKER_RE = re.compile(r"(?:^|[\W_])(sample|demo)(?:$|[\W_])", re.IGNORECASE)
_SELLER_MARKER_RE = re.compile(
    r"(sample\s+retailer|demo\s+home\s+appliances|(?:^|[\W_])(sample|demo)(?:$|[\W_]))",
    re.IGNORECASE,
)
_OCR_DISCLAIMER_RE = re.compile(
    r"("
    r"sample\s+document|"
    r"not\s+valid\s+as\s+proof\s+of\s+purchase|"
    r"testing\s+copy|"
    r"not\s+for\s+claims|"
    r"fictional\s+sample|"
    r"do\s+not\s+represent\s+a\s+genuine\s+transaction|"
    r"demo\s*/\s*not\s+paid|"
    r"sample\s+entry"
    r")",
    re.IGNORECASE,
)


def _check_product_and_owner(
    product: Optional[Product],
    owner: Optional[User],
) -> Optional[str]:
    if owner and owner.is_demo:
        return "Product belongs to a demo user account."
    if not product:
        return None
    if _DEMO_UID_RE.match((product.product_uid or "").strip()):
        return "Product UID carries a demo prefix."
    if _SAMPLE_PREFIX_RE.match((product.serial_number or "").strip()) or _WORD_MARKER_RE.search(
        product.serial_number or ""
    ):
        return "Product serial number carries a sample/demo marker."
    if _SAMPLE_PREFIX_RE.match((product.invoice_number or "").strip()) or _WORD_MARKER_RE.search(
        product.invoice_number or ""
    ):
        return "Product invoice number carries a sample/demo marker."
    if _SELLER_MARKER_RE.search(product.seller_name or ""):
        return "Product seller name matches a sample/demo retailer."
    if _OCR_DISCLAIMER_RE.search(product.notes or ""):
        return "Product notes contain a sample/test disclaimer."
    return None


def _check_document(doc: Optional[Document]) -> Optional[str]:
    if not doc:
        return None
    if _WORD_MARKER_RE.search(doc.original_filename or ""):
        return "Document filename indicates a sample/demo file."
    if _OCR_DISCLAIMER_RE.search(doc.ocr_text or ""):
        return "Document OCR text contains a sample or test-only disclaimer."
    return None


def assess_document_sample_or_demo(
    doc: Document,
    product: Optional[Product] = None,
    owner: Optional[User] = None,
) -> Tuple[bool, Optional[str]]:
    reason = _check_document(doc) or _check_product_and_owner(product, owner)
    return (reason is not None, reason)


def assess_product_sample_or_demo(
    product: Product,
    owner: Optional[User] = None,
    documents: Optional[Iterable[Document]] = None,
) -> Tuple[bool, Optional[str]]:
    reason = _check_product_and_owner(product, owner)
    if reason:
        return True, reason
    for doc in documents or []:
        doc_reason = _check_document(doc)
        if doc_reason:
            return True, doc_reason
    return False, None


def assess_event_sample_or_demo(
    event: PassportEvent,
    product: Optional[Product] = None,
    owner: Optional[User] = None,
    documents: Optional[Iterable[Document]] = None,
) -> Tuple[bool, Optional[str]]:
    event_text = f"{event.title or ''} {event.description or ''}"
    if _WORD_MARKER_RE.search(event_text) or _OCR_DISCLAIMER_RE.search(event_text):
        return True, "Lifecycle event text contains a sample/demo marker."
    if product is not None:
        return assess_product_sample_or_demo(product, owner=owner, documents=documents)
    if owner and owner.is_demo:
        return True, "Event belongs to a demo user account."
    return False, None
