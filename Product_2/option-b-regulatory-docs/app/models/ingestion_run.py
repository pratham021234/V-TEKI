"""IngestionRun model tracking document processing runs and outcomes."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import VALID_INGESTION_STATUSES
from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.document import Document

_STATUS_CHECK = f"status IN ({', '.join(repr(s) for s in VALID_INGESTION_STATUSES)})"


class IngestionRun(Base):
    """Audit record of a document ingestion attempt and its extraction metrics."""

    __tablename__ = "ingestion_runs"
    __table_args__ = (
        CheckConstraint(_STATUS_CHECK, name="ck_ingestion_runs_valid_status"),
        CheckConstraint("sections_extracted >= 0", name="ck_ingestion_runs_nonneg_sections"),
        CheckConstraint("obligations_extracted >= 0", name="ck_ingestion_runs_nonneg_obligations"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    run_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    document_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("documents.document_id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    source_path: Mapped[str] = mapped_column(String(500), nullable=False)
    content_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    outcome: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    sections_extracted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    obligations_extracted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=utc_now)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    document: Mapped[Document | None] = relationship(back_populates="ingestion_runs")

    def __repr__(self) -> str:
        return f"<IngestionRun run_id={self.run_id!r} status={self.status!r}>"
