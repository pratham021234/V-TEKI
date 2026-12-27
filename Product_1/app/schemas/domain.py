"""Customer, feature, risk, and investigation schemas."""

from typing import Any, Optional

from pydantic import BaseModel, Field


class FeatureGenerateRequest(BaseModel):
    customer_id: Optional[str] = Field(default=None, description="Single customer ID, or omit for batch.")
    as_of: Optional[str] = Field(default=None, description="UTC cutoff timestamp (strictly excludes events >= as_of). Defaults to current UTC.")
    feature_version: Optional[str] = Field(default=None, description="Optional feature version override.")
    force_recompute: bool = Field(default=False, description="Explicitly recompute even if snapshot already exists.")


class FeatureBatchRequest(BaseModel):
    as_of: Optional[str] = Field(default=None, description="UTC cutoff timestamp. Defaults to current UTC.")
    customer_ids: Optional[list[str]] = None
    feature_version: Optional[str] = None
    force_recompute: bool = False


class RiskScoreRequest(BaseModel):
    customer_id: str = Field(..., min_length=1, max_length=64)
    as_of: Optional[str] = Field(default=None, description="UTC cutoff timestamp. Defaults to current UTC.")
    feature_snapshot_id: Optional[int] = Field(default=None, description="Optional explicit feature snapshot ID (must match customer and as_of).")
    method_version: str = Field(default="risk-rules-v1.0")
    force_recompute: bool = Field(default=False, description="Admin only: create new revision snapshot preserving prior history.")


class RiskBatchScoreRequest(BaseModel):
    as_of: Optional[str] = Field(default=None, description="UTC cutoff timestamp. Defaults to current UTC.")
    method_version: str = Field(default="risk-rules-v1.0")
    customer_ids: Optional[list[str]] = None
    force_recompute: bool = Field(default=False)
    include_default_history: bool = Field(default=False, description="Also compute standard historical trend cutoffs.")


class RiskCompareRequest(BaseModel):
    as_of: str = Field(..., description="UTC cutoff timestamp.")
    top_k: int = Field(default=20, ge=5, le=100)
    include_retrospective: bool = Field(
        default=False,
        description="Include post-period reviewed outcome summary with explicit label-limitation warnings.",
    )


class InvestigationCreateRequest(BaseModel):
    customer_id: str = Field(..., min_length=1, max_length=64)
    risk_snapshot_id: Optional[int] = None
    assigned_to: Optional[str] = Field(default=None, max_length=128)
    status: str = Field(default="open")
    outcome: Optional[str] = None
    notes: str = Field(default="", max_length=4000)


class InvestigationUpdateRequest(BaseModel):
    status: Optional[str] = None
    outcome: Optional[str] = None
    assigned_to: Optional[str] = Field(default=None, max_length=128)
    notes: Optional[str] = Field(default=None, max_length=4000)


class ApiHealthResponse(BaseModel):
    status: str
    app_name: str
    version: str
    database_connected: bool
    counts: dict[str, Any]
