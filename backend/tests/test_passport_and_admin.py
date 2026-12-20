from datetime import date, timedelta
from tests.helpers import register_and_login, create_admin_headers


def test_passport_sharing_redaction_and_admin_rbac(client, db_session):
    user_headers, _ = register_and_login(client, "owner@example.com", full_name="Owner Name")
    admin_headers, _ = create_admin_headers(client, db_session)

    prod = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={
            "name": "Galaxy S24",
            "brand": "Samsung",
            "serial_number": "R58W9012345",
            "purchase_date": (date.today() - timedelta(days=50)).isoformat(),
            "purchase_price": 899.0,
            "seller_name": "Private Seller Corp",
            "invoice_number": "SECRET-INV-999",
        },
    ).json()
    product_id = prod["id"]

    # Non-admin cannot access admin endpoints
    assert client.get("/api/v1/admin/stats", headers=user_headers).status_code == 403
    assert client.get("/api/v1/admin/users", headers=user_headers).status_code == 403

    # Enable public passport share
    share_resp = client.post(
        f"/api/v1/passport/product/{product_id}/share",
        headers=user_headers,
        json={"share_enabled": True},
    )
    assert share_resp.status_code == 200
    share_json = share_resp.json()
    token = share_json["share_token"]
    assert share_json["public_path"] == f"/passport/{token}"

    # Public passport hides invoice_number, purchase_price, seller_name, document URLs, and masks serial
    pub = client.get(f"/api/v1/passport/public/{token}")
    assert pub.status_code == 200
    pub_json = pub.json()
    assert pub_json["product"]["masked_serial_number"].endswith("2345")
    assert "SECRET-INV-999" not in str(pub_json)
    assert "Private Seller Corp" not in str(pub_json)
    assert "download_url" not in str(pub_json)
    assert "owner@example.com" not in str(pub_json)

    # Disable share -> public endpoint returns 404
    client.post(
        f"/api/v1/passport/product/{product_id}/share",
        headers=user_headers,
        json={"share_enabled": False},
    )
    assert client.get(f"/api/v1/passport/public/{token}").status_code == 404

    # Admin can view stats and audit logs
    stats = client.get("/api/v1/admin/stats", headers=admin_headers)
    assert stats.status_code == 200
    assert stats.json()["total_products"] == 1

    logs = client.get("/api/v1/admin/audit-logs", headers=admin_headers)
    assert logs.status_code == 200
    assert len(logs.json()) > 0


