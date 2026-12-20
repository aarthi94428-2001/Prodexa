from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Boolean, Text, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class PassportEvent(Base):
    __tablename__ = "passport_events"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    event_type = Column(String(48), nullable=False, index=True)  # purchase, warranty, document, maintenance, repair, claim, ownership_transfer, verification
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    event_date = Column(DateTime(timezone=True), nullable=False, default=utcnow, index=True)

    # Only verified records should be marked verified
    is_verified = Column(Boolean, nullable=False, default=False)
    verification_source = Column(String(150), nullable=True)
    contains_sensitive_data = Column(Boolean, nullable=False, default=False)
    metadata_json = Column(JSON, nullable=True)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    product = relationship("Product", back_populates="passport_events")

    __table_args__ = (
        Index("ix_passport_events_product_date", "product_id", "event_date"),
    )
