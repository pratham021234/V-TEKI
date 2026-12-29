"""ORM model for idempotent mock enterprise tool executions."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import EXECUTION_STATUSES, ExecutionStatus, sql_in_clause
from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.request import Request


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ToolExecution(Base):
    """Tracks downstream execution keys, attempts, outcomes, and references."""

    __tablename__ = "tool_executions"
    __table_args__ = (
        CheckConstraint(
            f"status IN {sql_in_clause(EXECUTION_STATUSES)}",
            name="ck_tool_executions_status_valid",
        ),
        CheckConstraint(
            "attempt_number >= 1",
            name="ck_tool_executions_attempt_positive",
        ),
        CheckConstraint(
            "length(trim(execution_key)) > 0",
            name="ck_tool_executions_key_nonempty",
        ),
        CheckConstraint(
            "length(trim(action_type)) > 0",
            name="ck_tool_executions_action_type_nonempty",
        ),
        Index("ix_tool_executions_request_status", "request_id", "status"),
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
    execution_key: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
        index=True,
    )
    action_type: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default=ExecutionStatus.PENDING.value,
        index=True,
    )
    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    external_reference: Mapped[Optional[str]] = mapped_column(
        String(128),
        nullable=True,
        index=True,
    )
    result: Mapped[Optional[dict[str, Any]]] = mapped_column(JSON, nullable=True)
    error_message: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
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
        back_populates="tool_executions",
        foreign_keys=[request_id],
    )

    def __repr__(self) -> str:
        return (
            f"ToolExecution(execution_key={self.execution_key!r}, "
            f"status={self.status!r}, attempt_number={self.attempt_number!r})"
        )