def test_admin_passport_inspection_event_and_document_verification(client, db_session):
    import io
    from PIL import Image

    owner_headers, _ = register_and_login(client, "verowner@example.com", full_name="Ver Owner")
    other_headers, _ = register_and_login(client, "otherowner@example.com", full_name="Other Owner")
    admin_headers, _ = create_admin_headers(client, db_session, email="veradmin@example.com")

    # Create two products to test cross-product evidence validation
    p1 = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Pro Laptop",
            "brand": "Acme",
            "serial_number": "ACME-SN-001",
            "invoice_number": "INV-PRIVATE-001",
            "purchase_price": 1500.0,
            "seller_name": "Acme Direct",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 12},
        },
    ).json()
    p1_id = p1["id"]

    p2 = client.post(
        "/api/v1/products",
        headers=other_headers,
        json={"name": "Other Device", "brand": "OtherBrand", "serial_number": "OTH-SN-002"},
    ).json()
    p2_id = p2["id"]

    # Attach PNG documents to p1 and p2
    def upload_doc(hdrs, pid, fname):
        buf = io.BytesIO()
        Image.new("RGB", (80, 40), color="white").save(buf, format="PNG")
        buf.seek(0)
        resp = client.post(
            "/api/v1/documents/upload",
            headers=hdrs,
            data={"product_id": str(pid), "doc_type": "receipt"},
            files={"file": (fname, buf.read(), "image/png")},
        )
        assert resp.status_code == 201, resp.text
        return resp.json()["id"]

    doc1_id = upload_doc(owner_headers, p1_id, "acme_receipt.png")
    doc2_id = upload_doc(other_headers, p2_id, "other_receipt.png")

    # Non-admin must receive 403 on all new admin verification endpoints
    assert client.get(f"/api/v1/admin/products/{p1_id}/inspection", headers=owner_headers).status_code == 403
    assert (
        client.post(
            f"/api/v1/admin/documents/{doc1_id}/verify",
            headers=owner_headers,
            json={"reason": "Attempt self verify", "confirmed_genuine": True},
        ).status_code
        == 403
    )

    # Admin inspects p1 passport; verify no raw storage_key, storage_url, ocr_text, or owner email leaks
    insp = client.get(f"/api/v1/admin/products/{p1_id}/inspection", headers=admin_headers)
    assert insp.status_code == 200, insp.text
    insp_data = insp.json()
    assert insp_data["product"]["product_uid"] == p1["product_uid"]
    assert insp_data["verified_events_count"] == 0
    assert insp_data["verified_documents_count"] == 0
    assert len(insp_data["documents"]) == 1
    assert "ocr_text" not in insp_data["documents"][0]
    assert "storage_key" not in insp_data["documents"][0]
    assert "verowner@example.com" not in str(insp_data)

    events = insp_data["events"]
    assert len(events) >= 2
    target_event = next(e for e in events if e["event_type"] == "warranty")
    other_event = next(e for e in events if e["id"] != target_event["id"])

    # Verify document independently; MUST NOT auto-verify passport events or warranty
    assert (
        client.post(
            f"/api/v1/admin/documents/{doc1_id}/verify",
            headers=admin_headers,
            json={"reason": "Missing confirmation", "confirmed_genuine": False},
        ).status_code
        == 400
    )
    doc_verify = client.post(
        f"/api/v1/admin/documents/{doc1_id}/verify",
        headers=admin_headers,
        json={"reason": "Receipt legible and genuine", "confirmed_genuine": True},
    )
    assert doc_verify.status_code == 200
    assert doc_verify.json()["is_verified"] is True

    # Confirm duplicate verify fails with 400 and events are still unverified
    assert (
        client.post(
            f"/api/v1/admin/documents/{doc1_id}/verify",
            headers=admin_headers,
            json={"reason": "Duplicate verify", "confirmed_genuine": True},
        ).status_code
        == 400
    )
    insp_after_doc = client.get(f"/api/v1/admin/products/{p1_id}/inspection", headers=admin_headers).json()
    assert insp_after_doc["verified_documents_count"] == 1
    assert insp_after_doc["verified_events_count"] == 0
    assert insp_after_doc["product"]["warranty"]["is_verified"] is False

    # Cross-product evidence_document_id must be rejected with 400
    assert (
        client.post(
            f"/api/v1/admin/events/{target_event['id']}/verify",
            headers=admin_headers,
            json={
                "reason": "Cross product test",
                "confirmed_genuine": True,
                "evidence_document_id": doc2_id,
            },
        ).status_code
        == 400
    )

    # Verify target_event with valid same-product evidence_document_id
    ev_verify = client.post(
        f"/api/v1/admin/events/{target_event['id']}/verify",
        headers=admin_headers,
        json={
            "reason": "Confirmed manufacturer warranty from invoice",
            "verification_source": "Admin Verified — Official Invoice",
            "evidence_document_id": doc1_id,
            "confirmed_genuine": True,
        },
    )
    assert ev_verify.status_code == 200, ev_verify.text
    assert ev_verify.json()["is_verified"] is True
    assert ev_verify.json()["verification_source"] == "Admin Verified — Official Invoice"

    # Unrelated event remains unverified
    insp_after_ev = client.get(f"/api/v1/admin/products/{p1_id}/inspection", headers=admin_headers).json()
    assert insp_after_ev["verified_events_count"] == 1
    assert next(e for e in insp_after_ev["events"] if e["id"] == other_event["id"])["is_verified"] is False

    # Public passport reflects verified non-sensitive event while keeping private data hidden
    share_token = client.post(
        f"/api/v1/passport/product/{p1_id}/share",
        headers=owner_headers,
        json={"share_enabled": True},
    ).json()["share_token"]
    pub = client.get(f"/api/v1/passport/public/{share_token}").json()
    assert "INV-PRIVATE-001" not in str(pub)
    assert "download_url" not in str(pub)
    assert any(e["is_verified"] and e["verification_source"] == "Admin Verified — Official Invoice" for e in pub["events"])

    # Revoke event verification (requires non-empty reason)
    assert (
        client.post(
            f"/api/v1/admin/events/{target_event['id']}/revoke",
            headers=admin_headers,
            json={"reason": "   "},
        ).status_code
        == 422
    )
    ev_revoke = client.post(
        f"/api/v1/admin/events/{target_event['id']}/revoke",
        headers=admin_headers,
        json={"reason": "Need clearer serial number photo"},
    )
    assert ev_revoke.status_code == 200
    assert ev_revoke.json()["is_verified"] is False
    assert ev_revoke.json()["verification_source"] is None

    # Revoke document verification
    doc_revoke = client.post(
        f"/api/v1/admin/documents/{doc1_id}/revoke",
        headers=admin_headers,
        json={"reason": "Document requires re-upload"},
    )
    assert doc_revoke.status_code == 200
    assert doc_revoke.json()["is_verified"] is False

    # Confirm all four verification audit actions were recorded
    actions = {log["action"] for log in client.get("/api/v1/admin/audit-logs", headers=admin_headers).json()}
    assert {
        "ADMIN_DOCUMENT_VERIFIED",
        "ADMIN_DOCUMENT_REVOKED",
        "ADMIN_PASSPORT_EVENT_VERIFIED",
        "ADMIN_PASSPORT_EVENT_REVOKED",
    }.issubset(actions)


