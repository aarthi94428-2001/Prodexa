import io
import os
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image
from pypdf import PdfWriter

from app.core.config import get_settings
from app.models.audit_log import AuditLog
from app.models.document import Document
from app.services.storage_service import get_local_file_path
from tests.helpers import create_admin_headers, register_and_login


def _make_image_bytes(fmt: str, size=(120, 80)) -> bytes:
    buf = io.BytesIO()
    img = Image.new("RGB", size, color="navy")
    img.save(buf, format=fmt)
    return buf.getvalue()


def _make_pdf_bytes() -> bytes:
    buf = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(buf)
    return buf.getvalue()


def _register_product(client, headers, name="LG OLED TV", serial="LG-OLED-UP-01"):
    resp = client.post(
        "/api/v1/products",
        headers=headers,
        json={"name": name, "brand": "LG", "serial_number": serial},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_valid_supported_formats_and_secure_download_headers(client):
    headers, _ = register_and_login(client, "validupload@example.com")
    prod = _register_product(client, headers)

    samples = [
        ("receipt.png", _make_image_bytes("PNG"), "image/png"),
        ("receipt.jpg", _make_image_bytes("JPEG"), "image/jpeg"),
        ("receipt.webp", _make_image_bytes("WEBP"), "image/webp"),
        ("invoice.pdf", _make_pdf_bytes(), "application/pdf"),
    ]

    for idx, (fname, payload, expected_mime) in enumerate(samples):
        scan_resp = client.post(
            "/api/v1/documents/scan-receipt",
            headers=headers,
            files={"file": (fname, payload, expected_mime)},
        )
        assert scan_resp.status_code == 200, f"{fname}: {scan_resp.text}"
        doc_meta = scan_resp.json()["document"]
        assert doc_meta["mime_type"] == expected_mime
        assert "storage_key" not in doc_meta
        assert "storage_url" not in doc_meta

        # Attach directly to product as well (test filename sanitization & headers)
        up_resp = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            data={"product_id": str(prod["id"]), "doc_type": "warranty_card" if idx % 2 else "receipt"},
            files={"file": (f"../../weird;path/{fname}", payload, expected_mime)},
        )
        assert up_resp.status_code == 201, f"{fname}: {up_resp.text}"
        up_doc = up_resp.json()
        assert up_doc["original_filename"] == fname
        assert up_doc["mime_type"] == expected_mime

        dl_resp = client.get(f"/api/v1/documents/{up_doc['id']}/download", headers=headers)
        assert dl_resp.status_code == 200
        assert dl_resp.content == payload
        assert dl_resp.headers.get("x-content-type-options") == "nosniff"
        assert "no-store" in (dl_resp.headers.get("cache-control") or "")


