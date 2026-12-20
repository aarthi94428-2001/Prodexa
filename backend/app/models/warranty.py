from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Date, DateTime, Text, Boolean, ForeignKey, CheckConstraint
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class WarrantyDetail(Base):
    __tablename__ = "warranty_details"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)

    warranty_type = Column(String(64), nullable=False, default="Manufacturer")  # Manufacturer, Extended, Seller, None
    provider = Column(String(150), nullable=True)
    duration_months = Column(Integer, nullable=True)
    start_date = Column(Date, nullable=True)
    end_date = Column(Date, nullable=True, index=True)
    coverage_terms = Column(Text, nullable=True)
    exclusions = Column(Text, nullable=True)
    support_contact = Column(String(180), nullable=True)
    is_verified = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    product = relationship("Product", back_populates="warranty")

    __table_args__ = (
        CheckConstraint("duration_months IS NULL OR duration_months >= 0", name="ck_warranty_duration_non_neg"),
    )
