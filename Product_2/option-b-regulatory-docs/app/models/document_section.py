"""DocumentSection model preserving exact source text and character offsets."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.citation import Citation
    from app.models.document import Document
    from app.models.obligation import Obligation


class DocumentSection(Base):
    """Numbered clause or section extracted from a source document."""

    __tablename__ = "document_sections"
    __table_args__ = (
        UniqueConstraint("document_id", "section_number", name="uq_sections_doc_number"),
        UniqueConstraint("section_ref", name="uq_sections_ref"),
        CheckConstraint("sequence_order >= 0", name="ck_sections_nonneg_order"),
        CheckConstraint("start_offset >= 0", name="ck_sections_nonneg_start"),
        CheckConstraint("end_offset > start_offset", name="ck_sections_valid_span"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    section_ref: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    section_number: Mapped[str] = mapped_column(String(32), nullable=False)
    heading: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    sequence_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Zero-based, start-inclusive, end-exclusive character offsets into Document.raw_content.
    start_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    end_offset: Mapped[int] = mapped_column(Integer, nullable=False)
    source_text: Mapped[str] = mapped_column(Text, nullable=False)
    # Optional body-only span inside [start_offset, end_offset) for clause-level extraction.
    body_start_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    body_end_offset: Mapped[int | None] = mapped_column(Integer, nullable=True)
    body_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)

    document: Mapped[Document] = relationship(back_populates="sections")
    obligations: Mapped[list[Obligation]] = relationship(
        back_populates="section",
        cascade="all, delete-orphan",
    )
    citations: Mapped[list[Citation]] = relationship(back_populates="section")

    def __repr__(self) -> str:
        return f"<DocumentSection ref={self.section_ref!r} span=[{self.start_offset},{self.end_offset})>"
