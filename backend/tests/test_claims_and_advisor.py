from datetime import date, timedelta
from app.core.security import create_claim_analysis_token
from app.models.document import Document
from app.models.user import User
from app.services.claim_assistant_service import (
    DEMO_EMAIL_LABEL,
    SAMPLE_DEMO_ELIGIBILITY,
)
from tests.helpers import register_and_login, create_admin_headers


def test_claim_workflow_and_repair_resale_advisors(client):
    headers, _ = register_and_login(client, "claimuser@example.com")

    prod_resp = client.post(
        "/api/v1/products",
        headers=headers,
        json={
            "name": "OLED TV 55",
            "brand": "LG",
            "serial_number": "LG55SN9988",
            "category": "Electronics",
            "purchase_date": (date.today() - timedelta(days=200)).isoformat(),
            "purchase_price": 1200.0,
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 24},
        },
    )
    assert prod_resp.status_code == 201
    product_id = prod_resp.json()["id"]

    # Preliminary claim analysis
    analyze = client.post(
        "/api/v1/claims/analyze",
        headers=headers,
        json={
            "product_id": product_id,
            "issue_summary": "Vertical green line on display",
            "issue_description": "A vertical line appeared on the left side of the panel without impact damage.",
        },
    )
    assert analyze.status_code == 200
    a_data = analyze.json()
    assert "Preliminary" in a_data["disclaimer"]
    assert "Subject:" in a_data["claim_email_draft"]
    assert a_data.get("analysis_token")

    # Save claim & transition status
    create_claim = client.post(
        "/api/v1/claims",
        headers=headers,
        json={
            "product_id": product_id,
            "issue_summary": "Vertical green line on display",
            "issue_description": "A vertical line appeared on the left side of the panel without impact damage.",
            "analysis_token": a_data["analysis_token"],
            "status": "Draft",
        },
    )
    assert create_claim.status_code == 201
    claim_id = create_claim.json()["id"]

    # Edit draft fields without automatically changing Draft status
    edit_draft = client.patch(
        f"/api/v1/claims/{claim_id}",
        headers=headers,
        json={
            "issue_summary": "Vertical green line on OLED panel",
            "issue_description": "A persistent vertical green line appeared on the left side after normal use.",
            "claim_email_draft": "Subject: Updated Draft\n\nPlease review my warranty request.",
        },
    )
    assert edit_draft.status_code == 200
    assert edit_draft.json()["status"] == "Draft"
    assert edit_draft.json()["issue_summary"] == "Vertical green line on OLED panel"
    assert "Updated Draft" in edit_draft.json()["claim_email_draft"]

    persisted = client.get("/api/v1/claims", headers=headers).json()
    assert persisted[0]["issue_summary"] == "Vertical green line on OLED panel"
    assert persisted[0]["status"] == "Draft"

    submit_claim = client.patch(
        f"/api/v1/claims/{claim_id}",
        headers=headers,
        json={"status": "Submitted"},
    )
    assert submit_claim.status_code == 200
    assert submit_claim.json()["status"] == "Submitted"
    assert submit_claim.json()["submitted_at"] is not None

    # Repair vs Replace advisor
    advisor = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=headers,
        json={
            "product_id": product_id,
            "repair_estimate": 800.0,
            "replacement_price": 1100.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
        },
    )
    assert advisor.status_code == 200
    assert advisor.json()["recommendation"] == "Replace"

    # Resale estimator
    resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=headers,
        json={"product_id": product_id, "user_condition": "Good"},
    )
    assert resale.status_code == 200
    assert resale.json()["sufficient_data"] is True
    assert resale.json()["indicative_midpoint"] > 0

    # Recall check without configured source must report unavailable
    recalls = client.get("/api/v1/alerts/recalls", headers=headers)
    assert recalls.status_code == 200
    assert recalls.json()["configured"] is False
    assert recalls.json()["status"] == "unavailable"


