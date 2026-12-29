"""ORM model for the synthetic employee directory and reporting hierarchy."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import EMPLOYEE_ROLES, sql_in_clause
from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.approval import Approval
    from app.models.request import Request


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Employee(Base):
    """Represents a fictional employee identity and role stored in the directory."""

    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint(
            f"role IN {sql_in_clause(EMPLOYEE_ROLES)}",
            name="ck_employees_role_valid",
        ),
        CheckConstraint(
            "manager_id IS NULL OR manager_id != id",
            name="ck_employees_not_own_manager",
        ),
        CheckConstraint(
            "length(trim(employee_id)) > 0",
            name="ck_employees_employee_id_nonempty",
        ),
        CheckConstraint(
            "length(trim(email)) > 0",
            name="ck_employees_email_nonempty",
        ),
        Index("ix_employees_role_active", "role", "is_active"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    employee_id: Mapped[str] = mapped_column(
        String(32),
        unique=True,
        nullable=False,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str] = mapped_column(
        String(255),
        unique=True,
        nullable=False,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(100), nullable=False, index=True)
    manager_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("employees.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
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

    manager: Mapped[Optional["Employee"]] = relationship(
        "Employee",
        remote_side=[id],
        back_populates="direct_reports",
        foreign_keys=[manager_id],
    )
    direct_reports: Mapped[list["Employee"]] = relationship(
        "Employee",
        back_populates="manager",
        foreign_keys=[manager_id],
    )
    requests: Mapped[list["Request"]] = relationship(
        "Request",
        back_populates="employee",
        foreign_keys="Request.employee_id",
    )
    approvals: Mapped[list["Approval"]] = relationship(
        "Approval",
        back_populates="approver",
        foreign_keys="Approval.approver_employee_id",
    )

    def __repr__(self) -> str:
        return (
            f"Employee(employee_id={self.employee_id!r}, "
            f"role={self.role!r}, is_active={self.is_active!r})"
        )
