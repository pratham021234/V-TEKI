"""Prompt 07 Enterprise Investigation Workflow & Case Management ORM models."""

from sqlalchemy import Boolean, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class InvestigationCase(Base):
    __tablename__ = "investigation_cases"
    __table_args__ = (
        Index("ix_inv_cases_status", "status"),
        Index("ix_inv_cases_priority", "priority"),
        Index("ix_inv_cases_customer_id", "customer_id"),
        Index("ix_inv_cases_assigned_to", "assigned_to"),
        Index("ix_inv_cases_due_at", "due_at"),
        Index("ix_inv_cases_last_activity_at", "last_activity_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_reference: Mapped[str] = mapped_column(String(32), nullable=False, unique=True, index=True)
    customer_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    case_type: Mapped[str] = mapped_column(String(64), nullable=False, default="RISK_REVIEW")
    priority: Mapped[str] = mapped_column(String(16), nullable=False, default="MEDIUM")
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="OPEN")

    assigned_to: Mapped[str | None] = mapped_column(
        String(64), ForeignKey("users.username", ondelete="RESTRICT"), nullable=True
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)

    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)
    opened_at: Mapped[str] = mapped_column(String(32), nullable=False)
    last_activity_at: Mapped[str] = mapped_column(String(32), nullable=False)
    due_at: Mapped[str] = mapped_column(String(32), nullable=False)
    resolved_at: Mapped[str | None] = mapped_column(String(32), nullable=True)
    closed_at: Mapped[str | None] = mapped_column(String(32), nullable=True)

    closure_outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    closure_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    duplicate_override_reason: Mapped[str | None] = mapped_column(Text, nullable=True)

    # Optimistic concurrency lock & lifecycle counter
    version_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    reopen_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Preserved historical assessment context (immutable snapshot references)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False, default="MANUAL")
    source_reference: Mapped[str | None] = mapped_column(String(128), nullable=True)
    risk_snapshot_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("risk_snapshots.id", ondelete="RESTRICT"), nullable=True
    )
    anomaly_result_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("anomaly_results.id", ondelete="RESTRICT"), nullable=True
    )
    feature_snapshot_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("feature_snapshots.id", ondelete="RESTRICT"), nullable=True
    )
    assessment_as_of: Mapped[str | None] = mapped_column(String(32), nullable=True)
    rule_method_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    anomaly_model_version: Mapped[str | None] = mapped_column(String(80), nullable=True)
    feature_version: Mapped[str | None] = mapped_column(String(64), nullable=True)


class InvestigationNote(Base):
    __tablename__ = "investigation_case_notes"
    __table_args__ = (
        Index("ix_inv_case_notes_case_id", "case_id"),
        Index("ix_inv_case_notes_created_at", "created_at"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_cases.id", ondelete="RESTRICT"), nullable=False
    )
    author_id: Mapped[str] = mapped_column(String(64), nullable=False)
    note_type: Mapped[str] = mapped_column(String(32), nullable=False, default="GENERAL")
    content: Mapped[str] = mapped_column(Text, nullable=False)
    original_content: Mapped[str] = mapped_column(Text, nullable=False)
    is_edited: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)


class InvestigationNoteRevision(Base):
    __tablename__ = "investigation_case_note_revisions"
    __table_args__ = (
        UniqueConstraint("note_id", "revision_number", name="uq_inv_note_revision_num"),
        Index("ix_inv_note_rev_case_id", "case_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    note_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_case_notes.id", ondelete="RESTRICT"), nullable=False
    )
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_cases.id", ondelete="RESTRICT"), nullable=False
    )
    revision_number: Mapped[int] = mapped_column(Integer, nullable=False)
    previous_content: Mapped[str] = mapped_column(Text, nullable=False)
    new_content: Mapped[str] = mapped_column(Text, nullable=False)
    correction_reason: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_by: Mapped[str] = mapped_column(String(64), nullable=False)
    corrected_at: Mapped[str] = mapped_column(String(32), nullable=False)


class InvestigationEvidence(Base):
    __tablename__ = "investigation_case_evidence"
    __table_args__ = (
        Index("ix_inv_case_evidence_case_id", "case_id"),
        Index("ix_inv_case_evidence_type", "evidence_type"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_cases.id", ondelete="RESTRICT"), nullable=False
    )
    evidence_reference: Mapped[str] = mapped_column(String(48), nullable=False, unique=True, index=True)
    evidence_type: Mapped[str] = mapped_column(String(48), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    source_type: Mapped[str] = mapped_column(String(64), nullable=False)
    source_reference: Mapped[str] = mapped_column(String(128), nullable=False)
    captured_at: Mapped[str] = mapped_column(String(32), nullable=False)
    recorded_at: Mapped[str] = mapped_column(String(32), nullable=False)
    recorded_by: Mapped[str] = mapped_column(String(64), nullable=False)
    integrity_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    metadata_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    is_sensitive: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class InvestigationAssignmentHistory(Base):
    __tablename__ = "investigation_case_assignments"
    __table_args__ = (Index("ix_inv_case_assign_case_id", "case_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_cases.id", ondelete="RESTRICT"), nullable=False
    )
    previous_assignee: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_assignee: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_by: Mapped[str] = mapped_column(String(64), nullable=False)
    assigned_at: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class InvestigationStatusHistory(Base):
    __tablename__ = "investigation_case_status_history"
    __table_args__ = (Index("ix_inv_case_status_case_id", "case_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_cases.id", ondelete="RESTRICT"), nullable=False
    )
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(64), nullable=False)
    changed_at: Mapped[str] = mapped_column(String(32), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)


class InvestigationDecision(Base):
    __tablename__ = "investigation_case_decisions"
    __table_args__ = (Index("ix_inv_case_decisions_case_id", "case_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    case_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigation_cases.id", ondelete="RESTRICT"), nullable=False
    )
    decision: Mapped[str] = mapped_column(String(64), nullable=False)
    findings: Mapped[str] = mapped_column(Text, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    decided_by: Mapped[str] = mapped_column(String(64), nullable=False)
    decided_at: Mapped[str] = mapped_column(String(32), nullable=False)
    supporting_evidence_references_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    no_evidence_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_follow_up: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    follow_up_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