def test_reject_spoofed_magic_bytes_mismatches_corrupt_empty_and_oversized(client):
    headers, _ = register_and_login(client, "spoofcheck@example.com")
    prod = _register_product(client, headers, serial="LG-SPOOF-01")

    png_bytes = _make_image_bytes("PNG")
    pdf_bytes = _make_pdf_bytes()

    bad_cases = [
        # Executable disguised as PNG
        ("malware.png", b"MZ\x90\x00\x03\x00\x00\x00this is an exe", "image/png", 400),
        # SVG / HTML XSS payload disguised as PNG or WEBP
        ("xss.png", b"<svg onload=alert(1)></svg>", "image/png", 400),
        ("fake.webp", b"<html><script>alert(1)</script></html>", "image/webp", 400),
        # Text disguised as PDF
        ("fake.pdf", b"This is plain text pretending to be a PDF invoice", "application/pdf", 400),
        # Signature vs extension mismatch (PNG bytes named .pdf, PDF bytes named .png)
        ("mismatch.pdf", png_bytes, "application/pdf", 400),
        ("mismatch.png", pdf_bytes, "image/png", 400),
        # Signature vs declared MIME mismatch
        ("receipt.png", png_bytes, "application/pdf", 400),
        # Truncated/corrupted PNG & truncated PDF
        ("corrupt.png", b"\x89PNG\r\n\x1a\ncorrupted-chunk-data", "image/png", 400),
        ("corrupt.pdf", b"%PDF-1.7\n1 0 obj\n<< /Type /Catalog >>\n%%EOF", "application/pdf", 400),
        # Empty file
        ("empty.pdf", b"", "application/pdf", 400),
        # Disallowed extension
        ("script.svg", b"<svg></svg>", "image/svg+xml", 400),
    ]

    for fname, body, mime, expected_status in bad_cases:
        scan_r = client.post(
            "/api/v1/documents/scan-receipt",
            headers=headers,
            files={"file": (fname, body, mime)},
        )
        assert scan_r.status_code == expected_status, f"scan {fname}: {scan_r.status_code} {scan_r.text}"
        # Never expose internal filesystem paths in error detail
        assert "prodexa_" not in scan_r.text.lower()
        assert "\\\\" not in scan_r.text

        up_r = client.post(
            "/api/v1/documents/upload",
            headers=headers,
            data={"product_id": str(prod["id"]), "doc_type": "receipt"},
            files={"file": (fname, body, mime)},
        )
        assert up_r.status_code == expected_status, f"upload {fname}: {up_r.status_code} {up_r.text}"

    # Invalid doc_type rejected cleanly
    bad_doc_type = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"product_id": str(prod["id"]), "doc_type": "executable_payload"},
        files={"file": ("receipt.png", png_bytes, "image/png")},
    )
    assert bad_doc_type.status_code == 400

    # Oversized upload (> 10 MB) rejected with 413 on both endpoints
    settings = get_settings()
    oversized_bytes = b"%PDF-1.4\n" + (b"0" * (settings.max_upload_bytes + 64))
    over_scan = client.post(
        "/api/v1/documents/scan-receipt",
        headers=headers,
        files={"file": ("huge.pdf", oversized_bytes, "application/pdf")},
    )
    assert over_scan.status_code == 413

    over_up = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("huge.pdf", oversized_bytes, "application/pdf")},
    )
    assert over_up.status_code == 413


def test_document_access_control_traversal_and_delete_cleanup(client, db_session):
    owner_headers, _ = register_and_login(client, "docowner@example.com")
    attacker_headers, _ = register_and_login(client, "docattacker@example.com")

    prod = _register_product(client, owner_headers, serial="LG-DOC-ACL-01")
    png_bytes = _make_image_bytes("PNG")

    # 1. Unlinked scan document belongs exclusively to scanning user
    scan_doc_id = client.post(
        "/api/v1/documents/scan-receipt",
        headers=owner_headers,
        files={"file": ("scan.png", png_bytes, "image/png")},
    ).json()["document"]["id"]

    # 2. Linked product document
    linked_doc_id = client.post(
        "/api/v1/documents/upload",
        headers=owner_headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("linked.png", png_bytes, "image/png")},
    ).json()["id"]

    # Unauthenticated blocked
    assert client.get(f"/api/v1/documents/{linked_doc_id}/download").status_code == 401
    assert client.delete(f"/api/v1/documents/{linked_doc_id}").status_code == 401

    # Another user guessing IDs cannot list, upload to, download, or delete either doc
    assert client.get(f"/api/v1/documents/product/{prod['id']}", headers=attacker_headers).status_code == 403
    assert (
        client.post(
            "/api/v1/documents/upload",
            headers=attacker_headers,
            data={"product_id": str(prod["id"]), "doc_type": "receipt"},
            files={"file": ("sneaky.png", png_bytes, "image/png")},
        ).status_code
        == 403
    )
    for target_doc_id in (scan_doc_id, linked_doc_id):
        assert client.get(f"/api/v1/documents/{target_doc_id}/download", headers=attacker_headers).status_code == 403
        assert client.delete(f"/api/v1/documents/{target_doc_id}", headers=attacker_headers).status_code == 403

    # Path traversal & prefix-collision check on local storage resolver
    settings = get_settings()
    base = Path(settings.LOCAL_UPLOAD_DIR).resolve()
    sibling_dir = base.parent / f"{base.name}_secret"
    sibling_dir.mkdir(parents=True, exist_ok=True)
    sibling_file = sibling_dir / "leak.txt"
    sibling_file.write_text("secret", encoding="utf-8")

    for bad_key in ("../etc/passwd", f"../{sibling_dir.name}/leak.txt", "/abs/path.png", "C:\\Windows\\win.ini"):
        try:
            get_local_file_path(bad_key)
            assert False, f"Traversal key should have been rejected: {bad_key}"
        except Exception as exc:
            assert getattr(exc, "status_code", None) == 403

    # Owner deletes linked document -> removes DB row, local file, and records AuditLog
    linked_row = db_session.query(Document).filter(Document.id == linked_doc_id).first()
    local_file = get_local_file_path(linked_row.storage_key)
    assert local_file.exists()

    del_resp = client.delete(f"/api/v1/documents/{linked_doc_id}", headers=owner_headers)
    assert del_resp.status_code == 200
    assert not local_file.exists()
    assert client.get(f"/api/v1/documents/{linked_doc_id}/download", headers=owner_headers).status_code == 404
    audit_entry = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "DOCUMENT_DELETED", AuditLog.resource_id == str(linked_doc_id))
        .first()
    )
    assert audit_entry is not None


