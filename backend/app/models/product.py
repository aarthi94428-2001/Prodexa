from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Float, Date, DateTime, Boolean, Text, ForeignKey, Index, CheckConstraint
)
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    product_uid = Column(String(64), unique=True, nullable=False, index=True)  # e.g., PRX-2026-XXXXXXXX
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    name = Column(String(200), nullable=False)
    brand = Column(String(120), nullable=False, index=True)
    model_number = Column(String(120), nullable=True)
    serial_number = Column(String(150), nullable=True, index=True)
    category = Column(String(80), nullable=False, default="Electronics", index=True)

    purchase_date = Column(Date, nullable=True)
    purchase_price = Column(Float, nullable=True)
    currency = Column(String(10), nullable=False, default="USD")
    seller_name = Column(String(180), nullable=True)
    invoice_number = Column(String(120), nullable=True)

    condition_status = Column(String(40), nullable=False, default="Good")  # Excellent, Good, Fair, Needs Repair
    notes = Column(Text, nullable=True)
    extraction_source = Column(String(32), nullable=False, default="manual")  # manual | ocr_ai | ocr_fallback

    # Passport sharing controls
    share_enabled = Column(Boolean, nullable=False, default=False)
    share_token = Column(String(64), unique=True, nullable=True, index=True)
    share_approved_at = Column(DateTime(timezone=True), nullable=True)

    # Cached health metrics (recomputed transparently via rule-based engine)
    health_score = Column(Integer, nullable=False, default=100)
    health_grade = Column(String(20), nullable=False, default="Healthy")

    is_archived = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    owner = relationship("User", back_populates="products")
    warranty = relationship("WarrantyDetail", back_populates="product", uselist=False, cascade="all, delete-orphan")
    documents = relationship("Document", back_populates="product", cascade="all, delete-orphan")
    passport_events = relationship("PassportEvent", back_populates="product", cascade="all, delete-orphan", order_by="PassportEvent.event_date.desc()")
    maintenance_records = relationship("MaintenanceRecord", back_populates="product", cascade="all, delete-orphan")
    repair_records = relationship("RepairRecord", back_populates="product", cascade="all, delete-orphan")
    claims = relationship("WarrantyClaim", back_populates="product", cascade="all, delete-orphan")
    alerts = relationship("Alert", back_populates="product", cascade="all, delete-orphan")
    transfers = relationship("OwnershipTransfer", back_populates="product", cascade="all, delete-orphan")

    __table_args__ = (
        CheckConstraint("purchase_price IS NULL OR purchase_price >= 0", name="ck_products_price_non_neg"),
        CheckConstraint("health_score >= 0 AND health_score <= 100", name="ck_products_health_range"),
        Index("ix_products_user_category", "user_id", "category"),
    )
