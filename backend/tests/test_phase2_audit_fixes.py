from datetime import date, timedelta

from app.models.passport_event import PassportEvent
from app.services.health_score_service import compute_product_health
from tests.helpers import create_admin_headers, register_and_login


def _create_product(client, headers, **overrides):
    payload = {
        "name": "Phase2 Test Appliance",
        "brand": "Bosch",
        "serial_number": "BOSCH-P2-1001",
        "purchase_date": (date.today() - timedelta(days=90)).isoformat(),
        "purchase_price": 32000.0,
        "currency": "INR",
        "seller_name": "Authorized Dealer",
        "invoice_number": "INV-P2-1001",
        "warranty": {
            "warranty_type": "Manufacturer",
            "provider": "Bosch India",
            "duration_months": 24,
            "start_date": (date.today() - timedelta(days=90)).isoformat(),
            "end_date": (date.today() + timedelta(days=640)).isoformat(),
            "coverage_terms": "Manufacturing defects only.",
            "exclusions": "Physical damage and misuse.",
        },
    }
    payload.update(overrides)
    resp = client.post("/api/v1/products", headers=headers, json=payload)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_public_passport_token_rotation_and_archived_product_hidden(client):
    headers, _ = register_and_login(client, "p2.share@example.com")
    prod = _create_product(client, headers, serial_number="BOSCH-P2-SHARE")
    product_id = prod["id"]

    # Enable sharing -> gets token1
    s1 = client.post(
        f"/api/v1/passport/product/{product_id}/share",
        headers=headers,
        json={"share_enabled": True},
    )
    assert s1.status_code == 200
    token1 = s1.json()["share_token"]
    assert token1

    pub1 = client.get(f"/api/v1/passport/public/{token1}")
    assert pub1.status_code == 200
    body1 = pub1.text
    assert "INV-P2-1001" not in body1
    assert "32000" not in body1
    assert "Authorized Dealer" not in body1
    assert "p2.share@example.com" not in body1
    assert "download_url" not in body1

    # Disable sharing -> token1 returns 404
    s_off = client.post(
        f"/api/v1/passport/product/{product_id}/share",
        headers=headers,
        json={"share_enabled": False},
    )
    assert s_off.status_code == 200
    assert s_off.json()["share_token"] is None
    assert client.get(f"/api/v1/passport/public/{token1}").status_code == 404

    # Re-enable sharing -> rotates to NEW token2; old token1 stays permanently dead
    s2 = client.post(
        f"/api/v1/passport/product/{product_id}/share",
        headers=headers,
        json={"share_enabled": True},
    )
    assert s2.status_code == 200
    token2 = s2.json()["share_token"]
    assert token2 and token2 != token1
    assert client.get(f"/api/v1/passport/public/{token1}").status_code == 404
    assert client.get(f"/api/v1/passport/public/{token2}").status_code == 200

    # Archive product -> public passport link immediately returns 404 even while share_enabled=True
    arch = client.patch(
        f"/api/v1/products/{product_id}",
        headers=headers,
        json={"is_archived": True},
    )
    assert arch.status_code == 200
    assert client.get(f"/api/v1/passport/public/{token2}").status_code == 404


