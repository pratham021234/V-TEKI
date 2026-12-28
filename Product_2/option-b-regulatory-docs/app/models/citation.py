"""Citation model linking grounded answers to verified exact source spans."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.document_section import DocumentSection
    from app.models.question import Answer


class Citation(Base):
    """Evidence citation supporting a grounded answer claim."""

    __tablename__ = "citations"
    __table_args__ = (
        CheckConstraint("start_offset >= 0", name="ck_citations_nonneg_start"),
        CheckConstraint("end_offset > start_offset", name="ck_citations_valid_span"),
        CheckConstraint("length(document_content_hash) = 64", name="ck_citations_sha256_hash"),
        CheckConstraint("length(trim(quoted_text)) > 0", name="ck_citations_nonempty_quote"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    citation_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    answer_id: Mapped[str] = mapped_column(
        String(48),
        ForeignKey("answers.answer_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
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
    # Zero-based, start-inclusive, end-exclusive character offsets into Document.raw_content.
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    quoted_text: Mapped[str] = mapped_column(Text, nullable=False)
    document_content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    is_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    answer: Mapped[Answer] = relationship(back_populates="citations")
    section: Mapped[DocumentSection] = relationship(back_populates="citations")

    def __repr__(self) -> str:
        return (
            f"<Citation citation_id={self.citation_id!r} "
            f"section_ref={self.section_ref!r} verified={self.is_verified}>"
        )
