from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Text, Boolean, ForeignKey, CheckConstraint
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class MaintenanceRecord(Base):
    __tablename__ = "maintenance_records"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    title = Column(String(180), nullable=False)
    maintenance_type = Column(String(64), nullable=False, default="Routine")  # Routine, Cleaning, Calibration, Firmware, Inspection
    performed_at = Column(Date, nullable=False, index=True)
    next_due_date = Column(Date, nullable=True)
    provider = Column(String(150), nullable=True)
    cost = Column(Float, nullable=True)
    notes = Column(Text, nullable=True)
    is_verified = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    product = relationship("Product", back_populates="maintenance_records")

    __table_args__ = (
        CheckConstraint("cost IS NULL OR cost >= 0", name="ck_maintenance_cost_non_neg"),
    )