def test_maintenance_and_repair_delete_syncs_passport_timeline(client, db_session):
    headers, _ = register_and_login(client, "p2.timeline@example.com")
    prod = _create_product(client, headers, serial_number="BOSCH-P2-TIME")
    product_id = prod["id"]

    # Add and delete unverified maintenance -> matching stale event removed
    m = client.post(
        f"/api/v1/maintenance/product/{product_id}",
        headers=headers,
        json={
            "title": "Annual Filter Cleaning",
            "maintenance_type": "Preventive",
            "performed_at": date.today().isoformat(),
            "notes": "Cleaned intake filter",
        },
    )
    assert m.status_code == 201
    m_id = m.json()["id"]
    assert (
        db_session.query(PassportEvent)
        .filter(PassportEvent.product_id == product_id, PassportEvent.title == "Maintenance: Annual Filter Cleaning")
        .count()
        == 1
    )
    assert client.delete(f"/api/v1/maintenance/{m_id}", headers=headers).status_code == 200
    assert (
        db_session.query(PassportEvent)
        .filter(PassportEvent.product_id == product_id, PassportEvent.title == "Maintenance: Annual Filter Cleaning")
        .count()
        == 0
    )

    # Add and delete unverified repair -> matching stale event removed
    r1 = client.post(
        f"/api/v1/repairs/product/{product_id}",
        headers=headers,
        json={
            "issue_description": "Loose door latch tightened",
            "repair_date": date.today().isoformat(),
            "cost": 450.0,
            "severity": "Minor",
            "outcome": "Resolved",
        },
    )
    assert r1.status_code == 201
    r1_id = r1.json()["id"]
    assert (
        db_session.query(PassportEvent)
        .filter(PassportEvent.product_id == product_id, PassportEvent.description == "Loose door latch tightened")
        .count()
        == 1
    )
    assert client.delete(f"/api/v1/repairs/{r1_id}", headers=headers).status_code == 200
    assert (
        db_session.query(PassportEvent)
        .filter(PassportEvent.product_id == product_id, PassportEvent.description == "Loose door latch tightened")
        .count()
        == 0
    )

    # Add verified repair -> deleting preserves verified event and logs removal event
    r2 = client.post(
        f"/api/v1/repairs/product/{product_id}",
        headers=headers,
        json={
            "issue_description": "Verified pump replacement",
            "repair_date": date.today().isoformat(),
            "cost": 3500.0,
            "severity": "Major",
            "outcome": "Resolved",
        },
    )
    assert r2.status_code == 201
    ev = (
        db_session.query(PassportEvent)
        .filter(PassportEvent.product_id == product_id, PassportEvent.description == "Verified pump replacement")
        .first()
    )
    ev.is_verified = True
    ev.verification_source = "Admin Verified Service Invoice"
    db_session.commit()

    assert client.delete(f"/api/v1/repairs/{r2.json()['id']}", headers=headers).status_code == 200
    still_verified = (
        db_session.query(PassportEvent)
        .filter(PassportEvent.id == ev.id)
        .first()
    )
    assert still_verified is not None and still_verified.is_verified is True
    assert (
        db_session.query(PassportEvent)
        .filter(PassportEvent.product_id == product_id, PassportEvent.title == "Repair Record Removed (Major)")
        .count()
        == 1
    )


def test_health_score_future_purchase_date_not_treated_as_new(client, db_session):
    from app.models.product import Product

    headers, _ = register_and_login(client, "p2.health@example.com")
    future_date = (date.today() + timedelta(days=45)).isoformat()
    prod = _create_product(
        client,
        headers,
        serial_number="BOSCH-P2-FUTURE",
        purchase_date=future_date,
    )
    prod_row = db_session.query(Product).filter(Product.id == prod["id"]).first()
    breakdown = compute_product_health(prod_row)
    age_factor = next(f for f in breakdown.factors if f.factor == "Product Age")
    assert age_factor.impact == 0
    assert "future" in age_factor.detail.lower()
    assert any("future" in s.lower() or "purchase date" in s.lower() for s in breakdown.suggestions)