def test_sample_and_demo_verification_protection(client, db_session):
    import io
    from PIL import Image
    from app.core.security import hash_password
    from app.models.document import Document
    from app.models.passport_event import PassportEvent
    from app.models.product import Product
    from app.models.user import User

    user_headers, _ = register_and_login(client, "realuser@example.com", full_name="Real User")
    admin_headers, _ = create_admin_headers(client, db_session, email="guardadmin@example.com")

    def make_png_upload(hdrs, pid, filename):
        buf = io.BytesIO()
        Image.new("RGB", (60, 30), color="white").save(buf, format="PNG")
        buf.seek(0)
        r = client.post(
            "/api/v1/documents/upload",
            headers=hdrs,
            data={"product_id": str(pid), "doc_type": "receipt"},
            files={"file": (filename, buf.read(), "image/png")},
        )
        assert r.status_code == 201, r.text
        return r.json()["id"]

    def assert_all_four_blocked(pid, eid, did):
        insp = client.get(f"/api/v1/admin/products/{pid}/inspection", headers=admin_headers)
        assert insp.status_code == 200
        insp_data = insp.json()
        assert insp_data["is_sample_or_demo"] is True
        assert "ocr_text" not in str(insp_data)

        assert (
            client.post(
                f"/api/v1/admin/events/{eid}/verify",
                headers=admin_headers,
                json={"reason": "Direct verify attempt", "confirmed_genuine": True},
            ).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/v1/admin/events/{eid}/revoke",
                headers=admin_headers,
                json={"reason": "Direct revoke attempt"},
            ).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/v1/admin/documents/{did}/verify",
                headers=admin_headers,
                json={"reason": "Direct verify attempt", "confirmed_genuine": True},
            ).status_code
            == 400
        )
        assert (
            client.post(
                f"/api/v1/admin/documents/{did}/revoke",
                headers=admin_headers,
                json={"reason": "Direct revoke attempt"},
            ).status_code
            == 400
        )

    # 1. Sample serial number
    p_serial = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={"name": "Fridge", "brand": "Samsung", "serial_number": "SAMPLE-SN-014"},
    ).json()
    d_serial = make_png_upload(user_headers, p_serial["id"], "receipt_a.png")
    e_serial = client.get(f"/api/v1/admin/products/{p_serial['id']}/inspection", headers=admin_headers).json()["events"][0]["id"]
    assert_all_four_blocked(p_serial["id"], e_serial, d_serial)

    # 2. Sample invoice number
    p_inv = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={"name": "Washer", "brand": "LG", "invoice_number": "SAMPLE-INV-2026-014"},
    ).json()
    d_inv = make_png_upload(user_headers, p_inv["id"], "receipt_b.png")
    e_inv = client.get(f"/api/v1/admin/products/{p_inv['id']}/inspection", headers=admin_headers).json()["events"][0]["id"]
    assert_all_four_blocked(p_inv["id"], e_inv, d_inv)

    # 3. Demo seller
    p_seller = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={"name": "TV", "brand": "Sony", "seller_name": "Demo Home Appliances"},
    ).json()
    d_seller = make_png_upload(user_headers, p_seller["id"], "receipt_c.png")
    e_seller = client.get(f"/api/v1/admin/products/{p_seller['id']}/inspection", headers=admin_headers).json()["events"][0]["id"]
    assert_all_four_blocked(p_seller["id"], e_seller, d_seller)

    # 4. Sample filename
    p_fname = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={"name": "Laptop", "brand": "Dell", "serial_number": "DL-REAL-100"},
    ).json()
    d_fname = make_png_upload(user_headers, p_fname["id"], "prodexa_sample_invoice.png")
    e_fname = client.get(f"/api/v1/admin/products/{p_fname['id']}/inspection", headers=admin_headers).json()["events"][0]["id"]
    assert_all_four_blocked(p_fname["id"], e_fname, d_fname)

    # 5. Renamed file whose OCR text contains fictional/test-only disclaimers
    p_ocr = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={"name": "Speaker", "brand": "Bose", "serial_number": "BS-REAL-200"},
    ).json()
    d_ocr = make_png_upload(user_headers, p_ocr["id"], "renamed_invoice.png")
    doc_row = db_session.query(Document).filter(Document.id == d_ocr).first()
    doc_row.ocr_text = "TESTING COPY NOT FOR CLAIMS — SAMPLE DOCUMENT NOT VALID AS PROOF OF PURCHASE"
    db_session.commit()
    e_ocr = client.get(f"/api/v1/admin/products/{p_ocr['id']}/inspection", headers=admin_headers).json()["events"][0]["id"]
    assert_all_four_blocked(p_ocr["id"], e_ocr, d_ocr)

    # 6. Demo owner (is_demo=True)
    demo_owner = User(
        email="demoowner@example.com",
        full_name="Demo Owner",
        hashed_password=hash_password("DemoPass@1234"),
        role="user",
        is_active=True,
        is_demo=True,
    )
    db_session.add(demo_owner)
    db_session.commit()
    demo_login = client.post(
        "/api/v1/auth/login",
        json={"email": "demoowner@example.com", "password": "DemoPass@1234"},
    ).json()
    demo_hdr = {"Authorization": f"Bearer {demo_login['access_token']}"}
    p_demo = client.post(
        "/api/v1/products",
        headers=demo_hdr,
        json={"name": "Monitor", "brand": "Asus", "serial_number": "AS-12345"},
    ).json()
    d_demo = make_png_upload(demo_hdr, p_demo["id"], "clean_receipt.png")
    e_demo = client.get(f"/api/v1/admin/products/{p_demo['id']}/inspection", headers=admin_headers).json()["events"][0]["id"]
    assert_all_four_blocked(p_demo["id"], e_demo, d_demo)

    # 7. Genuine non-demo product still verifies & revokes normally,
    #    and cannot use an evidence document belonging to a sample/demo product
    p_real = client.post(
        "/api/v1/products",
        headers=user_headers,
        json={
            "name": "Air Purifier",
            "brand": "Dyson",
            "serial_number": "DY-GEN-998877",
            "invoice_number": "INV-REAL-5544",
            "seller_name": "Official Dyson Store",
        },
    ).json()
    d_real = make_png_upload(user_headers, p_real["id"], "dyson_tax_invoice.png")
    real_insp = client.get(f"/api/v1/admin/products/{p_real['id']}/inspection", headers=admin_headers).json()
    assert real_insp["is_sample_or_demo"] is False
    real_event_id = real_insp["events"][0]["id"]

    # Attempt to use sample product's document as evidence on genuine product -> 400
    assert (
        client.post(
            f"/api/v1/admin/events/{real_event_id}/verify",
            headers=admin_headers,
            json={
                "reason": "Sample evidence cross-link test",
                "evidence_document_id": d_serial,
                "confirmed_genuine": True,
            },
        ).status_code
        == 400
    )

    assert (
        client.post(
            f"/api/v1/admin/documents/{d_real}/verify",
            headers=admin_headers,
            json={"reason": "Genuine Dyson tax invoice reviewed", "confirmed_genuine": True},
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/admin/events/{real_event_id}/verify",
            headers=admin_headers,
            json={
                "reason": "Confirmed genuine purchase event",
                "evidence_document_id": d_real,
                "confirmed_genuine": True,
            },
        ).status_code
        == 200
    )
    assert (
        client.post(
            f"/api/v1/admin/events/{real_event_id}/revoke",
            headers=admin_headers,
            json={"reason": "Routine test revocation"},
        ).status_code
        == 200
    )