def test_claim_status_history_audit_and_passport_events(client, db_session):
    owner_headers, _ = register_and_login(client, "historyowner@example.com", full_name="History Owner")
    other_headers, _ = register_and_login(client, "otherclaim@example.com", full_name="Other User")
    admin_headers, _ = create_admin_headers(client, db_session, email="claimmod@example.com")

    prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Pro Monitor",
            "brand": "Dell",
            "serial_number": "DL-MON-101",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 24},
        },
    ).json()
    pid = prod["id"]

    analyze_resp = client.post(
        "/api/v1/claims/analyze",
        headers=owner_headers,
        json={
            "product_id": pid,
            "issue_summary": "Backlight bleed on corner",
            "issue_description": "Noticeable backlight bleed visible on dark backgrounds in upper left.",
        },
    )
    assert analyze_resp.status_code == 200
    analysis_token = analyze_resp.json()["analysis_token"]

    created = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": pid,
            "issue_summary": "Backlight bleed on corner",
            "issue_description": "Noticeable backlight bleed visible on dark backgrounds in upper left.",
            "analysis_token": analysis_token,
            "status": "Draft",
        },
    )
    assert created.status_code == 201
    claim = created.json()
    cid = claim["id"]
    cnum = claim["claim_number"]

    # Initial Draft history entry exists
    hist_initial = client.get(f"/api/v1/claims/{cid}/history", headers=owner_headers)
    assert hist_initial.status_code == 200
    assert len(hist_initial.json()) == 1
    assert hist_initial.json()[0]["previous_status"] is None
    assert hist_initial.json()[0]["new_status"] == "Draft"

    # Other user cannot read history
    assert client.get(f"/api/v1/claims/{cid}/history", headers=other_headers).status_code == 403

    # Unchanged status update (Draft -> Draft) must NOT create duplicate history or passport event
    same_status = client.patch(
        f"/api/v1/claims/{cid}",
        headers=owner_headers,
        json={"status": "Draft", "issue_summary": "Backlight bleed on top-left corner"},
    )
    assert same_status.status_code == 200
    assert len(client.get(f"/api/v1/claims/{cid}/history", headers=owner_headers).json()) == 1
    passport_before = client.get(f"/api/v1/passport/product/{pid}", headers=owner_headers).json()
    claim_events_before = [e for e in passport_before["events"] if e["event_type"] == "claim"]
    assert len(claim_events_before) == 1

    # Transition Draft -> Submitted -> Resolved -> Under Review
    assert (
        client.patch(
            f"/api/v1/claims/{cid}",
            headers=owner_headers,
            json={"status": "Submitted", "notes": "Sent proof of purchase"},
        ).status_code
        == 200
    )
    res_resp = client.patch(
        f"/api/v1/claims/{cid}",
        headers=owner_headers,
        json={"status": "Resolved", "notes": "Panel replaced"},
    )
    assert res_resp.status_code == 200
    assert res_resp.json()["resolved_at"] is not None

    reopen_resp = client.patch(
        f"/api/v1/claims/{cid}",
        headers=owner_headers,
        json={"status": "Under Review", "notes": "Follow-up calibration check"},
    )
    assert reopen_resp.status_code == 200
    assert reopen_resp.json()["resolved_at"] is None

    # Admin moderation status transition Approved
    mod_resp = client.patch(
        f"/api/v1/admin/claims/{cid}",
        headers=admin_headers,
        json={"status": "Approved", "admin_notes": "Approved after review"},
    )
    assert mod_resp.status_code == 200

    # Verify chronological status history (5 entries: None->Draft, Draft->Submitted, Submitted->Resolved, Resolved->Under Review, Under Review->Approved)
    hist_final = client.get(f"/api/v1/claims/{cid}/history", headers=owner_headers).json()
    assert [(h["previous_status"], h["new_status"]) for h in hist_final] == [
        (None, "Draft"),
        ("Draft", "Submitted"),
        ("Submitted", "Resolved"),
        ("Resolved", "Under Review"),
        ("Under Review", "Approved"),
    ]

    # Verify PassportEvents recorded transitions and stayed unverified
    passport_after = client.get(f"/api/v1/passport/product/{pid}", headers=owner_headers).json()
    claim_events_after = [e for e in passport_after["events"] if e["event_type"] == "claim"]
    assert len(claim_events_after) == 5
    assert all(e["is_verified"] is False for e in claim_events_after)
    assert any(cnum in e["title"] and "Approved" in e["title"] for e in claim_events_after)

    # Verify AuditLogs contain CLAIM_CREATED, CLAIM_STATUS_UPDATED (with old/new status), and ADMIN_CLAIM_MODERATED
    logs = client.get("/api/v1/admin/audit-logs", headers=admin_headers).json()
    claim_logs = [l for l in logs if l["resource_type"] == "warranty_claim" and l["resource_id"] == str(cid)]
    actions = {l["action"] for l in claim_logs}
    assert {"CLAIM_CREATED", "CLAIM_STATUS_UPDATED", "ADMIN_CLAIM_MODERATED"}.issubset(actions)
    status_log = next(l for l in claim_logs if l["action"] == "CLAIM_STATUS_UPDATED")
    assert status_log["metadata_json"]["claim_number"] == cnum
    assert "old_status" in status_log["metadata_json"] and "new_status" in status_log["metadata_json"]