def test_orphan_cleanup_preserves_referenced_files_and_cleans_abandoned_uploads(client, db_session, monkeypatch):
    user_headers, user = register_and_login(client, "orphanuser@example.com")
    admin_headers, _ = create_admin_headers(client, db_session, email="orphanadmin@example.com")

    prod = _register_product(client, user_headers, serial="LG-ORPHAN-01")
    png_bytes = _make_image_bytes("PNG")

    # 1. Valid linked document and valid unlinked scan document (must NEVER be deleted by disk cleanup)
    linked_doc = client.post(
        "/api/v1/documents/upload",
        headers=user_headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("keep_linked.png", png_bytes, "image/png")},
    ).json()
    fresh_scan_doc = client.post(
        "/api/v1/documents/scan-receipt",
        headers=user_headers,
        files={"file": ("keep_fresh_scan.png", png_bytes, "image/png")},
    ).json()["document"]

    # Create an aged unlinked scan document (>24h) to test stale unlinked cleanup when requested
    stale_scan_doc = client.post(
        "/api/v1/documents/scan-receipt",
        headers=user_headers,
        files={"file": ("stale_scan.png", png_bytes, "image/png")},
    ).json()["document"]
    stale_row = db_session.query(Document).filter(Document.id == stale_scan_doc["id"]).first()
    stale_row.created_at = datetime.now(timezone.utc) - timedelta(hours=30)
    db_session.commit()

    # 2. Failed request mid-flight (simulated DB commit failure after file write) leaves NO orphan file
    settings = get_settings()
    upload_root = Path(settings.LOCAL_UPLOAD_DIR).resolve()
    files_before_fail = {p.resolve() for p in upload_root.rglob("*") if p.is_file()}

    from app.routers import documents as docs_router

    def _boom(*args, **kwargs):
        raise RuntimeError("Simulated DB/audit failure")

    monkeypatch.setattr(docs_router, "log_audit", _boom)
    try:
        client.post(
            "/api/v1/documents/upload",
            headers=user_headers,
            data={"product_id": str(prod["id"]), "doc_type": "receipt"},
            files={"file": ("should_rollback.png", png_bytes, "image/png")},
        )
    except RuntimeError:
        pass
    try:
        client.post(
            "/api/v1/documents/scan-receipt",
            headers=user_headers,
            files={"file": ("scan_rollback.png", png_bytes, "image/png")},
        )
    except RuntimeError:
        pass
    monkeypatch.undo()

    files_after_fail = {p.resolve() for p in upload_root.rglob("*") if p.is_file()}
    assert files_after_fail == files_before_fail

    # 3. Create one old unreferenced orphan file and one recent unreferenced file on disk
    user_dir = upload_root / f"user_{user['id']}"
    user_dir.mkdir(parents=True, exist_ok=True)
    old_orphan = user_dir / "abandoned_old.png"
    old_orphan.write_bytes(png_bytes)
    old_ts = time.time() - 7200
    os.utime(old_orphan, (old_ts, old_ts))

    recent_orphan = user_dir / "abandoned_recent.png"
    recent_orphan.write_bytes(png_bytes)

    # Normal user cannot call admin orphan cleanup
    assert client.post("/api/v1/admin/documents/cleanup-orphans", headers=user_headers).status_code == 403

    # Admin runs disk orphan cleanup (keeps referenced files AND recent files, removes only aged unreferenced file)
    cleanup_resp = client.post(
        "/api/v1/admin/documents/cleanup-orphans?min_file_age_seconds=3600&clean_stale_unlinked_docs=false",
        headers=admin_headers,
    )
    assert cleanup_resp.status_code == 200, cleanup_resp.text
    summary = cleanup_resp.json()
    assert summary["unreferenced_files"]["deleted_count"] == 1
    assert not old_orphan.exists()
    assert recent_orphan.exists()
    orphan_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "ADMIN_ORPHAN_CLEANUP")
        .first()
    )
    assert orphan_audit is not None

    # All DB-referenced files remain intact and downloadable
    assert client.get(f"/api/v1/documents/{linked_doc['id']}/download", headers=user_headers).status_code == 200
    assert client.get(f"/api/v1/documents/{fresh_scan_doc['id']}/download", headers=user_headers).status_code == 200
    assert client.get(f"/api/v1/documents/{stale_scan_doc['id']}/download", headers=user_headers).status_code == 200

    # Admin enables stale unlinked DB cleanup -> removes only stale >24h unlinked doc, preserves fresh scan and linked doc
    cleanup_stale_resp = client.post(
        "/api/v1/admin/documents/cleanup-orphans?min_file_age_seconds=3600&clean_stale_unlinked_docs=true&max_unlinked_age_hours=24",
        headers=admin_headers,
    )
    assert cleanup_stale_resp.status_code == 200, cleanup_stale_resp.text
    assert stale_scan_doc["id"] in cleanup_stale_resp.json()["stale_unlinked_documents"]["deleted_document_ids"]
    assert client.get(f"/api/v1/documents/{stale_scan_doc['id']}/download", headers=user_headers).status_code == 404
    assert client.get(f"/api/v1/documents/{fresh_scan_doc['id']}/download", headers=user_headers).status_code == 200
    assert client.get(f"/api/v1/documents/{linked_doc['id']}/download", headers=user_headers).status_code == 200


