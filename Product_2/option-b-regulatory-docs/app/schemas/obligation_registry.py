"""Pydantic schemas for the persistent obligation register and review workflow."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.core.constants import (
    ConfidenceLevel,
    DeadlineKind,
    ObligationType,
    RegistrySyncOutcome,
    ReviewStatus,
)
from app.schemas.obligation import (
    AdditionalTimingExpression,
    ExtractedStatement,
    NormalizedDeadline,
)

ObligationSortField = Literal[
    "obligation_id",
    "document_id",
    "section_ref",
    "confidence",
    "review_status",
    "deadline_type",
    "created_at",
    "updated_at",
]


class ObligationRecord(BaseModel):
    """Read representation of a persisted mandatory obligation with source provenance."""

    model_config = ConfigDict(extra="forbid")

    obligation_id: str
    statement_id: str | None = None
    document_id: str
    section_ref: str
    access_level: str
    obligation_type: Literal["requirement", "prohibition"]
    wording: str
    normalized_summary: str
    deadline_text: str | None = None
    deadline_type: DeadlineKind | None = None
    deadline_normalized: NormalizedDeadline | None = None
    additional_deadlines: list[AdditionalTimingExpression] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel | None = None
    review_required: bool
    uncertainty_reason: str | None = None
    review_status: ReviewStatus
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    review_note: str | None = None
    revision_review_required: bool = False
    source_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    created_at: datetime
    updated_at: datetime


class ObligationSyncItemResult(BaseModel):
    """Per-statement synchronization outcome."""

    model_config = ConfigDict(extra="forbid")

    statement_id: str
    obligation_id: str | None = None
    document_id: str
    section_ref: str
    obligation_type: ObligationType
    outcome: RegistrySyncOutcome
    reason: str | None = None


class ObligationSyncSummary(BaseModel):
    """Aggregate report returned by `sync_extraction_to_registry`."""

    model_config = ConfigDict(extra="forbid")

    source_artifact: str | None = None
    statements_examined: int = Field(ge=0)
    inserted: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    requirements_persisted: int = Field(ge=0)
    prohibitions_persisted: int = Field(ge=0)
    permissions_excluded: int = Field(ge=0)
    guidance_excluded: int = Field(ge=0)
    uncertain_excluded: int = Field(ge=0)
    low_confidence_excluded: int = Field(ge=0)
    revision_conflicts: int = Field(ge=0)
    failed: int = Field(ge=0)
    rolled_back: bool = False
    started_at: datetime
    completed_at: datetime
    errors: list[str] = Field(default_factory=list)
    results: list[ObligationSyncItemResult] = Field(default_factory=list)

    @property
    def has_errors(self) -> bool:
        return self.failed > 0 or self.revision_conflicts > 0 or self.rolled_back


class ObligationQueryFilters(BaseModel):
    """Backend filter, sorting, and pagination parameters for the obligation register."""

    model_config = ConfigDict(extra="forbid")

    document_id: str | None = None
    section_ref: str | None = None
    obligation_type: Literal["requirement", "prohibition"] | None = None
    review_status: Literal["pending", "approved", "rejected", "needs_clarification"] | None = None
    confidence_level: ConfidenceLevel | None = None
    review_required: bool | None = None
    has_deadline: bool | None = None
    deadline_type: DeadlineKind | None = None
    allowed_access_levels: tuple[str, ...] | None = None
    sort_by: ObligationSortField = "obligation_id"
    sort_order: Literal["asc", "desc"] = "asc"
    limit: int = Field(default=50, ge=1, le=200)
    offset: int = Field(default=0, ge=0)


class ObligationSummaryCounts(BaseModel):
    """Summary counts matching the active query filter set."""

    model_config = ConfigDict(extra="forbid")

    total: int = Field(ge=0)
    by_type: dict[str, int]
    by_review_status: dict[str, int]
    by_deadline_type: dict[str, int]
    by_confidence_level: dict[str, int]
    review_required_count: int = Field(ge=0)
    with_deadline_count: int = Field(ge=0)


class ObligationListResponse(BaseModel):
    """Paginated obligation register query response."""

    model_config = ConfigDict(extra="forbid")

    total: int = Field(ge=0)
    limit: int = Field(ge=1)
    offset: int = Field(ge=0)
    items: list[ObligationRecord]
    summary_counts: ObligationSummaryCounts


class ReviewActionRequest(BaseModel):
    """Client review decision payload (reviewer identity comes strictly from backend auth)."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["approved", "rejected", "needs_clarification"]
    note: str | None = Field(default=None, max_length=1000)


class ReviewActionResult(BaseModel):
    """Result returned by approve / reject / needs_clarification actions."""

    model_config = ConfigDict(extra="forbid")

    obligation_id: str
    previous_status: str
    new_status: ReviewStatus
    reviewed_by: str
    reviewed_at: datetime
    review_note: str | None = None
    source_verified: bool
    idempotent_repeat: bool = False
    obligation: ObligationRecord


class ExtractionReviewResponse(BaseModel):
    """Read-only view of full Phase 3 extracted statements (including excluded items)."""

    model_config = ConfigDict(extra="forbid")

    source_artifact: str
    authoritative_for: str = (
        "All extracted classifications including requirement, prohibition, permission, "
        "guidance, and uncertain statements."
    )
    total: int = Field(ge=0)
    counts_by_type: dict[str, int]
    items: list[ExtractedStatement]
    metadata: dict[str, Any] = Field(default_factory=dict)
