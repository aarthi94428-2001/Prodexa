from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Boolean, Text, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Alert(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True)

    alert_type = Column(String(48), nullable=False, index=True)  # warranty_expiry, maintenance_due, recall, claim_update
    severity = Column(String(24), nullable=False, default="info")  # info, warning, urgent
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)
    trigger_date = Column(DateTime(timezone=True), nullable=True, index=True)
    remind_days_before = Column(Integer, nullable=True)

    is_read = Column(Boolean, nullable=False, default=False, index=True)
    is_dismissed = Column(Boolean, nullable=False, default=False)
    source_name = Column(String(120), nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="alerts")
    product = relationship("Product", back_populates="alerts")

    __table_args__ = (
        Index("ix_alerts_user_unread", "user_id", "is_read", "is_dismissed"),
    )