def test_draft_claim_edit_recalculates_eligibility_and_preserves_sample_guard(client):
    headers, _ = register_and_login(client, "p2.claim@example.com")
    prod = _create_product(client, headers, serial_number="BOSCH-P2-CLAIM")

    # Initial benign manufacturing issue -> Potentially Eligible
    an = client.post(
        "/api/v1/claims/analyze",
        headers=headers,
        json={
            "product_id": prod["id"],
            "issue_summary": "Motor stops mid-cycle",
            "issue_description": "Appliance shuts off unexpectedly during normal wash cycle.",
        },
    ).json()
    created = client.post(
        "/api/v1/claims",
        headers=headers,
        json={
            "product_id": prod["id"],
            "issue_summary": "Motor stops mid-cycle",
            "issue_description": "Appliance shuts off unexpectedly during normal wash cycle.",
            "claim_email_draft": an["claim_email_draft"],
            "status": "Draft",
            "analysis_token": an["analysis_token"],
        },
    )
    assert created.status_code == 201
    claim_id = created.json()["id"]
    initial_elig = created.json()["preliminary_eligibility"]
    assert "Potentially Eligible" in initial_elig

    # Initial state without receipt -> Potentially Eligible — Missing Documentation
    assert "Missing Documentation" in initial_elig

    # Upload a genuine receipt document, then edit draft issue -> eligibility recalculated to Potentially Eligible (Preliminary)
    import io
    from pypdf import PdfWriter

    pdf_buf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(pdf_buf)
    up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("receipt_p2.pdf", pdf_buf.getvalue(), "application/pdf")},
    )
    assert up.status_code == 201

    patched = client.patch(
        f"/api/v1/claims/{claim_id}",
        headers=headers,
        json={
            "issue_summary": "Motor stops mid-cycle (updated)",
            "issue_description": "Appliance shuts off unexpectedly during normal wash cycle; receipt now attached.",
            "claim_email_draft": "Custom edited draft text retained.",
        },
    )
    assert patched.status_code == 200
    p_body = patched.json()
    assert p_body["claim_email_draft"] == "Custom edited draft text retained."
    assert p_body["preliminary_eligibility"] != initial_elig
    assert p_body["preliminary_eligibility"] == "Potentially Eligible (Preliminary)"

    # Sample product draft edit preserves Sample/Demo label and TESTING ONLY header
    sample_prod = _create_product(
        client,
        headers,
        serial_number="SAMPLE-P2-999",
        invoice_number="SAMPLE-INV-999",
        seller_name="Demo Appliances Store",
    )
    s_an = client.post(
        "/api/v1/claims/analyze",
        headers=headers,
        json={
            "product_id": sample_prod["id"],
            "issue_summary": "Compressor hum",
            "issue_description": "Testing sample draft update behavior.",
        },
    ).json()
    s_claim = client.post(
        "/api/v1/claims",
        headers=headers,
        json={
            "product_id": sample_prod["id"],
            "issue_summary": "Compressor hum",
            "issue_description": "Testing sample draft update behavior.",
            "claim_email_draft": s_an["claim_email_draft"],
            "status": "Draft",
            "analysis_token": s_an["analysis_token"],
        },
    ).json()
    s_patched = client.patch(
        f"/api/v1/claims/{s_claim['id']}",
        headers=headers,
        json={
            "issue_description": "Updated sample issue description for draft recalculation.",
            "claim_email_draft": "Attempted clean email without warning header.",
        },
    )
    assert s_patched.status_code == 200
    assert "Sample/Demo Record" in s_patched.json()["preliminary_eligibility"]
    assert "TESTING ONLY" in s_patched.json()["claim_email_draft"]


def test_admin_pagination_and_authorization(client, db_session):
    user_headers, _ = register_and_login(client, "p2.user@example.com")
    admin_headers, _ = create_admin_headers(client, db_session, email="p2.admin@example.com")

    for i in range(3):
        _create_product(
            client,
            user_headers,
            name=f"Appliance {i}",
            serial_number=f"BOSCH-P2-PAG-{i}",
        )

    # Non-admin denied
    assert client.get("/api/v1/admin/users?skip=0&limit=2", headers=user_headers).status_code == 403
    assert client.get("/api/v1/admin/products?skip=0&limit=2", headers=user_headers).status_code == 403
    assert client.get("/api/v1/admin/claims?skip=0&limit=2", headers=user_headers).status_code == 403

    # Admin pagination works cleanly
    p1 = client.get("/api/v1/admin/products?skip=0&limit=2", headers=admin_headers)
    p2 = client.get("/api/v1/admin/products?skip=2&limit=2", headers=admin_headers)
    assert p1.status_code == 200 and len(p1.json()) == 2
    assert p2.status_code == 200 and len(p2.json()) == 1
    assert {x["id"] for x in p1.json()}.isdisjoint({x["id"] for x in p2.json()})

    u1 = client.get("/api/v1/admin/users?skip=0&limit=1", headers=admin_headers)
    assert u1.status_code == 200 and len(u1.json()) == 1