def test_shared_storage_key_preserved_until_last_reference_and_cloudinary_compat(client, db_session, monkeypatch):
    from app.core.config import Settings
    from app.services import storage_service

    headers, user = register_and_login(client, "sharedref@example.com")
    prod = _register_product(client, headers, serial="LG-SHARED-KEY-01")
    png_bytes = _make_image_bytes("PNG")

    # Upload first document and create a second Document row referencing the same storage_key
    doc1 = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("shared_orig.png", png_bytes, "image/png")},
    ).json()
    doc1_row = db_session.query(Document).filter(Document.id == doc1["id"]).first()
    local_path = get_local_file_path(doc1_row.storage_key)
    assert local_path.exists()

    doc2_row = Document(
        user_id=user["id"],
        product_id=prod["id"],
        doc_type="warranty_card",
        original_filename="shared_copy.png",
        mime_type=doc1_row.mime_type,
        file_size_bytes=doc1_row.file_size_bytes,
        storage_provider=doc1_row.storage_provider,
        storage_key=doc1_row.storage_key,
        storage_url=doc1_row.storage_url,
        ocr_status="skipped",
        is_verified=False,
    )
    db_session.add(doc2_row)
    db_session.commit()
    db_session.refresh(doc2_row)

    # Deleting doc1 must keep backing file intact because doc2 still references it
    assert client.delete(f"/api/v1/documents/{doc1_row.id}", headers=headers).status_code == 200
    assert local_path.exists()
    dl2 = client.get(f"/api/v1/documents/{doc2_row.id}/download", headers=headers)
    assert dl2.status_code == 200
    assert dl2.content == png_bytes

    # Deleting the final referencing document removes the backing file
    assert client.delete(f"/api/v1/documents/{doc2_row.id}", headers=headers).status_code == 200
    assert not local_path.exists()

    # Cloudinary workflow compatibility (mocked uploader/utils, preserves local fallback contract too)
    import cloudinary
    import cloudinary.uploader
    import cloudinary.utils

    cld_settings = Settings(
        SECRET_KEY="test-secret-key-minimum-32-characters-long",
        LOCAL_UPLOAD_DIR=get_settings().LOCAL_UPLOAD_DIR,
        CLOUDINARY_CLOUD_NAME="demo-cloud",
        CLOUDINARY_API_KEY="demo-key",
        CLOUDINARY_API_SECRET="demo-secret",
    )
    destroyed_keys = []
    monkeypatch.setattr(storage_service, "get_settings", lambda: cld_settings)
    monkeypatch.setattr(cloudinary, "config", lambda **kwargs: None)
    monkeypatch.setattr(
        cloudinary.uploader,
        "upload",
        lambda content, public_id, resource_type, type, overwrite: {
            "public_id": public_id,
            "secure_url": f"https://res.cloudinary.com/demo-cloud/{resource_type}/authenticated/{public_id}.png",
        },
    )
    monkeypatch.setattr(
        cloudinary.utils,
        "cloudinary_url",
        lambda public_id, **kwargs: (
            f"https://res.cloudinary.com/demo-cloud/image/authenticated/s--signed--/{public_id}",
            {},
        ),
    )
    monkeypatch.setattr(
        cloudinary.uploader,
        "destroy",
        lambda public_id, **kwargs: destroyed_keys.append(public_id) or {"result": "ok"},
    )

    cld_doc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("cloud_bill.png", png_bytes, "image/png")},
    )
    assert cld_doc.status_code == 201, cld_doc.text
    cld_data = cld_doc.json()
    assert cld_data["storage_provider"] == "cloudinary"

    cld_dl = client.get(
        f"/api/v1/documents/{cld_data['id']}/download",
        headers=headers,
        follow_redirects=False,
    )
    assert cld_dl.status_code in (302, 307)
    assert "res.cloudinary.com/demo-cloud" in cld_dl.headers["location"]

    cld_del = client.delete(f"/api/v1/documents/{cld_data['id']}", headers=headers)
    assert cld_del.status_code == 200
    assert cld_del.json()["file_deleted"] is True
    assert cld_del.json()["cleanup_status"] == "deleted"
    assert len(destroyed_keys) == 1


