"""ORM model for PII and sensitivity classification results."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    Float,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.source_column import SourceColumn


class Classification(TimestampMixin, Base):
    """Rule-based PII and sensitivity classification without raw sensitive samples."""

    __tablename__ = "classifications"
    __table_args__ = (
        UniqueConstraint("scan_id", "column_id", name="uq_classifications_scan_column"),
        Index("ix_classifications_detected_type", "detected_type"),
        Index("ix_classifications_sensitivity_level", "sensitivity_level"),
    )

    classification_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    scan_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("scan_runs.scan_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    column_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("source_columns.column_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    detected_type: Mapped[str] = mapped_column(String(64), nullable=False)
    sensitivity_level: Mapped[str] = mapped_column(String(32), nullable=False)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    is_uncertain: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    requires_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    # Evidence contains counts, ratios, pattern names, and reasons — never raw values.
    evidence: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)

    column: Mapped[SourceColumn] = relationship(back_populates="classifications")
