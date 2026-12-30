"""ORM models for discovered column metadata and aggregate profiling statistics."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.classification import Classification
    from app.models.data_source import DataSource


class SourceColumn(TimestampMixin, Base):
    """Discovered column schema entry belonging to a registered data source."""

    __tablename__ = "source_columns"
    __table_args__ = (
        UniqueConstraint("source_id", "column_name", name="uq_source_columns_source_name"),
        Index("ix_source_columns_source_id", "source_id"),
    )

    column_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("data_sources.source_id", ondelete="CASCADE"),
        nullable=False,
    )
    column_name: Mapped[str] = mapped_column(String(200), nullable=False)
    ordinal_position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    inferred_data_type: Mapped[str | None] = mapped_column(String(64), nullable=True)

    source: Mapped[DataSource] = relationship(back_populates="columns")
    profiles: Mapped[list[ColumnProfile]] = relationship(
        back_populates="column",
        cascade="all, delete-orphan",
    )
    classifications: Mapped[list[Classification]] = relationship(
        back_populates="column",
        cascade="all, delete-orphan",
    )


class ColumnProfile(TimestampMixin, Base):
    """Aggregate column profiling statistics (no raw sample values stored)."""

    __tablename__ = "column_profiles"
    __table_args__ = (
        UniqueConstraint("scan_id", "column_id", name="uq_column_profiles_scan_column"),
        Index("ix_column_profiles_column_id", "column_id"),
    )

    profile_id: Mapped[str] = mapped_column(String(64), primary_key=True)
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
    )
    data_type: Mapped[str] = mapped_column(String(64), nullable=False)
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False)
    null_count: Mapped[int] = mapped_column(Integer, nullable=False)
    null_percentage: Mapped[float] = mapped_column(Float, nullable=False)
    distinct_count: Mapped[int] = mapped_column(Integer, nullable=False)
    duplicate_percentage: Mapped[float] = mapped_column(Float, nullable=False)
    # Aggregate format counts/ratios only — never raw cell values.
    format_distribution: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )

    column: Mapped[SourceColumn] = relationship(back_populates="profiles")
