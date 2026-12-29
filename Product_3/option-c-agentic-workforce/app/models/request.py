"""ORM model for persisted employee operations requests."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import (
    APPROVER_ROLES,
    REQUEST_CATEGORIES,
    WORKFLOW_STATES,
    WorkflowState,
    sql_in_clause,
)
from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.approval import Approval
    from app.models.audit import AuditLog
    from app.models.employee import Employee
    from app.models.execution import ToolExecution
    from app.models.extraction import RequestExtraction
    from app.models.idempotency import IdempotencyRecord


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Request(Base):
    """Stores an employee request with immutable original text and workflow state."""

    __tablename__ = "requests"
    __table_args__ = (
        CheckConstraint(
            f"status IN {sql_in_clause(WORKFLOW_STATES)}",
            name="ck_requests_status_valid",
        ),
        CheckConstraint(
            f"category IS NULL OR category IN {sql_in_clause(REQUEST_CATEGORIES)}",
            name="ck_requests_category_valid",
        ),
        CheckConstraint(
            f"required_approver_role IS NULL OR required_approver_role IN {sql_in_clause(APPROVER_ROLES)}",
            name="ck_requests_required_approver_role_valid",
        ),
        CheckConstraint(
            "length(trim(original_text)) > 0",
            name="ck_requests_original_text_nonempty",
        ),
        CheckConstraint(
            "length(trim(request_id)) > 0",
            name="ck_requests_request_id_nonempty",
        ),
        CheckConstraint(
            "length(trim(idempotency_key)) > 0",
            name="ck_requests_idempotency_key_nonempty",
        ),
        CheckConstraint(
            "length(trim(content_hash)) > 0",
            name="ck_requests_content_hash_nonempty",
        ),
        Index("ix_requests_status_category", "status", "category"),
        Index("ix_requests_employee_status", "employee_id", "status"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    request_id: Mapped[str] = mapped_column(
        String(32),
        unique=True,
        nullable=False,
        index=True,
    )
    employee_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("employees.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_text: Mapped[str] = mapped_column(Text, nullable=False)
    category: Mapped[Optional[str]] = mapped_column(
        String(32),
        nullable=True,
        index=True,
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=WorkflowState.SUBMITTED.value,
        index=True,
    )
    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
        index=True,
    )
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    required_approver_role: Mapped[Optional[str]] = mapped_column(
        String(32),
        nullable=True,
        index=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        onupdate=_utc_now,
    )

    employee: Mapped["Employee"] = relationship(
        "Employee",
        back_populates="requests",
        foreign_keys=[employee_id],
    )
    extractions: Mapped[list["RequestExtraction"]] = relationship(
        "RequestExtraction",
        back_populates="request",
        foreign_keys="RequestExtraction.request_id",
    )
    approvals: Mapped[list["Approval"]] = relationship(
        "Approval",
        back_populates="request",
        foreign_keys="Approval.request_id",
    )
    tool_executions: Mapped[list["ToolExecution"]] = relationship(
        "ToolExecution",
        back_populates="request",
        foreign_keys="ToolExecution.request_id",
    )
    audit_logs: Mapped[list["AuditLog"]] = relationship(
        "AuditLog",
        back_populates="request",
        foreign_keys="AuditLog.request_id",
    )
    idempotency_records: Mapped[list["IdempotencyRecord"]] = relationship(
        "IdempotencyRecord",
        back_populates="request",
        foreign_keys="IdempotencyRecord.request_id",
    )

    def __repr__(self) -> str:
        return (
            f"Request(request_id={self.request_id!r}, "
            f"category={self.category!r}, status={self.status!r})"
        )


@event.listens_for(Request, "before_update")
def _prevent_original_text_mutation(_mapper, _connection, target: Request) -> None:
    """Protect ``original_text`` so the submitted employee wording stays auditable."""
    history = inspect(target).attrs.original_text.history
    if history.deleted and history.added and history.deleted[0] != history.added[0]:
        raise ValueError(
            "Request.original_text is permanently preserved and cannot be modified."
        )
