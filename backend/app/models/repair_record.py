from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Text, Boolean, ForeignKey, CheckConstraint
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class RepairRecord(Base):
    __tablename__ = "repair_records"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    issue_description = Column(Text, nullable=False)
    repair_action = Column(Text, nullable=True)
    repair_date = Column(Date, nullable=False, index=True)
    service_provider = Column(String(160), nullable=True)
    cost = Column(Float, nullable=False, default=0.0)
    covered_by_warranty = Column(Boolean, nullable=False, default=False)
    severity = Column(String(32), nullable=False, default="Moderate")  # Minor, Moderate, Major, Critical
    outcome = Column(String(64), nullable=False, default="Resolved")  # Resolved, Ongoing, Unresolved
    is_verified = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    product = relationship("Product", back_populates="repair_records")

    __table_args__ = (
        CheckConstraint("cost >= 0", name="ck_repair_cost_non_neg"),
    )
