"""Post-period reviewed outcomes ORM model (read-only retrospective labels)."""

from sqlalchemy import ForeignKey, Index, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ReviewedOutcome(Base):
    __tablename__ = "reviewed_outcomes"
    __table_args__ = (Index("ix_reviewed_outcomes_customer_id", "customer_id"),)

    review_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    customer_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False
    )
    outcome: Mapped[str] = mapped_column(String(64), nullable=False)
    reviewed_at: Mapped[str] = mapped_column(String(32), nullable=False)
    reviewer_id: Mapped[str] = mapped_column(String(64), nullable=False)
    review_notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
