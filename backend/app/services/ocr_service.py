import io
from typing import Tuple
from pypdf import PdfReader
from app.core.config import get_settings

_easyocr_reader = None
_easyocr_load_error = None


def _get_easyocr_reader():
    global _easyocr_reader, _easyocr_load_error
    if _easyocr_reader is not None:
        return _easyocr_reader, None
    if _easyocr_load_error is not None:
        return None, _easyocr_load_error
    try:
        import easyocr

        _easyocr_reader = easyocr.Reader(["en"], gpu=False, verbose=False)
        return _easyocr_reader, None
    except Exception as exc:
        _easyocr_load_error = str(exc)
        return None, _easyocr_load_error


def extract_text_from_document(content: bytes, mime_type: str) -> Tuple[str, str, str]:
    """
    Returns (extracted_text, engine_name, ocr_status).
    Never invents text; returns empty string and clear status when OCR is unavailable or fails.
    """
    settings = get_settings()

    if mime_type == "application/pdf":
        try:
            reader = PdfReader(io.BytesIO(content))
            chunks = []
            for page in reader.pages:
                page_text = page.extract_text() or ""
                if page_text.strip():
                    chunks.append(page_text.strip())
            combined = "\n".join(chunks).strip()
            if combined:
                return combined, "pypdf", "completed"
            return "", "pypdf (no embedded text; scanned PDF)", "failed"
        except Exception as exc:
            return "", f"pypdf_error: {exc}", "failed"

    # Image OCR via EasyOCR
    if not settings.ENABLE_EASYOCR:
        return "", "disabled", "skipped"

    reader, load_err = _get_easyocr_reader()
    if reader is None:
        return "", f"easyocr_unavailable ({load_err})", "failed"

    try:
        results = reader.readtext(content, detail=0, paragraph=True)
        text = "\n".join([str(line).strip() for line in results if str(line).strip()]).strip()
        if text:
            return text, "easyocr", "completed"
        return "", "easyocr (no text detected)", "failed"
    except Exception as exc:
        return "", f"easyocr_error: {exc}", "failed"
