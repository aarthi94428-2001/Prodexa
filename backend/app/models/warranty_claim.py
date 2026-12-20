from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Text, Boolean, ForeignKey, JSON, Index
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class WarrantyClaim(Base):
    __tablename__ = "warranty_claims"

    id = Column(Integer, primary_key=True, index=True)
    claim_number = Column(String(64), unique=True, nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)

    issue_summary = Column(String(255), nullable=False)
    issue_description = Column(Text, nullable=False)
    issue_date = Column(DateTime(timezone=True), nullable=True)

    preliminary_eligibility = Column(String(64), nullable=False, default="Needs Review")
    eligibility_reason = Column(Text, nullable=True)
    document_checklist = Column(JSON, nullable=True)
    claim_email_draft = Column(Text, nullable=True)

    status = Column(String(32), nullable=False, default="Draft", index=True)  # Draft, Submitted, Under Review, Approved, Rejected, Resolved
    admin_notes = Column(Text, nullable=True)
    submitted_at = Column(DateTime(timezone=True), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    is_flagged = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow)

    product = relationship("Product", back_populates="claims")
    user = relationship("User", back_populates="claims")
    status_history = relationship(
        "ClaimStatusHistory",
        back_populates="claim",
        cascade="all, delete-orphan",
        order_by="ClaimStatusHistory.created_at.asc(), ClaimStatusHistory.id.asc()",
    )

    __table_args__ = (
        Index("ix_claims_user_status", "user_id", "status"),
    )
