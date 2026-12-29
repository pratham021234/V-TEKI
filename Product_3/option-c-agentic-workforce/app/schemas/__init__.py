"""Centralized Pydantic v2 response schemas for the Stage 1 foundation.

Domain request, approval, and execution schemas will be added in subsequent
implementation stages.
"""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict


class DatabaseHealth(BaseModel):
    """Database connectivity diagnostic details."""

    model_config = ConfigDict(extra="forbid")

    connected: bool
    dialect: str
    tables_count: int | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """Health response separating application availability from DB health."""

    model_config = ConfigDict(extra="forbid")

    application: str
    application_status: Literal["up"]
    status: Literal["ok", "degraded"]
    environment: str
    version: str
    timestamp: datetime
    database: DatabaseHealth


class ErrorResponse(BaseModel):
    """Standardized API error payload."""

    model_config = ConfigDict(extra="forbid")

    error: str
    detail: str
    status_code: int
    metadata: dict[str, Any] | None = None


__all__ = [
    "AnalyticsOverviewResponse",
    "ApprovalAnalyticsResponse",
    "ApprovalDecisionResponse",
    "ApprovalHistoryItem",
    "ApprovalHistoryResponse",
    "ApproveRequestPayload",
    "AuditEventListResponse",
    "AuditEventSummary",
    "CategoryAnalyticsResponse",
    "CategoryMetricItem",
    "ClassificationResult",
    "ClassifyRequestOptions",
    "ClassifyRequestResponse",
    "DatabaseHealth",
    "EmployeeSummary",
    "EquipmentExtractionData",
    "ErpPaymentPayload",
    "ErrorResponse",
    "EvaluatePolicyOptions",
    "EvaluatePolicyResponse",
    "ExecuteRequestPayload",
    "ExecutionAttemptRecord",
    "ExecutionResponse",
    "ExecutionTimelineResponse",
    "ExtractionResponse",
    "ExtractionResult",
    "FailureAnalyticsResponse",
    "HealthResponse",
    "HrLeavePayload",
    "IamProvisionPayload",
    "IntegrationAnalyticsResponse",
    "IntegrationErrorCode",
    "IntegrationMetricItem",
    "IntegrationResponse",
    "InvoiceExtractionData",
    "LeaveExtractionData",
    "PendingApprovalQueueItem",
    "PendingApprovalQueueResponse",
    "PolicyDecisionResponse",
    "ProcurementOrderPayload",
    "RejectRequestPayload",
    "RequestApprovalSummary",
    "RequestDetailResponse",
    "RequestListItemResponse",
    "RequestListResponse",
    "RequestSubmitPayload",
    "RequestSubmitResponse",
    "RequestTimelineResponse",
    "RetryRequestPayload",
    "SimulatedFailureMode",
    "SystemAccessExtractionData",
    "TimePeriod",
    "TimeWindowInfo",
    "TimelineEntry",
    "UnknownExtractionData",
    "WorkflowFunnelResponse",
]

from app.schemas.analytics import (
    AnalyticsOverviewResponse,
    ApprovalAnalyticsResponse,
    AuditEventListResponse,
    AuditEventSummary,
    CategoryAnalyticsResponse,
    CategoryMetricItem,
    ExecutionTimelineResponse,
    FailureAnalyticsResponse,
    IntegrationAnalyticsResponse,
    IntegrationMetricItem,
    RequestTimelineResponse,
    TimePeriod,
    TimeWindowInfo,
    TimelineEntry,
    WorkflowFunnelResponse,
)
from app.schemas.approval import (
    ApprovalDecisionResponse,
    ApprovalHistoryItem,
    ApprovalHistoryResponse,
    ApproveRequestPayload,
    PendingApprovalQueueItem,
    PendingApprovalQueueResponse,
    RejectRequestPayload,
)
from app.schemas.execution import (
    ExecuteRequestPayload,
    ExecutionAttemptRecord,
    ExecutionResponse,
    RetryRequestPayload,
)
from app.schemas.integration import (
    ErpPaymentPayload,
    HrLeavePayload,
    IamProvisionPayload,
    IntegrationErrorCode,
    IntegrationResponse,
    ProcurementOrderPayload,
    SimulatedFailureMode,
)
from app.schemas.request import (
    ClassificationResult,
    ClassifyRequestOptions,
    ClassifyRequestResponse,
    EmployeeSummary,
    EquipmentExtractionData,
    EvaluatePolicyOptions,
    EvaluatePolicyResponse,
    ExtractionResponse,
    ExtractionResult,
    InvoiceExtractionData,
    LeaveExtractionData,
    PolicyDecisionResponse,
    RequestApprovalSummary,
    RequestDetailResponse,
    RequestListItemResponse,
    RequestListResponse,
    RequestSubmitPayload,
    RequestSubmitResponse,
    SystemAccessExtractionData,
    UnknownExtractionData,
)