def test_claim_analysis_token_binding_security(client):
    owner_headers, owner_user = register_and_login(client, "bindingowner@example.com", full_name="Binding Owner")
    other_headers, _ = register_and_login(client, "bindingother@example.com", full_name="Binding Other")

    prod_a = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Galaxy Phone A",
            "brand": "Samsung",
            "serial_number": "SN-PROD-A-001",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 12},
        },
    ).json()
    prod_b = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "MacBook Pro B",
            "brand": "Apple",
            "serial_number": "SN-PROD-B-002",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 12},
        },
    ).json()
    other_prod = client.post(
        "/api/v1/products",
        headers=other_headers,
        json={
            "name": "Other Headphones",
            "brand": "Sony",
            "serial_number": "SN-OTHER-003",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 12},
        },
    ).json()

    issue_summary = "Screen flickering intermittently"
    issue_description = "Display flickers every few minutes when brightness is below 50 percent."

    analyze_a = client.post(
        "/api/v1/claims/analyze",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
        },
    )
    assert analyze_a.status_code == 200
    a_payload = analyze_a.json()
    token_a = a_payload["analysis_token"]
    draft_a = a_payload["claim_email_draft"]
    assert token_a

    # 1. Product A token + Product B product ID -> rejected
    mismatch_prod = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_b["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "analysis_token": token_a,
            "status": "Draft",
        },
    )
    assert mismatch_prod.status_code == 400

    # 2. Product A token + altered issue summary -> rejected
    altered_summary = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": "Completely different issue summary",
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "analysis_token": token_a,
            "status": "Draft",
        },
    )
    assert altered_summary.status_code == 400

    # 3. Product A token + altered issue description -> rejected
    altered_desc = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": "Altered description that was never analyzed for Product A.",
            "claim_email_draft": draft_a,
            "analysis_token": token_a,
            "status": "Draft",
        },
    )
    assert altered_desc.status_code == 400

    # 4. Missing token -> rejected (422)
    missing_token = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "status": "Draft",
        },
    )
    assert missing_token.status_code == 422

    # 5. Expired token -> rejected
    expired_token = create_claim_analysis_token(
        user_id=owner_user["id"],
        product_id=prod_a["id"],
        issue_summary=issue_summary,
        issue_description=issue_description,
        expires_minutes=-1,
    )
    expired_resp = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "analysis_token": expired_token,
            "status": "Draft",
        },
    )
    assert expired_resp.status_code == 400

    # 6. Invalid/tampered token -> rejected
    tampered_token = token_a[:-4] + ("abcd" if token_a[-4:] != "abcd" else "wxyz")
    tampered_resp = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "analysis_token": tampered_token,
            "status": "Draft",
        },
    )
    assert tampered_resp.status_code == 400

    # 7. Cross-user token reuse -> rejected (even on other user's own product if token was forged/copied)
    cross_user_own_prod = client.post(
        "/api/v1/claims",
        headers=other_headers,
        json={
            "product_id": other_prod["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "analysis_token": token_a,
            "status": "Draft",
        },
    )
    assert cross_user_own_prod.status_code == 400

    # 8. Product ownership validation still rejects non-owner with 403
    ownership_analyze = client.post(
        "/api/v1/claims/analyze",
        headers=other_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
        },
    )
    assert ownership_analyze.status_code == 403
    ownership_create = client.post(
        "/api/v1/claims",
        headers=other_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": draft_a,
            "analysis_token": token_a,
            "status": "Draft",
        },
    )
    assert ownership_create.status_code == 403

    # 9. Valid Product A analysis token + legitimate draft edit + Product A claim -> accepted (201)
    edited_draft = draft_a + "\n\nAdditional note: Serial tag photo attached."
    valid_create = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": prod_a["id"],
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": edited_draft,
            "analysis_token": token_a,
            "status": "Draft",
        },
    )
    assert valid_create.status_code == 201
    created_claim = valid_create.json()
    assert created_claim["product_id"] == prod_a["id"]
    assert "Additional note: Serial tag photo attached." in created_claim["claim_email_draft"]

    # 10. Existing valid draft editing (PATCH) still works after creation
    patch_resp = client.patch(
        f"/api/v1/claims/{created_claim['id']}",
        headers=owner_headers,
        json={
            "claim_email_draft": "Subject: Revised Claim Draft\n\nUpdated wording for Samsung support.",
        },
    )
    assert patch_resp.status_code == 200
    assert "Revised Claim Draft" in patch_resp.json()["claim_email_draft"]


