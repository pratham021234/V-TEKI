"""Pydantic request schemas for Isolation Forest anomaly detection & comparison."""

from typing import Optional

from pydantic import BaseModel, Field


class AnomalyTrainRequest(BaseModel):
    training_cutoff: str = Field(..., description="UTC cutoff timestamp; excludes future snapshots.")
    feature_version: Optional[str] = Field(default=None)
    contamination: float = Field(default=0.05, gt=0.0, lt=0.5)
    n_estimators: int = Field(default=200, ge=50, le=500)
    random_state: int = Field(default=42)
    force_new_version: bool = Field(default=False)


class AnomalyScoreRequest(BaseModel):
    customer_id: str = Field(..., min_length=1, max_length=64)
    as_of: str = Field(..., description="UTC inference cutoff timestamp.")
    model_version: Optional[str] = Field(default=None)


class AnomalyBatchScoreRequest(BaseModel):
    as_of: str = Field(..., description="UTC inference cutoff timestamp.")
    model_version: Optional[str] = Field(default=None)
    customer_ids: Optional[list[str]] = None
