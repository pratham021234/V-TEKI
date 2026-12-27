"""Isolation Forest model registry and persisted anomaly inference ORM models."""

from sqlalchemy import Boolean, Float, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class AnomalyModel(Base):
    __tablename__ = "anomaly_models"
    __table_args__ = (
        Index("ix_anomaly_models_cutoff", "training_cutoff"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(80), nullable=False, unique=True, index=True)
    feature_version: Mapped[str] = mapped_column(String(64), nullable=False)
    feature_set_version: Mapped[str] = mapped_column(String(64), nullable=False)
    preprocessing_version: Mapped[str] = mapped_column(String(64), nullable=False)
    training_cutoff: Mapped[str] = mapped_column(String(32), nullable=False)
    training_population_size: Mapped[int] = mapped_column(Integer, nullable=False)
    feature_names_json: Mapped[str] = mapped_column(Text, nullable=False)
    contamination: Mapped[float] = mapped_column(Float, nullable=False)
    n_estimators: Mapped[int] = mapped_column(Integer, nullable=False)
    random_state: Mapped[int] = mapped_column(Integer, nullable=False)
    score_min_ref: Mapped[float] = mapped_column(Float, nullable=False)
    score_max_ref: Mapped[float] = mapped_column(Float, nullable=False)
    artifact_filename: Mapped[str] = mapped_column(String(256), nullable=False)
    artifact_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active")
    trained_by: Mapped[str] = mapped_column(String(128), nullable=False)
    trained_at: Mapped[str] = mapped_column(String(32), nullable=False)


class AnomalyResult(Base):
    __tablename__ = "anomaly_results"
    __table_args__ = (
        UniqueConstraint("model_id", "customer_id", "as_of", name="uq_anomaly_result_key"),
        Index("ix_anomaly_results_customer_as_of", "customer_id", "as_of"),
        Index("ix_anomaly_results_as_of_score", "as_of", "anomaly_score"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("anomaly_models.id", ondelete="RESTRICT"), nullable=False
    )
    model_version: Mapped[str] = mapped_column(String(80), nullable=False)
    feature_version: Mapped[str] = mapped_column(String(64), nullable=False)
    customer_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("customers.customer_id", ondelete="RESTRICT"), nullable=False
    )
    feature_snapshot_id: Mapped[int] = mapped_column(
        Integer, ForeignKey("feature_snapshots.id", ondelete="RESTRICT"), nullable=False
    )
    training_cutoff: Mapped[str] = mapped_column(String(32), nullable=False)
    as_of: Mapped[str] = mapped_column(String(32), nullable=False)
    raw_decision_score: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_score: Mapped[float] = mapped_column(Float, nullable=False)
    anomaly_flag: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    anomaly_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    percentile: Mapped[float] = mapped_column(Float, nullable=False)
    feature_deviations_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[str] = mapped_column(String(32), nullable=False)