def test_sample_demo_protection_in_claim_assistant(client, db_session):
    owner_headers, owner_user = register_and_login(client, "sampleclaim@example.com", full_name="Sample Claim User")
    admin_headers, _ = create_admin_headers(client, db_session, email="sampleadmin@example.com")

    # 1. Sample/demo product (SAMPLE serial/invoice, demo seller, sample receipt) with active warranty dates
    sample_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Double Door Refrigerator",
            "brand": "Samsung",
            "serial_number": "SAMPLE-SN-014",
            "invoice_number": "SAMPLE-INV-2026-014",
            "seller_name": "Demo Home Appliances",
            "purchase_date": (date.today() - timedelta(days=30)).isoformat(),
            "purchase_price": 899.0,
            "warranty": {
                "warranty_type": "Manufacturer",
                "duration_months": 12,
                "end_date": (date.today() + timedelta(days=335)).isoformat(),
            },
        },
    ).json()
    sample_pid = sample_prod["id"]
    assert sample_prod["is_sample_or_demo"] is True

    db_session.add(
        Document(
            user_id=owner_user["id"],
            product_id=sample_pid,
            doc_type="receipt",
            original_filename="sample_refrigerator_invoice.pdf",
            mime_type="application/pdf",
            file_size_bytes=1234,
            storage_provider="local",
            storage_key="test/sample_refrigerator_invoice.pdf",
            ocr_text="SAMPLE DOCUMENT - NOT VALID AS PROOF OF PURCHASE",
            ocr_status="completed",
        )
    )
    db_session.commit()

    # Product list exposes is_sample_or_demo
    listed_prods = client.get("/api/v1/products", headers=owner_headers).json()
    assert any(p["id"] == sample_pid and p["is_sample_or_demo"] is True for p in listed_prods)

    issue_summary = "Cooling fan noise in freezer"
    issue_description = "Freezer compartment emits a loud buzzing sound when compressor cycles on."

    # 2. Eligibility check must NOT return 'Potentially Eligible (Preliminary)'
    analyze_sample = client.post(
        "/api/v1/claims/analyze",
        headers=owner_headers,
        json={
            "product_id": sample_pid,
            "issue_summary": issue_summary,
            "issue_description": issue_description,
        },
    )
    assert analyze_sample.status_code == 200
    a_sample = analyze_sample.json()
    assert a_sample["is_sample_or_demo"] is True
    assert a_sample["preliminary_eligibility"] == SAMPLE_DEMO_ELIGIBILITY
    assert "Potentially Eligible" not in a_sample["preliminary_eligibility"]
    assert "testing only" in a_sample["eligibility_reason"].lower()
    assert "purchase" in a_sample["eligibility_reason"].lower()
    assert DEMO_EMAIL_LABEL in a_sample["claim_email_draft"]
    sample_token = a_sample["analysis_token"]

    # 3. Direct submission (non-Draft) must be rejected on backend
    for blocked_status in ("Submitted", "Under Review", "Approved", "Resolved"):
        blocked = client.post(
            "/api/v1/claims",
            headers=owner_headers,
            json={
                "product_id": sample_pid,
                "issue_summary": issue_summary,
                "issue_description": issue_description,
                "claim_email_draft": a_sample["claim_email_draft"],
                "analysis_token": sample_token,
                "status": blocked_status,
            },
        )
        assert blocked.status_code == 400

    # 4. Saving a demo Draft is allowed and preserves DEMO_EMAIL_LABEL even if client omits it
    draft_create = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": sample_pid,
            "issue_summary": issue_summary,
            "issue_description": issue_description,
            "claim_email_draft": "Edited body without header label",
            "analysis_token": sample_token,
            "status": "Draft",
        },
    )
    assert draft_create.status_code == 201
    sample_claim = draft_create.json()
    sample_cid = sample_claim["id"]
    assert sample_claim["status"] == "Draft"
    assert sample_claim["is_sample_or_demo"] is True
    assert sample_claim["preliminary_eligibility"] == SAMPLE_DEMO_ELIGIBILITY
    assert DEMO_EMAIL_LABEL in sample_claim["claim_email_draft"]

    # 5. User cannot transition demo Draft to Submitted or Resolved via PATCH
    for next_status in ("Submitted", "Resolved"):
        patch_blocked = client.patch(
            f"/api/v1/claims/{sample_cid}",
            headers=owner_headers,
            json={"status": next_status},
        )
        assert patch_blocked.status_code == 400

    # Editing Draft text succeeds while keeping Draft status and preserving DEMO_EMAIL_LABEL
    patch_draft = client.patch(
        f"/api/v1/claims/{sample_cid}",
        headers=owner_headers,
        json={
            "issue_summary": "Cooling fan noise in freezer (updated)",
            "claim_email_draft": "User tried removing testing label during draft edit.",
        },
    )
    assert patch_draft.status_code == 200
    assert patch_draft.json()["status"] == "Draft"
    assert DEMO_EMAIL_LABEL in patch_draft.json()["claim_email_draft"]
    assert "User tried removing testing label during draft edit." in patch_draft.json()["claim_email_draft"]

    # 6. Admin cannot transition sample/demo claim out of Draft, but CAN add notes/flag in Draft
    admin_blocked = client.patch(
        f"/api/v1/admin/claims/{sample_cid}",
        headers=admin_headers,
        json={"status": "Approved", "admin_notes": "Attempted approval"},
    )
    assert admin_blocked.status_code == 400

    admin_note_only = client.patch(
        f"/api/v1/admin/claims/{sample_cid}",
        headers=admin_headers,
        json={"admin_notes": "Marked as demo testing draft by admin.", "is_flagged": True},
    )
    assert admin_note_only.status_code == 200
    assert admin_note_only.json()["status"] == "Draft"
    assert admin_note_only.json()["admin_notes"] == "Marked as demo testing draft by admin."
    assert admin_note_only.json()["is_flagged"] is True

    # 7. Demo user account (`is_demo=True`) product without SAMPLE-* strings is also detected
    demo_headers, demo_user = register_and_login(client, "demouserclaim@example.com", full_name="Demo Account")
    db_demo_user = db_session.query(User).filter(User.id == demo_user["id"]).first()
    db_demo_user.is_demo = True
    db_session.commit()

    demo_user_prod = client.post(
        "/api/v1/products",
        headers=demo_headers,
        json={
            "name": "Coffee Grinder",
            "brand": "Baratza",
            "serial_number": "BG-998877",
            "warranty": {"warranty_type": "Manufacturer", "duration_months": 12},
        },
    ).json()
    assert demo_user_prod["is_sample_or_demo"] is True
    demo_analyze = client.post(
        "/api/v1/claims/analyze",
        headers=demo_headers,
        json={
            "product_id": demo_user_prod["id"],
            "issue_summary": "Motor stalls under load",
            "issue_description": "Grinder motor stops spinning whenever beans are loaded into hopper.",
        },
    )
    assert demo_analyze.status_code == 200
    assert demo_analyze.json()["is_sample_or_demo"] is True
    assert demo_analyze.json()["preliminary_eligibility"] == SAMPLE_DEMO_ELIGIBILITY

    # 8. Genuine non-demo product retains normal eligibility, submission, and admin moderation workflows
    genuine_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "ThinkPad X1 Carbon",
            "brand": "Lenovo",
            "serial_number": "PF-92837465",
            "invoice_number": "INV-2026-88412",
            "seller_name": "Authorized Tech Direct",
            "purchase_date": (date.today() - timedelta(days=45)).isoformat(),
            "purchase_price": 1799.0,
            "warranty": {
                "warranty_type": "Manufacturer",
                "duration_months": 36,
                "end_date": (date.today() + timedelta(days=1050)).isoformat(),
            },
        },
    ).json()
    genuine_pid = genuine_prod["id"]
    assert genuine_prod["is_sample_or_demo"] is False

    db_session.add(
        Document(
            user_id=owner_user["id"],
            product_id=genuine_pid,
            doc_type="receipt",
            original_filename="lenovo_tax_invoice_88412.pdf",
            mime_type="application/pdf",
            file_size_bytes=4500,
            storage_provider="local",
            storage_key="test/lenovo_tax_invoice_88412.pdf",
            ocr_text="TAX INVOICE #INV-2026-88412 PAID IN FULL",
            ocr_status="completed",
        )
    )
    db_session.commit()

    genuine_analyze = client.post(
        "/api/v1/claims/analyze",
        headers=owner_headers,
        json={
            "product_id": genuine_pid,
            "issue_summary": "USB-C charging port unresponsive",
            "issue_description": "Primary Thunderbolt charging port fails to negotiate power delivery.",
        },
    )
    assert genuine_analyze.status_code == 200
    g_data = genuine_analyze.json()
    assert g_data["is_sample_or_demo"] is False
    assert g_data["preliminary_eligibility"] == "Potentially Eligible (Preliminary)"
    assert DEMO_EMAIL_LABEL not in g_data["claim_email_draft"]

    genuine_submit = client.post(
        "/api/v1/claims",
        headers=owner_headers,
        json={
            "product_id": genuine_pid,
            "issue_summary": "USB-C charging port unresponsive",
            "issue_description": "Primary Thunderbolt charging port fails to negotiate power delivery.",
            "claim_email_draft": g_data["claim_email_draft"],
            "analysis_token": g_data["analysis_token"],
            "status": "Submitted",
        },
    )
    assert genuine_submit.status_code == 201
    genuine_cid = genuine_submit.json()["id"]
    assert genuine_submit.json()["is_sample_or_demo"] is False
    assert genuine_submit.json()["status"] == "Submitted"

    genuine_admin = client.patch(
        f"/api/v1/admin/claims/{genuine_cid}",
        headers=admin_headers,
        json={"status": "Approved", "admin_notes": "Genuine receipt and warranty verified."},
    )
    assert genuine_admin.status_code == 200
    assert genuine_admin.json()["status"] == "Approved"


