"""Pydantic v2 response schemas for Stage 8 audit intelligence and operational analytics."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


class TimePeriod(str, Enum):
    """Supported preset UTC time windows for analytics and audit queries."""

    LAST_24H = "24h"
    LAST_7D = "7d"
    LAST_30D = "30d"
    LAST_90D = "90d"
    ALL = "all"


class TimeWindowInfo(BaseModel):
    """Explicit UTC window applied to an analytics or audit query."""

    model_config = ConfigDict(extra="forbid")

    period: str
    from_utc: datetime | None = None
    to_utc: datetime | None = None
    inclusive: Literal[True] = True
    timezone: Literal["UTC"] = "UTC"


class AnalyticsOverviewResponse(BaseModel):
    """Executive operational overview derived strictly from persisted records."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    total_requests: int
    requests_in_window: int
    requests_by_status: dict[str, int]
    requests_by_category: dict[str, int]
    pending_approval_count: int
    approved_count: int
    rejected_count: int
    completed_execution_count: int
    failed_execution_count: int
    currently_executing_count: int
    total_execution_attempts: int
    retry_count: int
    execution_success_rate: float | None = None
    execution_failure_rate: float | None = None
    average_execution_duration_ms: float | None = None
    approval_rate: float | None = None
    needs_info_count: int
    policy_blocked_count: int
    idempotency_record_count: int
    denominators: dict[str, str]
    simulated_metrics_note: str


class WorkflowFunnelResponse(BaseModel):
    """Current-state distribution separated from historical distinct-request events."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    current_state_counts: dict[str, int]
    historical_event_counts: dict[str, int]
    limitations: list[str] = Field(default_factory=list)


class CategoryMetricItem(BaseModel):
    """Per-category request, approval, and simulated execution metrics."""

    model_config = ConfigDict(extra="forbid")

    category: str
    total_requests: int
    status_distribution: dict[str, int]
    approved_requests: int
    rejected_requests: int
    completed_executions: int
    failed_executions: int
    retry_attempts: int
    execution_success_rate: float | None = None
    success_rate_denominator: int
    simulated: Literal[True] = True


class CategoryAnalyticsResponse(BaseModel):
    """Category-level analytics response."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    categories: list[CategoryMetricItem]
    simulated_metrics_note: str


class IntegrationMetricItem(BaseModel):
    """Simulated performance metrics for one mock enterprise adapter."""

    model_config = ConfigDict(extra="forbid")

    integration_name: str
    category: str | None = None
    total_attempts: int
    successful_attempts: int
    failed_attempts: int
    failure_rate: float | None = None
    average_duration_ms: float | None = None
    most_recent_attempt_at: datetime | None = None
    top_failure_codes: dict[str, int] = Field(default_factory=dict)
    simulated: Literal[True] = True


class IntegrationAnalyticsResponse(BaseModel):
    """Simulated integration performance breakdown."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    integrations: list[IntegrationMetricItem]
    disclaimer: str


class FailureAnalyticsResponse(BaseModel):
    """Failure, retry, recovery, and exhausted-limit analytics."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    failed_logical_executions: int
    failed_attempts: int
    recovered_executions: int
    unresolved_failed_executions: int
    retry_count: int
    retry_recovery_rate: float | None = None
    recovery_required_count: int
    exhausted_retry_count: int
    failure_codes: dict[str, int] = Field(default_factory=dict)
    failures_by_category: dict[str, int] = Field(default_factory=dict)
    failures_by_integration: dict[str, int] = Field(default_factory=dict)
    denominators: dict[str, str]
    simulated: Literal[True] = True


class ApprovalAnalyticsResponse(BaseModel):
    """Privacy-safe aggregate approval metrics (no comments or employee PII)."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    pending_count: int
    approved_count: int
    rejected_count: int
    by_category: dict[str, dict[str, int]]
    by_approver_role: dict[str, dict[str, int]]
    average_decision_time_seconds: float | None = None
    oldest_pending_age_seconds: float | None = None
    throughput_count: int
    decision_time_sample_count: int
    notes: list[str] = Field(default_factory=list)


class AuditEventSummary(BaseModel):
    """Privacy-safe structured representation of a single persisted audit event."""

    model_config = ConfigDict(extra="forbid")

    event_id: str
    request_id: str | None = None
    actor_id: str
    action: str
    category: str | None = None
    outcome: Literal["success", "failure", "info"]
    previous_status: str | None = None
    new_status: str | None = None
    timestamp: datetime
    safe_details: dict[str, Any] = Field(default_factory=dict)


class AuditEventListResponse(BaseModel):
    """Paginated response returned by ``GET /api/audit/events``."""

    model_config = ConfigDict(extra="forbid")

    time_window: TimeWindowInfo
    items: list[AuditEventSummary]
    total: int
    page: int
    page_size: int
    total_pages: int


class TimelineEntry(BaseModel):
    """Chronological lifecycle entry in a request or execution timeline."""

    model_config = ConfigDict(extra="forbid")

    entry_type: Literal["audit_event", "execution_attempt"]
    event_id: str | None = None
    action: str
    actor_id: str | None = None
    previous_status: str | None = None
    new_status: str | None = None
    outcome: Literal["success", "failure", "info"]
    summary: str
    timestamp: datetime
    metadata: dict[str, Any] = Field(default_factory=dict)


class RequestTimelineResponse(BaseModel):
    """Chronological audit timeline for a single request."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    current_status: str
    category: str | None = None
    entries: list[TimelineEntry]
    missing_event_note: str


class ExecutionTimelineResponse(BaseModel):
    """Chronological execution attempt and audit timeline."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str
    request_id: str
    execution_key: str
    execution_status: str
    attempt_number: int
    simulated: Literal[True] = True
    entries: list[TimelineEntry]
