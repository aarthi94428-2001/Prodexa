from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Boolean, Text, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class OwnershipTransfer(Base):
    __tablename__ = "ownership_transfers"

    id = Column(Integer, primary_key=True, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    from_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    to_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)

    from_owner_name = Column(String(150), nullable=False)
    to_owner_name = Column(String(150), nullable=False)
    to_owner_email = Column(String(255), nullable=True)  # Hidden in public passport view
    transfer_date = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    accepted_at = Column(DateTime(timezone=True), nullable=True)
    responded_at = Column(DateTime(timezone=True), nullable=True)
    transfer_notes = Column(Text, nullable=True)
    status = Column(String(32), nullable=False, default="Pending")  # Pending, Accepted, Rejected, Cancelled, Completed
    is_verified = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    product = relationship("Product", back_populates="transfers")

    __table_args__ = (
        Index("ix_transfers_to_user_status", "to_user_id", "status"),
        Index("ix_transfers_product_status", "product_id", "status"),
    )