def test_rescan_superseding_cleanup_and_failure_logging(client, db_session, monkeypatch, caplog):
    import logging
    from app.core.config import Settings
    from app.services import storage_service

    headers, user = register_and_login(client, "rescan.cleanup@example.com")
    prod = _register_product(client, headers, serial="LG-RESCAN-KEEP-01")
    pdf_a = _make_pdf_bytes()
    pdf_b = _make_pdf_bytes()

    # Original product-linked document must stay completely untouched
    orig_doc = client.post(
        "/api/v1/documents/upload",
        headers=headers,
        data={"product_id": str(prod["id"]), "doc_type": "receipt"},
        files={"file": ("Original_Receipt.pdf", pdf_a, "application/pdf")},
    ).json()
    orig_row = db_session.query(Document).filter(Document.id == orig_doc["id"]).first()
    orig_path = get_local_file_path(orig_row.storage_key)

    # 1. File A scanned, then File B scanned, then superseded File A deleted
    scan_a = client.post(
        "/api/v1/documents/scan-receipt",
        headers=headers,
        files={"file": ("Prodexa_Test_File_A.pdf", pdf_a, "application/pdf")},
    )
    assert scan_a.status_code == 200, scan_a.text
    doc_a_id = scan_a.json()["document"]["id"]
    doc_a_row = db_session.query(Document).filter(Document.id == doc_a_id).first()
    path_a = get_local_file_path(doc_a_row.storage_key)
    assert path_a.exists()

    scan_b = client.post(
        "/api/v1/documents/scan-receipt",
        headers=headers,
        files={"file": ("Prodexa_Test_File_B.pdf", pdf_b, "application/pdf")},
    )
    assert scan_b.status_code == 200, scan_b.text
    doc_b_id = scan_b.json()["document"]["id"]
    doc_b_row = db_session.query(Document).filter(Document.id == doc_b_id).first()
    path_b = get_local_file_path(doc_b_row.storage_key)
    assert path_b.exists()

    del_a = client.delete(f"/api/v1/documents/{doc_a_id}", headers=headers)
    assert del_a.status_code == 200, del_a.text
    assert del_a.json()["file_deleted"] is True
    assert del_a.json()["cleanup_status"] == "deleted"
    assert db_session.query(Document).filter(Document.id == doc_a_id).first() is None
    assert not path_a.exists()
    assert db_session.query(Document).filter(Document.id == doc_b_id).first() is not None
    assert path_b.exists()
    assert orig_path.exists()
    assert (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "DOCUMENT_DELETED", AuditLog.resource_id == str(doc_a_id))
        .first()
        is not None
    )

    # 2. Shared storage reference must not be deleted
    shared_row = Document(
        user_id=user["id"],
        product_id=None,
        doc_type="receipt",
        original_filename="Shared_Ref_B.pdf",
        mime_type=doc_b_row.mime_type,
        file_size_bytes=doc_b_row.file_size_bytes,
        storage_provider=doc_b_row.storage_provider,
        storage_key=doc_b_row.storage_key,
        storage_url=doc_b_row.storage_url,
        ocr_status="skipped",
        is_verified=False,
    )
    db_session.add(shared_row)
    db_session.commit()
    db_session.refresh(shared_row)

    del_shared = client.delete(f"/api/v1/documents/{shared_row.id}", headers=headers)
    assert del_shared.status_code == 200
    assert del_shared.json()["file_deleted"] is False
    assert del_shared.json()["cleanup_status"] == "retained_shared"
    assert path_b.exists()

    # 3. Physical cleanup failure is logged and never silently reported as deleted
    fail_scan = client.post(
        "/api/v1/documents/scan-receipt",
        headers=headers,
        files={"file": ("Locked_File.pdf", pdf_a, "application/pdf")},
    ).json()["document"]
    fail_row = db_session.query(Document).filter(Document.id == fail_scan["id"]).first()
    fail_path = get_local_file_path(fail_row.storage_key)

    def _raise_locked(p):
        raise PermissionError("File locked by sync process")

    caplog.set_level(logging.ERROR)
    monkeypatch.setattr(storage_service.os, "remove", _raise_locked)
    del_fail = client.delete(f"/api/v1/documents/{fail_scan['id']}", headers=headers)
    monkeypatch.undo()

    assert del_fail.status_code == 200
    body = del_fail.json()
    assert body["file_deleted"] is False
    assert body["cleanup_status"] == "failed"
    assert "failed" in body["message"].lower()
    assert fail_path.exists()
    assert any("Failed to delete local stored file" in r.message for r in caplog.records)
    assert (
        db_session.query(AuditLog)
        .filter(
            AuditLog.action == "DOCUMENT_FILE_CLEANUP_FAILED",
            AuditLog.resource_id == str(fail_scan["id"]),
        )
        .first()
        is not None
    )

    # 4. Path traversal rejected before DB row deletion
    bad_row = Document(
        user_id=user["id"],
        product_id=None,
        doc_type="receipt",
        original_filename="Traversal.pdf",
        mime_type="application/pdf",
        file_size_bytes=123,
        storage_provider="local",
        storage_key="../outside_escape.pdf",
        storage_url=None,
        ocr_status="skipped",
        is_verified=False,
    )
    db_session.add(bad_row)
    db_session.commit()
    db_session.refresh(bad_row)

    del_bad = client.delete(f"/api/v1/documents/{bad_row.id}", headers=headers)
    assert del_bad.status_code == 403
    assert db_session.query(Document).filter(Document.id == bad_row.id).first() is not None

    # 5. Cloudinary destroy unexpected result logs failure and returns False
    import cloudinary
    import cloudinary.uploader

    cld_settings = Settings(
        SECRET_KEY="test-secret-key-minimum-32-characters-long",
        LOCAL_UPLOAD_DIR=get_settings().LOCAL_UPLOAD_DIR,
        CLOUDINARY_CLOUD_NAME="demo-cloud",
        CLOUDINARY_API_KEY="demo-key",
        CLOUDINARY_API_SECRET="demo-secret",
    )
    monkeypatch.setattr(storage_service, "get_settings", lambda: cld_settings)
    monkeypatch.setattr(cloudinary, "config", lambda **kwargs: None)
    monkeypatch.setattr(
        cloudinary.uploader,
        "destroy",
        lambda public_id, **kwargs: {"result": "error"},
    )
    assert storage_service.delete_stored_file("cloudinary", "prodexa/bad", "application/pdf") is False
    assert any("Cloudinary destroy returned unexpected result" in r.message for r in caplog.records)


