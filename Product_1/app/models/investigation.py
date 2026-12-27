"""Investigation cases and append-only decision history ORM models."""

from sqlalchemy import ForeignKey, Index, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class Investigation(Base):
    __tablename__ = "investigations"
    __table_args__ = (
        Index("ix_investigations_status", "status"),
        Index("ix_investigations_customer_id", "customer_id"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False
    )
    risk_snapshot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("risk_snapshots.id", ondelete="RESTRICT"), nullable=False
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open")
    outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_to: Mapped[str | None] = mapped_column(String(128), nullable=True)
    analyst_id: Mapped[str] = mapped_column(String(128), nullable=False)
    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(32), nullable=False)

    history: Mapped[list["InvestigationHistory"]] = relationship(
        "InvestigationHistory", back_populates="investigation", cascade="all, delete-orphan"
    )


class InvestigationHistory(Base):
    __tablename__ = "investigation_history"
    __table_args__ = (Index("ix_investigation_history_inv_id", "investigation_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    investigation_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("investigations.id", ondelete="CASCADE"), nullable=False
    )
    risk_snapshot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("risk_snapshots.id", ondelete="RESTRICT"), nullable=False
    )
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str] = mapped_column(String(32), nullable=False)
    previous_outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    new_outcome: Mapped[str | None] = mapped_column(String(64), nullable=True)
    previous_assigned_to: Mapped[str | None] = mapped_column(String(128), nullable=True)
    new_assigned_to: Mapped[str | None] = mapped_column(String(128), nullable=True)
    note: Mapped[str] = mapped_column(Text, nullable=False, default="")
    changed_by: Mapped[str] = mapped_column(String(128), nullable=False)
    changed_at: Mapped[str] = mapped_column(String(32), nullable=False)

    investigation: Mapped[Investigation] = relationship("Investigation", back_populates="history")