def test_two_step_ownership_transfer_security_and_privacy(client, db_session):
    from concurrent.futures import ThreadPoolExecutor
    from datetime import date, timedelta
    from app.models.user import User
    from tests.helpers import create_admin_headers, register_and_login

    owner_headers, owner_user = register_and_login(
        client, "owner.xfer@example.com", "StrongPass@123", "Alice Owner"
    )
    recipient_headers, recipient_user = register_and_login(
        client, "recipient.xfer@example.com", "StrongPass@123", "Bob Recipient"
    )
    other_headers, _ = register_and_login(
        client, "outsider.xfer@example.com", "StrongPass@123", "Charlie Outsider"
    )
    admin_headers, _ = create_admin_headers(client, db_session, email="admin.xfer@example.com")

    # Inactive account for validation test
    _, inactive_user = register_and_login(
        client, "inactive.xfer@example.com", "StrongPass@123", "Inactive User"
    )
    inactive_row = db_session.query(User).filter(User.id == inactive_user["id"]).first()
    inactive_row.is_active = False
    db_session.commit()

    # Owner registers a genuine product with warranty, document, repair, maintenance, and draft claim
    prod_resp = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Bosch Front Load Washer",
            "brand": "Bosch",
            "category": "Appliance",
            "model_number": "WAJ2846WIN",
            "serial_number": "BOSCH-REAL-9910",
            "purchase_date": (date.today() - timedelta(days=120)).isoformat(),
            "purchase_price": 42990.0,
            "currency": "INR",
            "seller_name": "Bosch Exclusive Store",
            "invoice_number": "INV-BOSCH-9910",
            "warranty": {
                "warranty_type": "Manufacturer",
                "provider": "Bosch India",
                "duration_months": 24,
                "start_date": (date.today() - timedelta(days=120)).isoformat(),
                "end_date": (date.today() + timedelta(days=610)).isoformat(),
                "coverage_terms": "Standard manufacturer warranty.",
            },
        },
    )
    assert prod_resp.status_code == 201, prod_resp.text
    prod = prod_resp.json()
    product_id = prod["id"]
    product_uid = prod["product_uid"]

    # Attach document, maintenance, repair, draft claim, and enable public share
    import io
    from pypdf import PdfWriter

    pdf_buf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(pdf_buf)

    doc_resp = client.post(
        "/api/v1/documents/upload",
        headers=owner_headers,
        data={"product_id": str(product_id), "doc_type": "receipt"},
        files={"file": ("bosch_receipt.pdf", pdf_buf.getvalue(), "application/pdf")},
    )
    assert doc_resp.status_code == 201, doc_resp.text
    doc_id = doc_resp.json()["id"]

    maint_resp = client.post(
        f"/api/v1/maintenance/product/{product_id}",
        headers=owner_headers,
        json={
            "title": "Drum Descaling Service",
            "maintenance_type": "Preventive",
            "performed_at": (date.today() - timedelta(days=30)).isoformat(),
            "cost": 650.0,
        },
    )
    assert maint_resp.status_code == 201, maint_resp.text
    maint_id = maint_resp.json()["id"]

    repair_resp = client.post(
        f"/api/v1/repairs/product/{product_id}",
        headers=owner_headers,
        json={
            "issue_description": "Inlet valve filter cleaning",
            "repair_action": "Cleaned and replaced gasket",
            "repair_date": (date.today() - timedelta(days=15)).isoformat(),
            "cost": 900.0,
            "severity": "Minor",
        },
    )
    assert repair_resp.status_code == 201, repair_resp.text
    repair_id = repair_resp.json()["id"]

    analyze_resp = client.post(
        "/api/v1/claims/analyze",
        headers=owner_headers,
        json={
            "product_id": product_id,
            "issue_summary": "Spin cycle vibration",
            "issue_description": "Loud vibration during 1200rpm spin cycle on cotton wash.",
        },
    )
    assert analyze_resp.status_code == 200, analyze_resp.text
    claim_resp = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": product_id,
            "issue_summary": "Spin cycle vibration",
            "issue_description": "Loud vibration during 1200rpm spin cycle on cotton wash.",
            "claim_email_draft": analyze_resp.json()["claim_email_draft"],
            "status": "Draft",
            "analysis_token": analyze_resp.json()["analysis_token"],
        },
    )
    assert claim_resp.status_code == 201, claim_resp.text
    claim_id = claim_resp.json()["id"]

    share_resp = client.post(
        f"/api/v1/passport/product/{product_id}/share",
        headers=owner_headers,
        json={"share_enabled": True},
    )
    assert share_resp.status_code == 200, share_resp.text
    old_share_token = share_resp.json()["share_token"]
    assert client.get(f"/api/v1/passport/public/{old_share_token}").status_code == 200

    # 1. Unauthorized initiation blocked (even admin who does not own product)
    for bad_headers in (outsider_headers := other_headers, recipient_headers, admin_headers):
        unauth = client.post(
            f"/api/v1/passport/product/{product_id}/transfer",
            headers=bad_headers,
            json={"to_owner_email": recipient_user["email"]},
        )
        assert unauth.status_code == 403

    # 2. Invalid recipients & self-transfer rejected
    assert (
        client.post(
            f"/api/v1/passport/product/{product_id}/transfer",
            headers=owner_headers,
            json={"to_owner_email": "nobody.exists@example.com"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/passport/product/{product_id}/transfer",
            headers=owner_headers,
            json={"to_owner_email": "inactive.xfer@example.com"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            f"/api/v1/passport/product/{product_id}/transfer",
            headers=owner_headers,
            json={"to_owner_email": owner_user["email"]},
        ).status_code
        == 400
    )

    # 3. Valid transfer initiation creates Pending request without changing ownership
    init_resp = client.post(
        f"/api/v1/passport/product/{product_id}/transfer",
        headers=owner_headers,
        json={
            "to_owner_email": recipient_user["email"],
            "transfer_notes": "Sold via verified handoff",
        },
    )
    assert init_resp.status_code == 201, init_resp.text
    xfer = init_resp.json()
    assert xfer["status"] == "Pending"
    assert xfer["is_verified"] is False
    assert xfer["accepted_at"] is None
    assert xfer["from_user_id"] == owner_user["id"]
    assert xfer["to_user_id"] == recipient_user["id"]
    transfer_id = xfer["id"]

    # Duplicate pending transfer rejected
    dup_resp = client.post(
        f"/api/v1/passport/product/{product_id}/transfer",
        headers=owner_headers,
        json={"to_owner_email": recipient_user["email"]},
    )
    assert dup_resp.status_code == 409

    # Product still belongs to original owner while Pending; public transfers_count stays 0
    assert client.get("/api/v1/products", headers=recipient_headers).json() == []
    assert client.get(f"/api/v1/products/{product_id}", headers=owner_headers).status_code == 200
    pub_before = client.get(f"/api/v1/passport/public/{old_share_token}").json()
    assert pub_before["transfers_count"] == 0

    # 4. Recipient sees pending transfer with privacy protection (no seller email, serial, invoice, or price)
    pend_recip = client.get("/api/v1/passport/transfers/pending", headers=recipient_headers)
    assert pend_recip.status_code == 200
    pend_list = pend_recip.json()
    assert len(pend_list) == 1
    p_item = pend_list[0]
    assert p_item["id"] == transfer_id
    assert p_item["product_uid"] == product_uid
    assert p_item["from_owner_name"] == "Alice Owner"
    assert "from_owner_email" not in p_item
    assert owner_user["email"] not in str(p_item)
    assert "BOSCH-REAL-9910" not in str(p_item)
    assert "INV-BOSCH-9910" not in str(p_item)

    # Outsider and original owner cannot view or act on recipient's pending queue
    assert client.get("/api/v1/passport/transfers/pending", headers=outsider_headers).json() == []
    assert client.post(f"/api/v1/passport/transfers/{transfer_id}/accept", headers=outsider_headers).status_code == 403
    assert client.post(f"/api/v1/passport/transfers/{transfer_id}/accept", headers=owner_headers).status_code == 403
    assert client.post(f"/api/v1/passport/transfers/{transfer_id}/reject", headers=outsider_headers).status_code == 403

    # 5. Concurrent acceptance test: two simultaneous accept calls -> one 200, one 409
    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(
            client.post, f"/api/v1/passport/transfers/{transfer_id}/accept", headers=recipient_headers
        )
        f2 = pool.submit(
            client.post, f"/api/v1/passport/transfers/{transfer_id}/accept", headers=recipient_headers
        )
        r1, r2 = f1.result(), f2.result()
    assert sorted([r1.status_code, r2.status_code]) == [200, 409], (r1.status_code, r2.status_code)
    accepted_data = r1.json() if r1.status_code == 200 else r2.json()
    assert accepted_data["status"] == "Accepted"
    assert accepted_data["accepted_at"] is not None

    # Subsequent duplicate acceptance or cancel also rejected
    assert client.post(f"/api/v1/passport/transfers/{transfer_id}/accept", headers=recipient_headers).status_code == 409
    assert client.post(f"/api/v1/passport/transfers/{transfer_id}/cancel", headers=owner_headers).status_code == 403

    # 6. Previous owner loses access across all owner-only product/linked APIs
    assert client.get(f"/api/v1/products/{product_id}", headers=owner_headers).status_code == 403
    assert client.get(f"/api/v1/passport/product/{product_id}", headers=owner_headers).status_code == 403
    assert client.get(f"/api/v1/documents/{doc_id}/download", headers=owner_headers).status_code == 403
    assert client.delete(f"/api/v1/documents/{doc_id}", headers=owner_headers).status_code == 403
    assert client.delete(f"/api/v1/repairs/{repair_id}", headers=owner_headers).status_code == 403
    assert client.delete(f"/api/v1/maintenance/{maint_id}", headers=owner_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/claims/analyze",
            headers=owner_headers,
            json={
                "product_id": product_id,
                "issue_summary": "Post transfer check",
                "issue_description": "Attempt to analyze after transferring product away.",
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/advisor/repair-vs-replace",
            headers=owner_headers,
            json={
                "product_id": product_id,
                "repair_estimate": 1500,
                "replacement_price": 40000,
            },
        ).status_code
        == 403
    )

    # Old public share link disabled automatically on transfer
    assert client.get(f"/api/v1/passport/public/{old_share_token}").status_code == 404

    # Previous owner's pre-existing claim remains private to previous owner (recipient gets 403)
    assert client.get(f"/api/v1/claims/{claim_id}", headers=recipient_headers).status_code == 403
    assert client.get(f"/api/v1/claims/{claim_id}", headers=owner_headers).status_code == 200

    # 7. Recipient owns product & intact linked records (UID, warranty, docs, repairs, maintenance, timeline)
    rec_prod = client.get(f"/api/v1/products/{product_id}", headers=recipient_headers)
    assert rec_prod.status_code == 200
    assert rec_prod.json()["product_uid"] == product_uid
    assert rec_prod.json()["warranty"]["provider"] == "Bosch India"
    assert client.get(f"/api/v1/documents/{doc_id}/download", headers=recipient_headers).status_code == 200

    assert len(client.get(f"/api/v1/repairs/product/{product_id}", headers=recipient_headers).json()) == 1
    assert len(client.get(f"/api/v1/maintenance/product/{product_id}", headers=recipient_headers).json()) == 1
    assert len(client.get(f"/api/v1/documents/product/{product_id}", headers=recipient_headers).json()) == 1

    rec_passport = client.get(f"/api/v1/passport/product/{product_id}", headers=recipient_headers).json()
    assert len(rec_passport["transfers"]) == 1
    assert rec_passport["transfers"][0]["status"] == "Accepted"
    assert any(ev["event_type"] == "ownership_transfer" for ev in rec_passport["events"])

    # If recipient later transfers to Outsider, previous owner's recipient email is redacted for Outsider
    t2 = client.post(
        f"/api/v1/passport/product/{product_id}/transfer",
        headers=recipient_headers,
        json={"to_owner_email": "outsider.xfer@example.com"},
    )
    assert t2.status_code == 201
    assert (
        client.post(
            f"/api/v1/passport/transfers/{t2.json()['id']}/accept",
            headers=outsider_headers,
        ).status_code
        == 200
    )
    outsider_passport = client.get(
        f"/api/v1/passport/product/{product_id}", headers=outsider_headers
    ).json()
    first_xfer_for_outsider = next(
        x for x in outsider_passport["transfers"] if x["id"] == transfer_id
    )
    assert first_xfer_for_outsider["to_owner_email"] is None


def test_two_step_ownership_transfer_reject_cancel_and_sample_guard(client, db_session):
    from datetime import date, timedelta
    from app.models.user import User
    from tests.helpers import create_admin_headers, register_and_login

    owner_headers, owner_user = register_and_login(
        client, "sender.rc@example.com", "StrongPass@123", "Sender User"
    )
    recip_headers, recip_user = register_and_login(
        client, "recip.rc@example.com", "StrongPass@123", "Recip User"
    )
    demo_headers, demo_user = register_and_login(
        client, "demo.rc@example.com", "StrongPass@123", "Demo User"
    )
    admin_headers, _ = create_admin_headers(client, db_session, email="admin.rc@example.com")

    # Mark demo_user as is_demo=True
    demo_row = db_session.query(User).filter(User.id == demo_user["id"]).first()
    demo_row.is_demo = True
    db_session.commit()

    # Standard product for Reject and Cancel flow
    prod_resp = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "LG Purifier",
            "brand": "LG",
            "serial_number": "LG-REAL-7788",
            "purchase_date": date.today().isoformat(),
        },
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.json()["id"]

    # Initiate -> Recipient Rejects
    t_rej = client.post(
        f"/api/v1/passport/product/{product_id}/transfer",
        headers=owner_headers,
        json={"to_owner_email": recip_user["email"]},
    ).json()
    rej_resp = client.post(
        f"/api/v1/passport/transfers/{t_rej['id']}/reject",
        headers=recip_headers,
    )
    assert rej_resp.status_code == 200
    assert rej_resp.json()["status"] == "Rejected"
    assert client.get(f"/api/v1/products/{product_id}", headers=owner_headers).status_code == 200
    assert client.get(f"/api/v1/products/{product_id}", headers=recip_headers).status_code == 403

    # Subsequent initiate after rejection succeeds -> Owner Cancels
    t_can = client.post(
        f"/api/v1/passport/product/{product_id}/transfer",
        headers=owner_headers,
        json={"to_owner_email": recip_user["email"]},
    )
    assert t_can.status_code == 201
    t_can_id = t_can.json()["id"]

    # Recipient cannot cancel owner's pending request
    assert (
        client.post(
            f"/api/v1/passport/transfers/{t_can_id}/cancel",
            headers=recip_headers,
        ).status_code
        == 403
    )

    can_resp = client.post(
        f"/api/v1/passport/transfers/{t_can_id}/cancel",
        headers=owner_headers,
    )
    assert can_resp.status_code == 200
    assert can_resp.json()["status"] == "Cancelled"
    assert client.get("/api/v1/passport/transfers/pending", headers=recip_headers).json() == []
    assert client.get(f"/api/v1/products/{product_id}", headers=owner_headers).status_code == 200
    assert client.get(f"/api/v1/products/{product_id}", headers=recip_headers).status_code == 403

    # Demo user cannot transfer product to a non-demo user
    demo_prod = client.post(
        "/api/v1/products",
        headers=demo_headers,
        json={"name": "Demo Fridge", "brand": "Samsung", "serial_number": "DEMO-FRIDGE-1"},
    ).json()
    assert (
        client.post(
            f"/api/v1/passport/product/{demo_prod['id']}/transfer",
            headers=demo_headers,
            json={"to_owner_email": recip_user["email"]},
        ).status_code
        == 400
    )

    # Sample product (owned by normal user) retains sample/demo restrictions after transfer
    sample_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Sample Fridge",
            "brand": "Samsung",
            "serial_number": "SAMPLE-SN-TRANSFER-01",
            "invoice_number": "SAMPLE-INV-TRANSFER-01",
            "seller_name": "Demo Appliance Store",
            "purchase_date": date.today().isoformat(),
            "warranty": {
                "warranty_type": "Manufacturer",
                "duration_months": 12,
                "start_date": date.today().isoformat(),
                "end_date": (date.today() + timedelta(days=365)).isoformat(),
            },
        },
    ).json()
    t_sample = client.post(
        f"/api/v1/passport/product/{sample_prod['id']}/transfer",
        headers=owner_headers,
        json={"to_owner_email": recip_user["email"]},
    )
    assert t_sample.status_code == 201
    assert (
        client.post(
            f"/api/v1/passport/transfers/{t_sample.json()['id']}/accept",
            headers=recip_headers,
        ).status_code
        == 200
    )

    insp = client.get(
        f"/api/v1/admin/products/{sample_prod['id']}/inspection",
        headers=admin_headers,
    )
    assert insp.status_code == 200
    assert insp.json()["is_sample_or_demo"] is True

    # Transferred sample product still cannot have its claim submitted as genuine
    sample_analyze = client.post(
        "/api/v1/claims/analyze",
        headers=recip_headers,
        json={
            "product_id": sample_prod["id"],
            "issue_summary": "Cooling coil noise",
            "issue_description": "Testing sample restriction after ownership transfer.",
        },
    )
    assert sample_analyze.status_code == 200
    assert "Sample/Demo Record" in sample_analyze.json()["preliminary_eligibility"]
    sample_claim_submit = client.post(
        "/api/v1/claims",
        headers=recip_headers,
        json={
            "product_id": sample_prod["id"],
            "issue_summary": "Cooling coil noise",
            "issue_description": "Testing sample restriction after ownership transfer.",
            "claim_email_draft": sample_analyze.json()["claim_email_draft"],
            "status": "Submitted",
            "analysis_token": sample_analyze.json()["analysis_token"],
        },
    )
    assert sample_claim_submit.status_code == 400
    sample_event_id = insp.json()["events"][0]["id"]
    assert (
        client.post(
            f"/api/v1/admin/events/{sample_event_id}/verify",
            headers=admin_headers,
            json={"reason": "Attempt sample verify", "confirmed_genuine": True},
        ).status_code
        == 400
    )

