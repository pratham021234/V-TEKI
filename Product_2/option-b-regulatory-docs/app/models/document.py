"""Document metadata and preserved raw source text model."""

from __future__ import annotations

from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Boolean, CheckConstraint, Date, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import VALID_ACCESS_LEVELS, VALID_DOCUMENT_TYPES
from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.document_section import DocumentSection
    from app.models.ingestion_run import IngestionRun
    from app.models.obligation import Obligation

_ACCESS_CHECK = f"access_level IN ({', '.join(repr(lvl) for lvl in VALID_ACCESS_LEVELS)})"
_DOC_TYPE_CHECK = f"document_type IN ({', '.join(repr(dt) for dt in VALID_DOCUMENT_TYPES)})"


class Document(Base):
    """Regulatory or internal policy source document."""

    __tablename__ = "documents"
    __table_args__ = (
        CheckConstraint(_ACCESS_CHECK, name="ck_documents_valid_access_level"),
        CheckConstraint(_DOC_TYPE_CHECK, name="ck_documents_valid_document_type"),
        CheckConstraint("length(trim(document_id)) > 0", name="ck_documents_nonempty_id"),
        CheckConstraint("length(trim(title)) > 0", name="ck_documents_nonempty_title"),
        CheckConstraint("length(content_hash) = 64", name="ck_documents_sha256_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    document_id: Mapped[str] = mapped_column(String(32), unique=True, nullable=False, index=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    document_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    issuing_authority: Mapped[str] = mapped_column(String(255), nullable=False)
    publication_date: Mapped[date] = mapped_column(Date, nullable=False)
    effective_date: Mapped[date] = mapped_column(Date, nullable=False)
    access_level: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    version: Mapped[str] = mapped_column(String(32), nullable=False)
    synthetic_source: Mapped[str] = mapped_column(String(64), nullable=False)
    is_adversarial: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source_path: Mapped[str] = mapped_column(String(500), nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    raw_content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, onupdate=utc_now
    )

    sections: Mapped[list[DocumentSection]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
        order_by="DocumentSection.sequence_order",
    )
    obligations: Mapped[list[Obligation]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )
    ingestion_runs: Mapped[list[IngestionRun]] = relationship(
        back_populates="document",
        cascade="all, delete-orphan",
    )

    def __repr__(self) -> str:
        return (
            f"<Document document_id={self.document_id!r} "
            f"access_level={self.access_level!r} version={self.version!r}>"
        )
