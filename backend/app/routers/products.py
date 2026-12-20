import calendar
from datetime import date, datetime, timezone
from typing import List, Optional
import uuid
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload, selectinload

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.document import Document
from app.models.product import Product
from app.models.user import User
from app.models.warranty import WarrantyDetail
from app.schemas.product import (
    ProductCreate,
    ProductUpdate,
    ProductResponse,
    ProductDetailResponse,
    WarrantyResponse,
)
from app.services.alert_service import sync_warranty_expiry_alerts_for_user
from app.services.audit_service import log_audit
from app.services.health_score_service import compute_product_health, sync_product_health
from app.services.passport_service import add_passport_event
from app.services.storage_service import delete_stored_file
from app.services.verification_guard_service import assess_product_sample_or_demo

router = APIRouter(prefix="/products", tags=["Products"])


def _add_months(start: date, months: int) -> date:
    month_idx = start.month - 1 + months
    year = start.year + month_idx // 12
    month = month_idx % 12 + 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


def _compute_warranty_status(warranty: Optional[WarrantyDetail]) -> tuple[str, Optional[int]]:
    if not warranty or not warranty.end_date:
        return "Unknown", None
    days_left = (warranty.end_date - date.today()).days
    if days_left < 0:
        return "Expired", days_left
    if days_left <= 30:
        return "Expiring Soon", days_left
    return "Active", days_left


def serialize_product(product: Product) -> ProductResponse:
    w_resp = None
    if product.warranty:
        w_status, days_left = _compute_warranty_status(product.warranty)
        w_resp = WarrantyResponse(
            id=product.warranty.id,
            product_id=product.warranty.product_id,
            warranty_type=product.warranty.warranty_type,
            provider=product.warranty.provider,
            duration_months=product.warranty.duration_months,
            start_date=product.warranty.start_date,
            end_date=product.warranty.end_date,
            coverage_terms=product.warranty.coverage_terms,
            exclusions=product.warranty.exclusions,
            support_contact=product.warranty.support_contact,
            is_verified=product.warranty.is_verified,
            status=w_status,
            days_remaining=days_left,
        )

    return ProductResponse(
        id=product.id,
        product_uid=product.product_uid,
        user_id=product.user_id,
        name=product.name,
        brand=product.brand,
        model_number=product.model_number,
        serial_number=product.serial_number,
        category=product.category,
        purchase_date=product.purchase_date,
        purchase_price=product.purchase_price,
        currency=product.currency,
        seller_name=product.seller_name,
        invoice_number=product.invoice_number,
        condition_status=product.condition_status,
        notes=product.notes,
        extraction_source=product.extraction_source,
        share_enabled=product.share_enabled,
        share_token=product.share_token,
        health_score=product.health_score,
        health_grade=product.health_grade,
        is_archived=product.is_archived,
        is_sample_or_demo=assess_product_sample_or_demo(
            product,
            owner=getattr(product, "owner", None),
            documents=list(product.documents or []),
        )[0],
        sample_or_demo_reason=assess_product_sample_or_demo(
            product,
            owner=getattr(product, "owner", None),
            documents=list(product.documents or []),
        )[1],
        created_at=product.created_at,
        updated_at=product.updated_at,
        warranty=w_resp,
    )


def get_owned_product(db: Session, product_id: int, user: User) -> Product:
    product = (
        db.query(Product)
        .options(
            joinedload(Product.owner),
            joinedload(Product.warranty),
            joinedload(Product.repair_records),
            joinedload(Product.maintenance_records),
            joinedload(Product.claims),
            joinedload(Product.documents),
        )
        .filter(Product.id == product_id)
        .first()
    )
    if not product:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Product not found.")
    if product.user_id != user.id and user.role != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="You do not have permission to access this product.")
    return product


