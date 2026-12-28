"""Obligation model for the persistent mandatory obligation register.

Database-level constraints strictly permit only mandatory obligation types
(``requirement`` and ``prohibition``). Permissions, guidance, and uncertain
statements remain inspectable in the Phase 3 extraction output artifact and
never enter the mandatory register table.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import (
    MANDATORY_OBLIGATION_TYPES,
    VALID_REVIEW_STATUSES,
    ConfidenceLevel,
    DeadlineKind,
)
from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.document import Document
    from app.models.document_section import DocumentSection
    from app.models.user import User

_MANDATORY_TYPE_CHECK = (
    f"obligation_type IN ({', '.join(repr(t) for t in MANDATORY_OBLIGATION_TYPES)})"
)
_REVIEW_CHECK = f"review_status IN ({', '.join(repr(s) for s in VALID_REVIEW_STATUSES)})"
_CONF_LEVEL_CHECK = (
    f"confidence_level IS NULL OR confidence_level IN "
    f"({', '.join(repr(c.value) for c in ConfidenceLevel)})"
)
_DEADLINE_TYPE_CHECK = (
    f"deadline_type IS NULL OR deadline_type IN "
    f"({', '.join(repr(d.value) for d in DeadlineKind)})"
)


class Obligation(Base):
    """Persisted mandatory obligation linked to an exact verifiable source span."""

    __tablename__ = "obligations"
    __table_args__ = (
        UniqueConstraint("obligation_id", name="uq_obligations_obligation_id"),
        UniqueConstraint("statement_id", name="uq_obligations_statement_id"),
        UniqueConstraint(
            "document_id",
            "section_ref",
            "start_offset",
            "end_offset",
            "document_content_hash",
            name="uq_obligations_source_span_version",
        ),
        CheckConstraint(_MANDATORY_TYPE_CHECK, name="ck_obligations_valid_type"),
        CheckConstraint(_REVIEW_CHECK, name="ck_obligations_valid_review_status"),
        CheckConstraint(_CONF_LEVEL_CHECK, name="ck_obligations_valid_confidence_level"),
        CheckConstraint(_DEADLINE_TYPE_CHECK, name="ck_obligations_valid_deadline_type"),
        CheckConstraint(
            "confidence >= 0.0 AND confidence <= 1.0",
            name="ck_obligations_confidence_range",
        ),
        CheckConstraint("start_offset >= 0", name="ck_obligations_nonneg_start"),
        CheckConstraint("end_offset > start_offset", name="ck_obligations_valid_span"),
        CheckConstraint("length(document_content_hash) = 64", name="ck_obligations_sha256_hash"),
        CheckConstraint("length(trim(wording)) > 0", name="ck_obligations_nonempty_wording"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    obligation_id: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    statement_id: Mapped[str | None] = mapped_column(String(80), nullable=True, index=True)
    document_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_ref: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("document_sections.section_ref", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    obligation_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    wording: Mapped[str] = mapped_column(Text, nullable=False)
    normalized_summary: Mapped[str] = mapped_column(Text, nullable=False)
    deadline_text: Mapped[str | None] = mapped_column(String(255), nullable=True)
    deadline_type: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    deadline_normalized_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    additional_deadlines_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    confidence: Mapped[float] = mapped_column(Float, nullable=False)
    confidence_level: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    uncertainty_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    review_status: Mapped[str] = mapped_column(
        String(24), nullable=False, default="pending", index=True
    )
    reviewed_by: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    revision_review_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    document_content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Zero-based, start-inclusive, end-exclusive offsets into Document.raw_content.
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    document: Mapped[Document] = relationship(back_populates="obligations")
    section: Mapped[DocumentSection] = relationship(back_populates="obligations")
    reviewer: Mapped[User | None] = relationship(foreign_keys=[reviewed_by])

    def __repr__(self) -> str:
        return (
            f"<Obligation obligation_id={self.obligation_id!r} "
            f"type={self.obligation_type!r} review_status={self.review_status!r}>"
        )
