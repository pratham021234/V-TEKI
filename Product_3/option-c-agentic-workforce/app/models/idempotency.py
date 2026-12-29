"""ORM model for database-backed duplicate request idempotency protection."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    JSON,
    String,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base

if TYPE_CHECKING:
    from app.models.request import Request


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class IdempotencyRecord(Base):
    """Stores idempotency keys and cached responses to prevent duplicate processing."""

    __tablename__ = "idempotency_records"
    __table_args__ = (
        CheckConstraint(
            "length(trim(idempotency_key)) > 0",
            name="ck_idempotency_records_key_nonempty",
        ),
        CheckConstraint(
            "length(trim(content_hash)) > 0",
            name="ck_idempotency_records_content_hash_nonempty",
        ),
        Index("ix_idempotency_key_hash", "idempotency_key", "content_hash"),
    )

    id: Mapped[str] = mapped_column(
        String(36),
        primary_key=True,
        default=lambda: str(uuid.uuid4()),
    )
    idempotency_key: Mapped[str] = mapped_column(
        String(128),
        unique=True,
        nullable=False,
        index=True,
    )
    request_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("requests.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        index=True,
    )
    response_data: Mapped[dict[str, Any]] = mapped_column(
        JSON,
        nullable=False,
        default=dict,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=_utc_now,
    )

    request: Mapped["Request"] = relationship(
        "Request",
        back_populates="idempotency_records",
        foreign_keys=[request_id],
    )

    def __repr__(self) -> str:
        return (
            f"IdempotencyRecord(idempotency_key={self.idempotency_key!r}, "
            f"request_id={self.request_id!r})"
        )