@router.get("", response_model=List[ProductResponse])
def list_products(
    search: Optional[str] = Query(default=None),
    category: Optional[str] = Query(default=None),
    warranty_status: Optional[str] = Query(default=None),
    include_archived: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = (
        db.query(Product)
        .options(
            joinedload(Product.owner),
            joinedload(Product.warranty),
            selectinload(Product.documents),
        )
        .filter(Product.user_id == current_user.id)
    )
    if not include_archived:
        query = query.filter(Product.is_archived == False)
    if category and category != "All":
        query = query.filter(Product.category == category)
    if search:
        pattern = f"%{search.strip()}%"
        query = query.filter(
            (Product.name.ilike(pattern))
            | (Product.brand.ilike(pattern))
            | (Product.model_number.ilike(pattern))
            | (Product.serial_number.ilike(pattern))
            | (Product.product_uid.ilike(pattern))
        )

    products = query.order_by(Product.created_at.desc()).all()
    results = [serialize_product(p) for p in products]
    if warranty_status and warranty_status != "All":
        results = [r for r in results if (r.warranty and r.warranty.status == warranty_status) or (not r.warranty and warranty_status == "Unknown")]
    return results


@router.post("", response_model=ProductDetailResponse, status_code=status.HTTP_201_CREATED)
def create_product(
    payload: ProductCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name_clean = payload.name.strip()
    brand_clean = payload.brand.strip()
    serial_clean = payload.serial_number.strip() if payload.serial_number else None
    invoice_clean = payload.invoice_number.strip() if payload.invoice_number else None

    # Prevent accidental duplicate registration from re-scanning the same document, serial, or invoice
    linked_doc = None
    if payload.document_id:
        linked_doc = (
            db.query(Document)
            .filter(Document.id == payload.document_id, Document.user_id == current_user.id)
            .first()
        )
        if not linked_doc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Referenced document not found.")
        if linked_doc.product_id is not None:
            existing_doc_prod = db.query(Product).filter(Product.id == linked_doc.product_id).first()
            if existing_doc_prod:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"This document is already linked to product {existing_doc_prod.product_uid} ({existing_doc_prod.brand} {existing_doc_prod.name}).",
                )

    if serial_clean:
        dup_serial = (
            db.query(Product)
            .filter(
                Product.user_id == current_user.id,
                Product.is_archived == False,
                func.lower(Product.brand) == brand_clean.lower(),
                func.lower(Product.serial_number) == serial_clean.lower(),
            )
            .first()
        )
        if dup_serial:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"A product with serial number '{serial_clean}' is already registered as {dup_serial.product_uid}.",
            )

    if invoice_clean:
        dup_invoice_q = db.query(Product).filter(
            Product.user_id == current_user.id,
            Product.is_archived == False,
            func.lower(Product.brand) == brand_clean.lower(),
            func.lower(Product.name) == name_clean.lower(),
            func.lower(Product.invoice_number) == invoice_clean.lower(),
        )
        if serial_clean:
            dup_invoice_q = dup_invoice_q.filter(
                (Product.serial_number == None) | (func.lower(Product.serial_number) == serial_clean.lower())
            )
        dup_invoice = dup_invoice_q.first()
        if dup_invoice:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"This invoice ({invoice_clean}) for {brand_clean} {name_clean} is already registered as {dup_invoice.product_uid}.",
            )

    uid = f"PRX-{datetime.now(timezone.utc).year}-{uuid.uuid4().hex[:8].upper()}"

    product = Product(
        product_uid=uid,
        user_id=current_user.id,
        name=name_clean,
        brand=brand_clean,
        model_number=payload.model_number.strip() if payload.model_number else None,
        serial_number=serial_clean,
        category=payload.category.strip() if payload.category else "Electronics",
        purchase_date=payload.purchase_date,
        purchase_price=payload.purchase_price,
        currency=payload.currency or "USD",
        seller_name=payload.seller_name.strip() if payload.seller_name else None,
        invoice_number=invoice_clean,
        condition_status=payload.condition_status or "Good",
        notes=payload.notes,
        extraction_source=payload.extraction_source or "manual",
    )
    db.add(product)
    db.flush()

    if linked_doc:
        linked_doc.product_id = product.id

    # Create warranty record if provided
    if payload.warranty:
        w_in = payload.warranty
        start_d = w_in.start_date or payload.purchase_date
        end_d = w_in.end_date
        if not end_d and start_d and w_in.duration_months is not None:
            end_d = _add_months(start_d, w_in.duration_months)

        warranty = WarrantyDetail(
            product_id=product.id,
            warranty_type=w_in.warranty_type or "Manufacturer",
            provider=w_in.provider or product.brand,
            duration_months=w_in.duration_months,
            start_date=start_d,
            end_date=end_d,
            coverage_terms=w_in.coverage_terms,
            exclusions=w_in.exclusions,
            support_contact=w_in.support_contact,
            is_verified=False,  # User-entered warranty starts unverified until document/admin verification
        )
        db.add(warranty)
        db.flush()

    # Create initial Digital Product Passport events
    has_proof = linked_doc is not None
    add_passport_event(
        db,
        product_id=product.id,
        actor_user_id=current_user.id,
        event_type="purchase",
        title=f"Product Registered: {product.brand} {product.name}",
        description=(
            f"Registered via {product.extraction_source}. "
            + (f"Seller: {product.seller_name}." if product.seller_name else "Seller not specified.")
        ),
        event_date=(
            datetime.combine(product.purchase_date, datetime.min.time(), tzinfo=timezone.utc)
            if product.purchase_date
            else datetime.now(timezone.utc)
        ),
        is_verified=False,
        contains_sensitive_data=bool(product.invoice_number or product.purchase_price),
    )

    if linked_doc:
        add_passport_event(
            db,
            product_id=product.id,
            actor_user_id=current_user.id,
            event_type="document",
            title=f"Receipt / Document Uploaded: {linked_doc.original_filename}",
            description=f"Document stored ({linked_doc.storage_provider}). OCR status: {linked_doc.ocr_status}.",
            is_verified=linked_doc.is_verified,
            verification_source="Uploaded Document" if linked_doc.is_verified else None,
            contains_sensitive_data=True,
        )

    if payload.warranty:
        add_passport_event(
            db,
            product_id=product.id,
            actor_user_id=current_user.id,
            event_type="warranty",
            title=f"Warranty Recorded ({payload.warranty.warranty_type})",
            description=(
                f"Coverage through {product.warranty.end_date.isoformat()}."
                if product.warranty and product.warranty.end_date
                else "Warranty details recorded without a fixed end date."
            ),
            is_verified=False,
        )

    db.flush()
    db.refresh(product)
    breakdown = sync_product_health(product)

    log_audit(
        db,
        action="PRODUCT_CREATED",
        resource_type="product",
        resource_id=str(product.id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Created product {product.product_uid} ({product.brand} {product.name}).",
    )
    db.commit()
    db.refresh(product)

    sync_warranty_expiry_alerts_for_user(db, current_user.id)

    base = serialize_product(product)
    return ProductDetailResponse(
        **base.model_dump(),
        health_breakdown=breakdown,
        documents_count=1 if has_proof else 0,
        repairs_count=0,
        maintenance_count=0,
        claims_count=0,
    )


@router.get("/{product_id}", response_model=ProductDetailResponse)
def get_product_detail(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    breakdown = sync_product_health(product)
    db.commit()

    base = serialize_product(product)
    return ProductDetailResponse(
        **base.model_dump(),
        health_breakdown=breakdown,
        documents_count=len(product.documents or []),
        repairs_count=len(product.repair_records or []),
        maintenance_count=len(product.maintenance_records or []),
        claims_count=len(product.claims or []),
    )


@router.patch("/{product_id}", response_model=ProductDetailResponse)
def update_product(
    product_id: int,
    payload: ProductUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    data = payload.model_dump(exclude_unset=True, exclude={"warranty"})
    for field, value in data.items():
        setattr(product, field, value)

    if payload.warranty is not None:
        w_in = payload.warranty
        start_d = w_in.start_date or product.purchase_date
        end_d = w_in.end_date
        if not end_d and start_d and w_in.duration_months is not None:
            end_d = _add_months(start_d, w_in.duration_months)

        if product.warranty:
            product.warranty.warranty_type = w_in.warranty_type
            product.warranty.provider = w_in.provider or product.warranty.provider
            product.warranty.duration_months = w_in.duration_months
            product.warranty.start_date = start_d
            product.warranty.end_date = end_d
            product.warranty.coverage_terms = w_in.coverage_terms
            product.warranty.exclusions = w_in.exclusions
            product.warranty.support_contact = w_in.support_contact
        else:
            db.add(
                WarrantyDetail(
                    product_id=product.id,
                    warranty_type=w_in.warranty_type,
                    provider=w_in.provider or product.brand,
                    duration_months=w_in.duration_months,
                    start_date=start_d,
                    end_date=end_d,
                    coverage_terms=w_in.coverage_terms,
                    exclusions=w_in.exclusions,
                    support_contact=w_in.support_contact,
                    is_verified=False,
                )
            )
            db.flush()

    db.flush()
    db.refresh(product)
    breakdown = sync_product_health(product)

    log_audit(
        db,
        action="PRODUCT_UPDATED",
        resource_type="product",
        resource_id=str(product.id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Updated product {product.product_uid}.",
    )
    db.commit()
    db.refresh(product)

    sync_warranty_expiry_alerts_for_user(db, product.user_id)
    base = serialize_product(product)
    return ProductDetailResponse(
        **base.model_dump(),
        health_breakdown=breakdown,
        documents_count=len(product.documents or []),
        repairs_count=len(product.repair_records or []),
        maintenance_count=len(product.maintenance_records or []),
        claims_count=len(product.claims or []),
    )


@router.delete("/{product_id}", status_code=status.HTTP_200_OK)
def delete_product(
    product_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    product = get_owned_product(db, product_id, current_user)
    docs = list(product.documents or [])
    uid = product.product_uid

    for doc in docs:
        delete_stored_file(doc.storage_provider, doc.storage_key, doc.mime_type)

    db.delete(product)
    log_audit(
        db,
        action="PRODUCT_DELETED",
        resource_type="product",
        resource_id=str(product_id),
        actor_user_id=current_user.id,
        actor_email=current_user.email,
        details=f"Deleted product {uid}.",
    )
    db.commit()
    return {"message": f"Product {uid} deleted successfully."}