def test_repair_advisor_currency_lifecycle_and_safeguards(client, db_session):
    owner_headers, _ = register_and_login(client, "advisoruser@example.com", full_name="Advisor Owner")
    other_headers, _ = register_and_login(client, "advisorother@example.com", full_name="Other Advisor User")

    # 1. INR product with active warranty -> currency consistency + zero-quote when active warranty
    inr_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Inverter AC",
            "brand": "LG",
            "serial_number": "LG-AC-88210",
            "currency": "INR",
            "purchase_date": (date.today() - timedelta(days=180)).isoformat(),
            "purchase_price": 42000.0,
            "warranty": {
                "warranty_type": "Manufacturer",
                "duration_months": 24,
                "end_date": (date.today() + timedelta(days=540)).isoformat(),
            },
        },
    ).json()
    inr_pid = inr_prod["id"]

    # Currency mismatch must be rejected
    usd_mismatch = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": inr_pid,
            "repair_estimate": 100.0,
            "replacement_price": 600.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
            "currency": "USD",
        },
    )
    assert usd_mismatch.status_code == 400

    resale_mismatch = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={"product_id": inr_pid, "user_condition": "Good", "currency": "USD"},
    )
    assert resale_mismatch.status_code == 400

    # Valid INR favorable Repair (<=35% ratio, known <5 yr age, no repairs, healthy)
    inr_repair = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": inr_pid,
            "repair_estimate": 4500.0,
            "replacement_price": 42000.0,
            "expected_extra_years_after_repair": 3.0,
            "warranty_covers_repair": False,
            "currency": "INR",
        },
    )
    assert inr_repair.status_code == 200
    r_data = inr_repair.json()
    assert r_data["currency"] == "INR"
    assert r_data["recommendation"] == "Repair"
    assert r_data["is_sample_or_demo"] is False
    assert "₹4,500.00" in r_data["explanation"]
    assert "$" not in r_data["explanation"]
    assert all("$" not in f["value"] and "$" not in f["weight_note"] for f in r_data["factors"])

    # Valid INR resale estimate formats assumptions in INR without $
    inr_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={"product_id": inr_pid, "user_condition": "Good", "currency": "INR"},
    )
    assert inr_resale.status_code == 200
    rs_data = inr_resale.json()
    assert rs_data["currency"] == "INR"
    assert rs_data["sufficient_data"] is True
    assert any("₹42,000.00" in a for a in rs_data["assumptions"])
    assert all("$" not in a for a in rs_data["assumptions"])

    # Zero repair estimate: rejected when warranty_covers_repair=False (422), allowed when active warranty=True
    zero_no_warranty = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": inr_pid,
            "repair_estimate": 0.0,
            "replacement_price": 42000.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
        },
    )
    assert zero_no_warranty.status_code == 422

    zero_active_warranty = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": inr_pid,
            "repair_estimate": 0.0,
            "replacement_price": 42000.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": True,
        },
    )
    assert zero_active_warranty.status_code == 200
    assert zero_active_warranty.json()["recommendation"] == "Repair"
    assert zero_active_warranty.json()["effective_warranty_coverage"] is True

    # 2. Expired warranty product: checkbox must NOT override expired warranty; zero quote must be rejected
    expired_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Microwave Oven",
            "brand": "IFB",
            "serial_number": "IFB-MW-1122",
            "currency": "INR",
            "purchase_date": (date.today() - timedelta(days=900)).isoformat(),
            "purchase_price": 15000.0,
            "warranty": {
                "warranty_type": "Manufacturer",
                "duration_months": 12,
                "end_date": (date.today() - timedelta(days=500)).isoformat(),
            },
        },
    ).json()
    expired_pid = expired_prod["id"]

    zero_expired = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": expired_pid,
            "repair_estimate": 0.0,
            "replacement_price": 15000.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": True,
        },
    )
    assert zero_expired.status_code == 400

    mismatch_expired = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": expired_pid,
            "repair_estimate": 11000.0,
            "replacement_price": 15000.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": True,
        },
    )
    assert mismatch_expired.status_code == 200
    m_data = mismatch_expired.json()
    assert m_data["warranty_mismatch"] is True
    assert m_data["effective_warranty_coverage"] is False
    assert m_data["recorded_warranty_status"] == "Expired"
    assert m_data["recommendation"] == "Replace"

    # 3. Missing purchase_date: age stays None (never treated as 0/new) -> Evaluate Carefully + resale disabled
    no_date_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Soundbar",
            "brand": "Bose",
            "serial_number": "BOSE-SB-4455",
            "currency": "USD",
            "purchase_price": 500.0,
        },
    ).json()
    no_date_pid = no_date_prod["id"]

    no_date_advisor = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": no_date_pid,
            "repair_estimate": 100.0,
            "replacement_price": 500.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
        },
    )
    assert no_date_advisor.status_code == 200
    nd_data = no_date_advisor.json()
    assert nd_data["product_age_years"] is None
    assert nd_data["recommendation"] == "Evaluate Carefully"
    assert "unknown" in nd_data["decision_rule"].lower()

    no_date_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={"product_id": no_date_pid, "user_condition": "Good"},
    )
    assert no_date_resale.status_code == 200
    assert no_date_resale.json()["sufficient_data"] is False
    assert any("purchase_date" in f for f in no_date_resale.json()["missing_fields"])

    # 4. Lifecycle signals (maintenance, unresolved/Major repair, health score) influence borderline repair (>=45%)
    client.post(
        f"/api/v1/repairs/product/{inr_pid}",
        headers=owner_headers,
        json={
            "issue_description": "Compressor PCB failure",
            "repair_date": (date.today() - timedelta(days=15)).isoformat(),
            "cost": 3500.0,
            "severity": "Major",
            "outcome": "Ongoing",
        },
    )
    client.post(
        f"/api/v1/maintenance/product/{inr_pid}",
        headers=owner_headers,
        json={
            "title": "Coil and filter cleaning",
            "maintenance_type": "Cleaning",
            "performed_at": (date.today() - timedelta(days=30)).isoformat(),
        },
    )
    lifecycle_resp = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": inr_pid,
            "repair_estimate": 20000.0,
            "replacement_price": 42000.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
        },
    )
    assert lifecycle_resp.status_code == 200
    lc_data = lifecycle_resp.json()
    assert lc_data["unresolved_repairs_count"] == 1
    assert lc_data["severe_repairs_count"] == 1
    assert lc_data["maintenance_records_count"] == 1
    assert lc_data["health_score"] < 100
    assert lc_data["recommendation"] == "Replace"
    assert "unresolved" in lc_data["decision_rule"].lower()
    assert any("Health Score" in s for s in lc_data["signals_used"])
    assert any("Maintenance history" in s for s in lc_data["signals_used"])

    # 5. Sample/demo product includes TESTING ONLY disclaimer in advisor and resale
    sample_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Demo Washer",
            "brand": "Whirlpool",
            "serial_number": "SAMPLE-WS-009",
            "seller_name": "Demo Home Appliances",
            "currency": "INR",
            "purchase_date": (date.today() - timedelta(days=100)).isoformat(),
            "purchase_price": 25000.0,
        },
    ).json()
    sample_adv = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": sample_prod["id"],
            "repair_estimate": 3000.0,
            "replacement_price": 25000.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
        },
    )
    assert sample_adv.status_code == 200
    assert sample_adv.json()["is_sample_or_demo"] is True
    assert "TESTING ONLY" in sample_adv.json()["disclaimer"]
    assert "Testing Only" in sample_adv.json()["confidence_note"]

    sample_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={"product_id": sample_prod["id"], "user_condition": "Good"},
    )
    assert sample_resale.status_code == 200
    assert sample_resale.json()["is_sample_or_demo"] is True
    assert "TESTING ONLY" in sample_resale.json()["disclaimer"]

    # 6. Ownership isolation (403) and missing product (404)
    assert (
        client.post(
            "/api/v1/advisor/repair-vs-replace",
            headers=other_headers,
            json={
                "product_id": inr_pid,
                "repair_estimate": 1000.0,
                "replacement_price": 10000.0,
            },
        ).status_code
        == 403
    )
    assert (
        client.post(
            "/api/v1/advisor/repair-vs-replace",
            headers=owner_headers,
            json={
                "product_id": 999999,
                "repair_estimate": 1000.0,
                "replacement_price": 10000.0,
            },
        ).status_code
        == 404
    )


