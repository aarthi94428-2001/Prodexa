from datetime import datetime, timezone
from sqlalchemy import Column, Integer, String, DateTime, Boolean, Text, ForeignKey, Index
from sqlalchemy.orm import relationship
from app.db.database import Base


def utcnow():
    return datetime.now(timezone.utc)


class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id = Column(Integer, ForeignKey("products.id", ondelete="CASCADE"), nullable=True, index=True)

    doc_type = Column(String(48), nullable=False, default="receipt")  # receipt, warranty_card, repair_invoice, manual, other
    original_filename = Column(String(255), nullable=False)
    mime_type = Column(String(120), nullable=False)
    file_size_bytes = Column(Integer, nullable=False)

    storage_provider = Column(String(32), nullable=False, default="local")  # cloudinary | local
    storage_key = Column(String(500), nullable=False)  # public_id or relative local path
    storage_url = Column(String(1000), nullable=True)  # private/internal reference, never exposed in public passport

    ocr_text = Column(Text, nullable=True)
    ocr_status = Column(String(32), nullable=False, default="pending")  # pending, completed, failed, skipped
    is_verified = Column(Boolean, nullable=False, default=False)

    created_at = Column(DateTime(timezone=True), nullable=False, default=utcnow)

    user = relationship("User", back_populates="documents")
    product = relationship("Product", back_populates="documents")

    __table_args__ = (
        Index("ix_documents_user_product", "user_id", "product_id"),
    )
