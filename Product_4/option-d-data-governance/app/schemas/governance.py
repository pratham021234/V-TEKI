"""Pydantic schemas for policies, findings, human reviews, remediations, and analytics."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, field_validator


class FindingStatus(str, Enum):
    """Lifecycle status of a persisted governance policy finding."""

    OPEN = "OPEN"
    CONFIRMED = "CONFIRMED"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    RESOLVED = "RESOLVED"


class ReviewDecision(str, Enum):
    """Human review decisions supported for a governance finding."""

    CONFIRMED = "CONFIRMED"
    FALSE_POSITIVE = "FALSE_POSITIVE"
    NEEDS_MORE_INFORMATION = "NEEDS_MORE_INFORMATION"


class RemediationStatus(str, Enum):
    """Lifecycle status of a remediation work item."""

    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    COMPLETED = "COMPLETED"
    CANCELLED = "CANCELLED"


class RemediationPriority(str, Enum):
    """Priority level for remediation actions."""

    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class PolicyRuleResponse(BaseModel):
    """Public representation of a YAML-configured governance policy rule."""

    model_config = ConfigDict(extra="forbid")

    policy_id: str
    name: str
    description: str
    scope: str
    severity: str
    enabled: bool
    recommendation: str
    condition: dict[str, Any]


class FindingResponse(BaseModel):
    """Safe serialized governance finding (never contains raw sensitive values)."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str
    policy_id: str
    source_id: str
    column_id: str | None = None
    classification_id: str | None = None
    scan_id: str | None = None
    column_scope: str
    severity: str
    title: str
    description: str
    recommendation: str
    status: str
    review_status: str
    is_active: bool
    evidence_summary: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class PolicyEvaluationSummaryResponse(BaseModel):
    """Result summary produced by evaluating policies over one or all sources."""

    model_config = ConfigDict(extra="forbid")

    sources_evaluated: int
    policies_evaluated: int
    findings_created: int
    findings_updated: int
    findings_resolved: int
    suppressed_false_positives: int
    overlapping_policies_suppressed: int
    active_findings_count: int
    findings: list[FindingResponse]
    disclaimer: str


class ReviewCreateRequest(BaseModel):
    """Human review submission (reviewer is self-declared; no auth in prototype)."""

    model_config = ConfigDict(extra="forbid")

    decision: ReviewDecision
    reviewer: str
    comment: str | None = None
    reason: str | None = None

    @field_validator("reviewer")
    @classmethod
    def _validate_reviewer(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("reviewer cannot be empty.")
        return cleaned

    @field_validator("comment", "reason")
    @classmethod
    def _normalize_optional(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class ReviewResponse(BaseModel):
    """Persisted human review decision record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    review_id: str
    finding_id: str
    reviewer: str
    decision: str
    previous_status: str
    new_status: str
    comment: str | None = None
    created_at: datetime


class FindingReviewResultResponse(BaseModel):
    """Combined response returned after recording a human review."""

    model_config = ConfigDict(extra="forbid")

    review: ReviewResponse
    finding: FindingResponse


class RemediationCreateRequest(BaseModel):
    """Request payload for creating a governance remediation work item."""

    model_config = ConfigDict(extra="forbid")

    action_type: str
    assigned_to: str
    description: str
    priority: RemediationPriority = RemediationPriority.MEDIUM
    due_date: datetime | None = None

    @field_validator("action_type", "assigned_to", "description")
    @classmethod
    def _validate_required(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty.")
        return cleaned


class RemediationUpdateRequest(BaseModel):
    """Request payload for updating status, owner, priority, or completion notes."""

    model_config = ConfigDict(extra="forbid")

    status: RemediationStatus | None = None
    assigned_to: str | None = None
    description: str | None = None
    priority: RemediationPriority | None = None
    due_date: datetime | None = None
    completion_notes: str | None = None

    @field_validator("assigned_to", "description")
    @classmethod
    def _validate_non_empty_if_set(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be blank when provided.")
        return cleaned

    @field_validator("completion_notes")
    @classmethod
    def _normalize_notes(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned if cleaned else None


class RemediationResponse(BaseModel):
    """Persisted remediation action record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    remediation_id: str
    finding_id: str
    action_type: str
    assigned_to: str
    description: str
    priority: str
    status: str
    due_date: datetime | None = None
    completion_notes: str | None = None
    completed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class InventoryMetrics(BaseModel):
    """Data inventory counts derived from persisted database rows."""

    model_config = ConfigDict(extra="forbid")

    total_sources: int
    total_discovered_columns: int
    total_completed_scans: int
    total_active_classifications: int


class FindingMetrics(BaseModel):
    """Aggregate governance finding counts."""

    model_config = ConfigDict(extra="forbid")

    total_active_findings: int
    open_findings: int
    confirmed_findings: int
    false_positives: int
    needs_more_information: int
    resolved_findings: int
    by_severity: dict[str, int]
    by_policy: dict[str, int]


class RemediationMetrics(BaseModel):
    """Aggregate remediation tracking counts."""

    model_config = ConfigDict(extra="forbid")

    total_remediations: int
    open: int
    in_progress: int
    completed: int
    cancelled: int
    overdue: int


class GovernanceHealthIndicators(BaseModel):
    """Transparent operational governance indicators (NOT a legal compliance score)."""

    model_config = ConfigDict(extra="forbid")

    metadata_completeness_ratio: float
    classification_review_backlog_ratio: float
    open_high_severity_findings: int
    remediation_completion_ratio: float | None = None
    formula_notes: dict[str, str]


class GovernanceAnalyticsResponse(BaseModel):
    """Aggregate governance overview computed strictly from persisted records."""

    model_config = ConfigDict(extra="forbid")

    inventory: InventoryMetrics
    sensitivity_overview: dict[str, int]
    findings: FindingMetrics
    remediations: RemediationMetrics
    governance_health: GovernanceHealthIndicators
    disclaimer: str
