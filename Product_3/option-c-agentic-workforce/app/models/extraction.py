"""ORM model for structured fields extracted from an employee request."""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    Numeric,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import REQUEST_CATEGORIES, sql_in_clause
from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.request import Request


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RequestExtraction(Base):
    """Stores structured extraction results linked to a persisted Request."""

    __tablename__ = "request_extractions"
    __table_args__ = (
        CheckConstraint(
            f"category IS NULL OR category IN {sql_in_clause(REQUEST_CATEGORIES)}",
            name="ck_request_extractions_category_valid",
        ),
        CheckConstraint(
            "amount IS NULL OR amount >= 0",
            name="ck_request_extractions_amount_nonnegative",
        ),
        CheckConstraint(
            "leave_start_date IS NULL OR leave_end_date IS NULL "
            "OR leave_end_date >= leave_start_date",
            name="ck_request_extractions_leave_dates_valid",
        ),
        CheckConstraint(
            "leave_duration IS NULL OR leave_duration > 0",
            name="ck_request_extractions_leave_duration_positive",
        ),
        CheckConstraint(
            "confidence IS NULL OR (confidence >= 0.0 AND confidence <= 1.0)",
            name="ck_request_extractions_confidence_range",
        ),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("requests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    category: Mapped[Optional[str]] = mapped_column(
        String(32),
        nullable=True,
        index=True,
    )
    amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    currency: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
    )
    system_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    leave_start_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    leave_end_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    leave_duration: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    equipment_type: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    requires_review: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        index=True,
    )
    missing_fields: Mapped[list[str]] = mapped_column(
        JSON,
        nullable=False,
        default=list,
    )
    extracted_data: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )

    request: Mapped["Request"] = relationship(
        "Request",
        back_populates="extractions",
        foreign_keys=[request_id],
    )

    def __repr__(self) -> str:
        return (
            f"RequestExtraction(id={self.id!r}, request_id={self.request_id!r}, "
            f"category={self.category!r}, requires_review={self.requires_review!r})"
        )
