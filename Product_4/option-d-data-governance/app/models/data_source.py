"""ORM models for registered data sources and scan execution runs."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base, TimestampMixin, utc_now

if TYPE_CHECKING:
    from app.models.finding import PolicyFinding
    from app.models.source_column import SourceColumn


class DataSource(TimestampMixin, Base):
    """Registered data source metadata (never stores raw dataset rows)."""

    __tablename__ = "data_sources"
    __table_args__ = (
        Index("ix_data_sources_access_level", "access_level"),
        Index("ix_data_sources_scan_status", "scan_status"),
    )

    source_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_name: Mapped[str] = mapped_column(String(200), nullable=False)
    source_type: Mapped[str] = mapped_column(String(32), nullable=False, default="CSV")
    file_path: Mapped[str] = mapped_column(String(512), nullable=False, unique=True)
    owner: Mapped[str | None] = mapped_column(String(200), nullable=True)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    access_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    business_purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scan_status: Mapped[str] = mapped_column(String(32), nullable=False, default="PENDING")
    last_scanned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    scan_runs: Mapped[list[ScanRun]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
    )
    columns: Mapped[list[SourceColumn]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
    )
    findings: Mapped[list[PolicyFinding]] = relationship(
        back_populates="source",
        cascade="all, delete-orphan",
    )


class ScanRun(TimestampMixin, Base):
    """Execution record for a single metadata discovery, profiling, and scan run."""

    __tablename__ = "scan_runs"
    __table_args__ = (
        UniqueConstraint("source_id", "scan_version", name="uq_scan_runs_source_version"),
        Index("ix_scan_runs_source_status", "source_id", "status"),
    )

    scan_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("data_sources.source_id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    scan_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="STARTED")
    file_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    row_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    column_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    findings_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=utc_now,
        nullable=False,
    )
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    source: Mapped[DataSource] = relationship(back_populates="scan_runs")
