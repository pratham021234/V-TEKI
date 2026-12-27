"""Feature snapshots, risk snapshots, and explainable risk reasons ORM models."""

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base


class FeatureSnapshot(Base):
    __tablename__ = "feature_snapshots"
    __table_args__ = (
        UniqueConstraint("customer_id", "as_of", "feature_version", name="uq_feature_snapshot_key"),
        Index("ix_feature_snapshots_customer_as_of", "customer_id", "as_of"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False
    )
    as_of: Mapped[str] = mapped_column(String(32), nullable=False)
    feature_version: Mapped[str] = mapped_column(String(64), nullable=False)
    features_json: Mapped[str] = mapped_column(Text, nullable=False)
    observation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    missing_data_flags_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    computed_at: Mapped[str] = mapped_column(String(32), nullable=False)


class RiskSnapshot(Base):
    __tablename__ = "risk_snapshots"
    __table_args__ = (
        UniqueConstraint("customer_id", "as_of", "method_version", name="uq_risk_snapshot_key"),
        Index("ix_risk_snapshots_customer_as_of", "customer_id", "as_of"),
        Index("ix_risk_snapshots_as_of_score", "as_of", "score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    customer_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False
    )
    feature_snapshot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("feature_snapshots.id", ondelete="RESTRICT"), nullable=False
    )
    as_of: Mapped[str] = mapped_column(String(32), nullable=False)
    method_version: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_version: Mapped[str] = mapped_column(String(64), nullable=False)
    score: Mapped[float] = mapped_column(Float, nullable=False)
    category: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    observation_status: Mapped[str] = mapped_column(String(32), nullable=False)
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    computed_at: Mapped[str] = mapped_column(String(32), nullable=False)

    reasons: Mapped[list["RiskReason"]] = relationship(
        "RiskReason", back_populates="snapshot", cascade="all, delete-orphan"
    )


class RiskReason(Base):
    __tablename__ = "risk_reasons"
    __table_args__ = (Index("ix_risk_reasons_snapshot_id", "risk_snapshot_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    risk_snapshot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("risk_snapshots.id", ondelete="CASCADE"), nullable=False
    )
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    label: Mapped[str] = mapped_column(String(200), nullable=False)
    description: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    points: Mapped[float] = mapped_column(Float, nullable=False)
    evidence_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")

    snapshot: Mapped[RiskSnapshot] = relationship("RiskSnapshot", back_populates="reasons")
