"""Append-only ORM model for workflow and security audit logs."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any, Optional

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    String,
    event,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.states import WORKFLOW_STATES, sql_in_clause
from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.request import Request


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AuditLog(Base):
    """Immutable-style audit record. No update or delete operations are permitted."""

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(
            f"previous_status IS NULL OR previous_status IN {sql_in_clause(WORKFLOW_STATES)}",
            name="ck_audit_logs_previous_status_valid",
        ),
        CheckConstraint(
            f"new_status IS NULL OR new_status IN {sql_in_clause(WORKFLOW_STATES)}",
            name="ck_audit_logs_new_status_valid",
        ),
        CheckConstraint(
            "length(trim(event_id)) > 0",
            name="ck_audit_logs_event_id_nonempty",
        ),
        CheckConstraint(
            "length(trim(actor_id)) > 0",
            name="ck_audit_logs_actor_id_nonempty",
        ),
        CheckConstraint(
            "length(trim(action)) > 0",
            name="ck_audit_logs_action_nonempty",
        ),
        Index("ix_audit_logs_request_timestamp", "request_id", "timestamp"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    event_id: Mapped[str] = mapped_column(
        String(64),
        unique=True,
        nullable=False,
        index=True,
    )
    request_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey("requests.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    actor_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    previous_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    new_status: Mapped[Optional[str]] = mapped_column(String(32), nullable=True)
    details: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    timestamp: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
        index=True,
    )

    request: Mapped[Optional["Request"]] = relationship(
        "Request",
        back_populates="audit_logs",
        foreign_keys=[request_id],
    )

    def __repr__(self) -> str:
        return (
            f"AuditLog(event_id={self.event_id!r}, action={self.action!r}, "
            f"actor_id={self.actor_id!r})"
        )


@event.listens_for(AuditLog, "before_update")
def _prevent_audit_log_update(_mapper, _connection, _target: AuditLog) -> None:
    """Enforce append-only semantics on ORM updates."""
    raise ValueError("AuditLog records are append-only and cannot be updated.")


@event.listens_for(AuditLog, "before_delete")
def _prevent_audit_log_delete(_mapper, _connection, _target: AuditLog) -> None:
    """Enforce append-only semantics on ORM deletes."""
    raise ValueError("AuditLog records are append-only and cannot be deleted.")
