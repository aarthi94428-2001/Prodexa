import io
from PIL import Image
from tests.helpers import register_and_login


def test_receipt_scan_validation_and_ocr_fallback(client):
    headers, _ = register_and_login(client, "scanner@example.com")

    # Reject disallowed file extension
    bad = client.post(
        "/api/v1/documents/scan-receipt",
        headers=headers,
        files={"file": ("malware.exe", b"MZ1234", "application/octet-stream")},
    )
    assert bad.status_code == 400

    # Upload valid PNG receipt; even if EasyOCR/Gemini unavailable, graceful fallback must work
    buf = io.BytesIO()
    img = Image.new("RGB", (200, 100), color="white")
    img.save(buf, format="PNG")
    buf.seek(0)

    resp = client.post(
        "/api/v1/documents/scan-receipt",
        headers=headers,
        files={"file": ("receipt.png", buf.read(), "image/png")},
    )
    assert resp.status_code == 200, resp.text
    data = resp.json()
    assert data["requires_user_review"] is True
    assert data["document"]["id"] > 0
    assert data["ai_status"] in ("unconfigured", "fallback", "completed", "failed")
    # Never invents missing fields
    assert data["extracted_fields"]["product_name"] is None


def test_gemini_placeholder_and_key_redaction_on_fallback(monkeypatch):
    from app.core.config import Settings, get_settings
    from app.services import ai_extraction_service

    # Placeholder value must NOT be treated as a configured key
    placeholder_settings = Settings(
        SECRET_KEY="test-secret-key-minimum-32-characters-long",
        GEMINI_API_KEY="YOUR_API_KEY_HERE",
    )
    assert placeholder_settings.gemini_configured is False

    monkeypatch.setattr(ai_extraction_service, "get_settings", lambda: placeholder_settings)
    fields, ai_status, ai_msg, _ = ai_extraction_service.extract_structured_receipt_fields(
        "Invoice No: INV-2026-99\nTotal: $299.00\n1 year warranty"
    )
    assert ai_status == "unconfigured"
    assert fields.invoice_number == "INV-2026-99"
    assert fields.purchase_price == 299.0
    assert fields.warranty_duration_months == 12
    assert "YOUR_API_KEY_HERE" not in ai_msg

    # Simulated Gemini error containing a secret key must be redacted before returning
    fake_secret = "AIzaSyFakeTestSecretValue123456789"
    active_settings = Settings(
        SECRET_KEY="test-secret-key-minimum-32-characters-long",
        GEMINI_API_KEY=fake_secret,
    )
    assert active_settings.gemini_configured is True

    class FailingClient:
        def __init__(self, api_key):
            raise RuntimeError(f"Auth error with key={fake_secret}")

    monkeypatch.setattr(ai_extraction_service, "get_settings", lambda: active_settings)
    monkeypatch.setattr(ai_extraction_service.genai, "Client", FailingClient)

    _, err_status, err_msg, _ = ai_extraction_service.extract_structured_receipt_fields(
        "Serial No: SN-ABC12345"
    )
    assert err_status == "fallback"
    assert fake_secret not in err_msg
    assert "[REDACTED]" in err_msg

    # Verify default model ID and full structured JSON extraction with null handling
    default_settings = Settings(SECRET_KEY="test-secret-key-minimum-32-characters-long")
    assert default_settings.GEMINI_MODEL == "gemini-3.5-flash-lite"

    class MockResponse:
        text = '''```json
        {
          "product_name": "ThinkPad X1",
          "brand": "Lenovo",
          "category": "Computing",
          "model_number": "21KC",
          "serial_number": "null",
          "purchase_date": "2026-01-15",
          "purchase_price": 1599.0,
          "currency": "USD",
          "seller_name": "Lenovo Store",
          "invoice_number": "INV-77",
          "warranty_type": "Manufacturer",
          "warranty_provider": "Lenovo Premier",
          "warranty_duration_months": 36,
          "warranty_end_date": "2029-01-15",
          "warranty_coverage_terms": "Onsite hardware support",
          "warranty_exclusions": null
        }
        ```'''

    class MockModels:
        def generate_content(self, model, contents, config):
            assert model == "gemini-3.5-flash-lite"
            return MockResponse()

    class MockClient:
        def __init__(self, api_key):
            self.models = MockModels()

    monkeypatch.setattr(ai_extraction_service, "get_settings", lambda: active_settings)
    monkeypatch.setattr(ai_extraction_service.genai, "Client", MockClient)

    ok_fields, ok_status, _, _ = ai_extraction_service.extract_structured_receipt_fields("Lenovo ThinkPad X1 invoice text")
    assert ok_status == "completed"
    assert ok_fields.product_name == "ThinkPad X1"
    assert ok_fields.serial_number is None
    assert ok_fields.warranty_type == "Manufacturer"
    assert ok_fields.warranty_provider == "Lenovo Premier"
    assert str(ok_fields.warranty_end_date) == "2029-01-15"
    assert ok_fields.warranty_coverage_terms == "Onsite hardware support"
    assert ok_fields.warranty_exclusions is None

    # Verify named-month date formats and fallback extraction of explicit warranty end date & coverage/exclusions
    monkeypatch.setattr(ai_extraction_service, "get_settings", lambda: placeholder_settings)
    fb_fields, fb_status, _, _ = ai_extraction_service.extract_structured_receipt_fields(
        "Invoice Date: 13-Dec-2026\n"
        "Warranty End Date: 12-Dec-2027\n"
        "Coverage: Manufacturing defects only; subject to actual manufacturer terms.\n"
        "Exclusions: Physical damage, misuse, and unauthorised repairs.\n"
    )
    assert fb_status == "unconfigured"
    assert str(fb_fields.purchase_date) == "2026-12-13"
    assert str(fb_fields.warranty_end_date) == "2027-12-12"
    assert fb_fields.warranty_coverage_terms == "Manufacturing defects only; subject to actual manufacturer terms."
    assert fb_fields.warranty_exclusions == "Physical damage, misuse, and unauthorised repairs."

    # Verify warranty_end_date is NOT fabricated when absent from invoice text
    no_end_fields, _, _, _ = ai_extraction_service.extract_structured_receipt_fields(
        "Invoice Date: 13-Dec-2026\n1 year warranty"
    )
    assert no_end_fields.warranty_duration_months == 12
    assert no_end_fields.warranty_end_date is None
    get_settings.cache_clear()
