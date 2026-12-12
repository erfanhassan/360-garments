import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column


def generate_uuid() -> str:
    return str(uuid.uuid4())


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False
    )


class TenantMixin:
    factory_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("factories.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class RemarksExtractedMixin:
    """Structured fields extracted automatically from free-text RMKS / Remarks columns."""
    remarks: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    extracted_shipped_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extracted_reject_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    extracted_rewash_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_subcontract: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    date_warning: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    ingestion_log_id: Mapped[Optional[str]] = mapped_column(
        String(36), ForeignKey("ingestion_logs.id", ondelete="SET NULL"), nullable=True, index=True
    )
