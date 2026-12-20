from datetime import date, datetime, timedelta, timezone
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import hash_password
from app.models.alert import Alert
from app.models.maintenance_record import MaintenanceRecord
from app.models.product import Product
from app.models.repair_record import RepairRecord
from app.models.user import User
from app.models.warranty import WarrantyDetail
from app.models.warranty_claim import WarrantyClaim
from app.services.audit_service import log_audit
from app.services.health_score_service import sync_product_health
from app.services.passport_service import add_passport_event


def seed_demo_data(db: Session) -> None:
    """
    Seeds clearly labeled demo accounts and sample lifecycle records ONLY when enabled.
    Idempotent: checks if demo@prodexa.ai already exists.
    """
    settings = get_settings()
    if db.query(User).filter(User.email == "demo@prodexa.ai").first():
        return

    demo_user = User(
        email="demo@prodexa.ai",
        full_name="Alex Rivera (Demo User)",
        hashed_password=hash_password(settings.DEMO_USER_PASSWORD),
        role="user",
        is_active=True,
        is_demo=True,
    )
    demo_admin = User(
        email="admin@prodexa.ai",
        full_name="Morgan Vance (Demo Admin)",
        hashed_password=hash_password(settings.DEMO_ADMIN_PASSWORD),
        role="admin",
        is_active=True,
        is_demo=True,
    )
    db.add_all([demo_user, demo_admin])
    db.flush()

    today = date.today()

    # Sample Product 1: Active warranty, healthy
    p1 = Product(
        product_uid="PRX-2026-DEMO0001",
        user_id=demo_user.id,
        name="ThinkPad X1 Carbon Gen 12",
        brand="Lenovo",
        model_number="21KC001BUS",
        serial_number="PF4X92DEMO1",
        category="Computing",
        purchase_date=today - timedelta(days=240),
        purchase_price=1849.00,
        currency="USD",
        seller_name="Lenovo Official Store",
        invoice_number="INV-LNV-88421",
        condition_status="Excellent",
        extraction_source="manual",
        share_enabled=True,
        share_token="demo-passport-thinkpad-x1",
        share_approved_at=datetime.now(timezone.utc),
    )
    db.add(p1)
    db.flush()
    db.add(
        WarrantyDetail(
            product_id=p1.id,
            warranty_type="Manufacturer",
            provider="Lenovo Premier Support",
            duration_months=36,
            start_date=p1.purchase_date,
            end_date=p1.purchase_date + timedelta(days=365 * 3),
            coverage_terms="3-Year Onsite & Accidental Damage Protection (Sample Demo Record).",
            support_contact="support@lenovo.com",
            is_verified=False,
        )
    )
    db.add(
        MaintenanceRecord(
            product_id=p1.id,
            user_id=demo_user.id,
            title="BIOS & Thermal Paste Inspection",
            maintenance_type="Firmware",
            performed_at=today - timedelta(days=45),
            provider="Authorized Service Center",
            cost=0.0,
            notes="Routine firmware update and fan dust cleaning.",
        )
    )
    add_passport_event(
        db,
        product_id=p1.id,
        actor_user_id=demo_user.id,
        event_type="purchase",
        title="Product Registered: Lenovo ThinkPad X1 Carbon Gen 12",
        description="Demo asset registered for lifecycle tracking.",
        event_date=datetime.combine(p1.purchase_date, datetime.min.time(), tzinfo=timezone.utc),
        is_verified=False,
        contains_sensitive_data=True,
    )
    add_passport_event(
        db,
        product_id=p1.id,
        actor_user_id=demo_user.id,
        event_type="maintenance",
        title="Maintenance: BIOS & Thermal Paste Inspection",
        description="Routine firmware update and fan dust cleaning.",
        event_date=datetime.now(timezone.utc) - timedelta(days=45),
        is_verified=False,
    )

    # Sample Product 2: Expiring soon warranty + 1 repair
    p2 = Product(
        product_uid="PRX-2026-DEMO0002",
        user_id=demo_user.id,
        name="WH-1000XM5 Wireless Headphones",
        brand="Sony",
        model_number="WH1000XM5/B",
        serial_number="SN-SONY-7721",
        category="Audio",
        purchase_date=today - timedelta(days=348),
        purchase_price=399.99,
        currency="USD",
        seller_name="Best Buy",
        invoice_number="BBY-992014",
        condition_status="Good",
        extraction_source="manual",
    )
    db.add(p2)
    db.flush()
    db.add(
        WarrantyDetail(
            product_id=p2.id,
            warranty_type="Manufacturer",
            provider="Sony Electronics",
            duration_months=12,
            start_date=p2.purchase_date,
            end_date=today + timedelta(days=17),
            coverage_terms="1-Year Limited Hardware Warranty (Sample Demo Record).",
            support_contact="1-800-222-7669",
            is_verified=False,
        )
    )
    db.add(
        RepairRecord(
            product_id=p2.id,
            user_id=demo_user.id,
            issue_description="Left earcup hinge creaking under normal wear.",
            repair_action="Hinge assembly tightened and cushion replaced.",
            repair_date=today - timedelta(days=90),
            service_provider="Sony Authorized Repair",
            cost=45.00,
            covered_by_warranty=False,
            severity="Minor",
            outcome="Resolved",
        )
    )
    add_passport_event(
        db,
        product_id=p2.id,
        actor_user_id=demo_user.id,
        event_type="purchase",
        title="Product Registered: Sony WH-1000XM5",
        description="Demo audio device registered.",
        event_date=datetime.combine(p2.purchase_date, datetime.min.time(), tzinfo=timezone.utc),
        is_verified=False,
        contains_sensitive_data=True,
    )

    # Sample Product 3: Older appliance, expired warranty, 2 repairs
    p3 = Product(
        product_uid="PRX-2026-DEMO0003",
        user_id=demo_user.id,
        name="Barista Express Espresso Machine",
        brand="Breville",
        model_number="BES870XL",
        serial_number="BRV-870-3319",
        category="Home & Kitchen",
        purchase_date=today - timedelta(days=1350),
        purchase_price=749.95,
        currency="USD",
        seller_name="Williams Sonoma",
        invoice_number="WS-442190",
        condition_status="Fair",
        extraction_source="manual",
    )
    db.add(p3)
    db.flush()
    db.add(
        WarrantyDetail(
            product_id=p3.id,
            warranty_type="Manufacturer",
            provider="Breville USA",
            duration_months=24,
            start_date=p3.purchase_date,
            end_date=p3.purchase_date + timedelta(days=730),
            coverage_terms="2-Year Limited Product Warranty (Expired Demo Record).",
            is_verified=False,
        )
    )
    db.add(
        RepairRecord(
            product_id=p3.id,
            user_id=demo_user.id,
            issue_description="Solenoid valve pressure drop during extraction.",
            repair_action="Replaced 3-way solenoid valve.",
            repair_date=today - timedelta(days=260),
            service_provider="Local Appliance Tech",
            cost=165.00,
            covered_by_warranty=False,
            severity="Moderate",
            outcome="Resolved",
        )
    )
    db.add(
        RepairRecord(
            product_id=p3.id,
            user_id=demo_user.id,
            issue_description="Steam wand gasket leak.",
            repair_action="Replaced steam assembly seal.",
            repair_date=today - timedelta(days=60),
            service_provider="Local Appliance Tech",
            cost=95.00,
            covered_by_warranty=False,
            severity="Minor",
            outcome="Resolved",
        )
    )
    db.add(
        WarrantyClaim(
            claim_number="CLM-2026-DEMO01",
            product_id=p2.id,
            user_id=demo_user.id,
            issue_summary="Intermittent USB-C charging port disconnect",
            issue_description="Charging LED flickers when cable moves slightly; tested with 2 original cables.",
            preliminary_eligibility="Potentially Eligible — Missing Documentation",
            eligibility_reason="Warranty is active, but proof-of-purchase receipt document has not been attached yet.",
            document_checklist=[
                {"item": "Proof of Purchase / Receipt", "present": False, "detail": "Upload receipt."},
                {"item": "Product Serial Number", "present": True, "detail": "Recorded: SN-SONY-7721"},
            ],
            claim_email_draft="Subject: Warranty Service Request – Sony WH-1000XM5\n\nDear Sony Electronics Support,\n...",
            status="Draft",
        )
    )

    db.flush()
    for p in (p1, p2, p3):
        db.refresh(p)
        sync_product_health(p)

    db.add(
        Alert(
            user_id=demo_user.id,
            product_id=p2.id,
            alert_type="warranty_expiry",
            severity="warning",
            title="Warranty Expiring Soon: Sony WH-1000XM5 Wireless Headphones",
            message="Recorded Manufacturer warranty expires in 17 day(s). Review coverage before expiry.",
            source_name="Prodexa Warranty Monitor",
        )
    )

    log_audit(
        db,
        action="DEMO_SEED_COMPLETED",
        resource_type="system",
        actor_user_id=demo_admin.id,
        actor_email=demo_admin.email,
        details="Seeded clearly labeled demo accounts and sample lifecycle records.",
    )
    db.commit()
