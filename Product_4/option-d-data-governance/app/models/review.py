"""ORM models for human review decisions and remediation actions."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.finding import PolicyFinding


class Review(TimestampMixin, Base):
    """Human review decision recorded against a policy finding."""

    __tablename__ = "reviews"
    __table_args__ = (
        Index("ix_reviews_finding_id", "finding_id"),
        Index("ix_reviews_decision", "decision"),
    )

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    finding_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("policy_findings.finding_id", ondelete="CASCADE"),
        nullable=False,
    )
    reviewer: Mapped[str] = mapped_column(String(120), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_status: Mapped[str] = mapped_column(String(32), nullable=False)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)

    finding: Mapped[PolicyFinding] = relationship(back_populates="reviews")


class RemediationAction(TimestampMixin, Base):
    """Remediation work item assigned to resolve a governance finding."""

    __tablename__ = "remediation_actions"
    __table_args__ = (
        Index("ix_remediation_actions_finding_id", "finding_id"),
        Index("ix_remediation_actions_status", "status"),
    )

    remediation_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    finding_id: Mapped[str] = mapped_column(
        String(64),
        ForeignKey("policy_findings.finding_id", ondelete="CASCADE"),
        nullable=False,
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False)
    assigned_to: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="medium")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")
    due_date: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completion_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    finding: Mapped[PolicyFinding] = relationship(back_populates="remediations")
