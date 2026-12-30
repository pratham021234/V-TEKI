"""ORM models for governance policy rules and persistent policy findings."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    ForeignKey,
    Index,
    String,
    Text,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.data_source import DataSource
    from app.models.review import RemediationAction, Review


class PolicyRule(TimestampMixin, Base):
    """Configured privacy governance policy loaded from policies.yaml."""

    __tablename__ = "policy_rules"
    __table_args__ = (
        Index("ix_policy_rules_severity", "severity"),
        Index("ix_policy_rules_enabled", "enabled"),
    )

    policy_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    condition: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    findings: Mapped[list[PolicyFinding]] = relationship(back_populates="policy_rule")


class PolicyFinding(TimestampMixin, Base):
    """Persistent governance finding with active-finding deduplication.

    ``column_scope`` holds ``"__SOURCE__"`` for source-level metadata findings
    and the column name (or ``column_id``) for column-level findings so SQLite's
    partial unique index reliably prevents duplicate active findings even when
    ``column_id`` is ``NULL``.
    """

    __tablename__ = "policy_findings"
    __table_args__ = (
        Index(
            "uq_active_policy_finding",
            "source_id",
            "column_scope",
            "policy_id",
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
        Index("ix_policy_findings_status", "status"),
        Index("ix_policy_findings_severity", "severity"),
        Index("ix_policy_findings_source_policy", "source_id", "policy_id"),
    )

    finding_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("data_sources.source_id", ondelete="CASCADE"),
        nullable=False,
    )
    column_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("source_columns.column_id", ondelete="SET NULL"),
        nullable=True,
    )
    classification_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("classifications.classification_id", ondelete="SET NULL"),
        nullable=True,
    )
    scan_id: Mapped[str | None] = mapped_column(
        String(64),
        ForeignKey("scan_runs.scan_id", ondelete="SET NULL"),
        nullable=True,
    )
    policy_id: Mapped[str] = mapped_column(
        String(32),
        ForeignKey("policy_rules.policy_id", ondelete="RESTRICT"),
        nullable=False,
    )
    column_scope: Mapped[str] = mapped_column(
        String(200), nullable=False, default="__SOURCE__"
    )
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    recommendation: Mapped[str] = mapped_column(Text, nullable=False)
    # Safe aggregate evidence summary only — never raw sensitive sample values.
    evidence_summary: Mapped[dict[str, Any]] = mapped_column(
        JSON, nullable=False, default=dict
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    source: Mapped[DataSource] = relationship(back_populates="findings")
    policy_rule: Mapped[PolicyRule] = relationship(back_populates="findings")
    reviews: Mapped[list[Review]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
    )
    remediations: Mapped[list[RemediationAction]] = relationship(
        back_populates="finding",
        cascade="all, delete-orphan",
    )
