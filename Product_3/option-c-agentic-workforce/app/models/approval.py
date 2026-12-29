"""ORM model for retained human approval decision history."""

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
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import (
    APPROVAL_DECISIONS,
    APPROVER_ROLES,
    sql_in_clause,
)
from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.employee import Employee
    from app.models.request import Request


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Approval(Base):
    """Records an approval or rejection decision tied to a policy version."""

    __tablename__ = "approvals"
    __table_args__ = (
        CheckConstraint(
            f"required_role IN {sql_in_clause(APPROVER_ROLES)}",
            name="ck_approvals_required_role_valid",
        ),
        CheckConstraint(
            f"decision IN {sql_in_clause(APPROVAL_DECISIONS)}",
            name="ck_approvals_decision_valid",
        ),
        CheckConstraint(
            "length(trim(approval_policy_version)) > 0",
            name="ck_approvals_policy_version_nonempty",
        ),
        Index("ix_approvals_request_decision", "request_id", "decision"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("requests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    approver_employee_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("employees.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    required_role: Mapped[str] = mapped_column(String(32), nullable=False)
    decision: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    comment: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    approval_policy_version: Mapped[str] = mapped_column(String(32), nullable=False)
    approved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )

    request: Mapped["Request"] = relationship(
        "Request",
        back_populates="approvals",
        foreign_keys=[request_id],
    )
    approver: Mapped["Employee"] = relationship(
        "Employee",
        back_populates="approvals",
        foreign_keys=[approver_employee_id],
    )

    def __repr__(self) -> str:
        return (
            f"Approval(id={self.id!r}, request_id={self.request_id!r}, "
            f"required_role={self.required_role!r}, decision={self.decision!r})"
        )
