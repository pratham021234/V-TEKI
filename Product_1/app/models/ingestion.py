"""Ingestion run history and quarantine record ORM models."""

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class IngestionRun(Base):
    __tablename__ = "ingestion_runs"

    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    triggered_by: Mapped[str] = mapped_column(String(128), nullable=False)
    source_dir: Mapped[str] = mapped_column(String(512), nullable=False)
    started_at: Mapped[str] = mapped_column(String(32), nullable=False)
    completed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    summary_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)


class QuarantineRecord(Base):
    __tablename__ = "quarantine_records"
    __table_args__ = (
        Index("ix_quarantine_source_reason", "source_file", "reason_code"),
        Index("ix_quarantine_run_id", "ingestion_run_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    source_file: Mapped[str] = mapped_column(String(128), nullable=False)
    source_row: Mapped[int | None] = mapped_column(Integer, nullable=True)
    record_type: Mapped[str] = mapped_column(String(64), nullable=False)
    raw_payload: Mapped[str] = mapped_column(Text, nullable=False)
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    reason_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    quarantined_at: Mapped[str] = mapped_column(String(32), nullable=False)
    ingestion_run_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("ingestion_runs.run_id", ondelete="RESTRICT"), nullable=False
    )
