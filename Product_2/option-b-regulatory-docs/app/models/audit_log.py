"""AuditLog model recording access checks and security-relevant events."""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import VALID_AUDIT_STATUSES, VALID_ROLES
from app.database.base import Base, utc_now

if TYPE_CHECKING:
    from app.models.user import User

_STATUS_CHECK = f"status IN ({', '.join(repr(s) for s in VALID_AUDIT_STATUSES)})"
_ROLE_CHECK = f"role IN ({', '.join(repr(r) for r in VALID_ROLES)})"


class AuditLog(Base):
    """Persistent security and operational audit trail entry.

    Note: Never store restricted document content inside `details_json`.
    """

    __tablename__ = "audit_logs"
    __table_args__ = (
        CheckConstraint(_STATUS_CHECK, name="ck_audit_logs_valid_status"),
        CheckConstraint(_ROLE_CHECK, name="ck_audit_logs_valid_role"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    event_id: Mapped[str] = mapped_column(String(48), unique=True, nullable=False, index=True)
    user_id: Mapped[str | None] = mapped_column(
        String(32),
        ForeignKey("users.user_id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    role: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    action: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    resource: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    details_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utc_now, index=True
    )

    user: Mapped[User | None] = relationship(back_populates="audit_logs")

    def __repr__(self) -> str:
        return (
            f"<AuditLog event_id={self.event_id!r} action={self.action!r} "
            f"role={self.role!r} status={self.status!r}>"
        )