def test_resale_estimator_edge_cases_validation_and_isolation(client):
    owner_headers, _ = register_and_login(client, "resaleowner@example.com", full_name="Resale Owner")
    other_headers, _ = register_and_login(client, "resaleother@example.com", full_name="Resale Other")

    valid_purchase_date = (date.today() - timedelta(days=365)).isoformat()

    # 1. Missing purchase_price AND missing/None user_reference_market_price
    no_price_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Air Purifier",
            "brand": "Philips",
            "serial_number": "PH-AP-1001",
            "currency": "INR",
            "purchase_date": valid_purchase_date,
        },
    ).json()
    no_price_pid = no_price_prod["id"]

    for payload in (
        {"product_id": no_price_pid, "user_condition": "Good"},
        {"product_id": no_price_pid, "user_condition": "Good", "user_reference_market_price": None},
    ):
        resp = client.post("/api/v1/advisor/resale-estimate", headers=owner_headers, json=payload)
        assert resp.status_code == 200
        body = resp.json()
        assert body["sufficient_data"] is False
        assert "purchase_price or user_reference_market_price" in body["missing_fields"]

    # 1b. purchase_price=None WITH valid user_reference_market_price uses reference price
    ref_only_resp = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={
            "product_id": no_price_pid,
            "user_condition": "Good",
            "user_reference_market_price": 35000.0,
            "include_accessories": True,
            "currency": "INR",
        },
    )
    assert ref_only_resp.status_code == 200
    ref_only_data = ref_only_resp.json()
    age_years = 365 / 365.25
    expected_midpoint = round(35000.0 * max(0.15, 0.82 ** age_years) * 0.92 * 1.0 * 1.04, 2)
    assert ref_only_data["sufficient_data"] is True
    assert ref_only_data["currency"] == "INR"
    assert ref_only_data["indicative_midpoint"] == expected_midpoint
    assert any(
        "user-entered reference market price" in a and "₹35,000.00" in a
        for a in ref_only_data["assumptions"]
    )

    # 2. Future purchase_date & invalid date format
    future_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Future Washer",
            "brand": "Bosch",
            "serial_number": "BSH-FUT-01",
            "currency": "INR",
            "purchase_date": (date.today() + timedelta(days=30)).isoformat(),
            "purchase_price": 28490.0,
        },
    ).json()
    future_pid = future_prod["id"]

    future_advisor = client.post(
        "/api/v1/advisor/repair-vs-replace",
        headers=owner_headers,
        json={
            "product_id": future_pid,
            "repair_estimate": 2000.0,
            "replacement_price": 28490.0,
            "expected_extra_years_after_repair": 2.0,
            "warranty_covers_repair": False,
            "currency": "INR",
        },
    )
    assert future_advisor.status_code == 200
    fa_data = future_advisor.json()
    assert fa_data["product_age_years"] is None
    assert fa_data["recommendation"] == "Evaluate Carefully"

    future_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={"product_id": future_pid, "user_condition": "Good", "currency": "INR"},
    )
    assert future_resale.status_code == 200
    fr_data = future_resale.json()
    assert fr_data["sufficient_data"] is False
    assert any("purchase_date" in f for f in fr_data["missing_fields"])

    invalid_date_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Invalid Date Fridge",
            "brand": "LG",
            "purchase_date": "not-a-valid-date",
        },
    )
    assert invalid_date_prod.status_code == 422

    # 3. User-entered reference price overrides recorded purchase_price (₹28,490 -> ₹35,000)
    override_prod = client.post(
        "/api/v1/products",
        headers=owner_headers,
        json={
            "name": "Double Door Refrigerator",
            "brand": "Samsung",
            "serial_number": "SMG-REF-7788",
            "currency": "INR",
            "purchase_date": valid_purchase_date,
            "purchase_price": 28490.0,
        },
    ).json()
    override_pid = override_prod["id"]

    override_resp = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={
            "product_id": override_pid,
            "user_condition": "Good",
            "user_reference_market_price": 35000.0,
            "include_accessories": True,
            "currency": "INR",
        },
    )
    assert override_resp.status_code == 200
    ov_data = override_resp.json()
    assert ov_data["sufficient_data"] is True
    assert ov_data["currency"] == "INR"
    assert ov_data["indicative_midpoint"] == expected_midpoint
    assert any(
        "user-entered reference market price" in a and "₹35,000.00" in a
        for a in ov_data["assumptions"]
    )
    assert all("₹28,490.00" not in a for a in ov_data["assumptions"])

    # 4. Invalid resale condition must return HTTP 422 (never silently fall back)
    for bad_condition in ("Broken", "", "Mint"):
        bad_cond_resp = client.post(
            "/api/v1/advisor/resale-estimate",
            headers=owner_headers,
            json={"product_id": override_pid, "user_condition": bad_condition},
        )
        assert bad_cond_resp.status_code == 422

    # 5. Resale ownership isolation & unauthenticated access
    unauth_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        json={"product_id": override_pid, "user_condition": "Good"},
    )
    assert unauth_resale.status_code in (401, 403)

    other_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=other_headers,
        json={"product_id": override_pid, "user_condition": "Good"},
    )
    assert other_resale.status_code == 403

    missing_resale = client.post(
        "/api/v1/advisor/resale-estimate",
        headers=owner_headers,
        json={"product_id": 999999, "user_condition": "Good"},
    )
    assert missing_resale.status_code == 404
