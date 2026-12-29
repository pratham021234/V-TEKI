"""Domain services for WorkFlowGuard (Stage 2: intake, classification, extraction, audit).

Policy evaluation, approval workflows, and mock tool execution services belong
to subsequent implementation stages.
"""

from app.services.analytics_service import (
    AnalyticsError,
    PRIVILEGED_ANALYTICS_ROLES,
    ensure_privileged_analytics_role,
    get_approval_analytics,
    get_category_analytics,
    get_failure_analytics,
    get_integration_analytics,
    get_overview_analytics,
    get_workflow_funnel,
    resolve_time_window,
)
from app.services.approval_router import (
    ApproverSelection,
    InvalidRoutingStateError,
    RoutedPolicyResult,
    RoutingError,
    evaluate_and_route_request,
    select_eligible_approver,
)
from app.services.approval_service import (
    ApprovalDecisionResult,
    ApprovalError,
    build_request_approval_summary,
    decide_request,
    list_my_approval_history,
    list_my_pending_approvals,
)
from app.services.execution_service import (
    ExecutionError,
    ExecutionOutcome,
    build_integration_payload,
    build_logical_execution_key,
    execute_request,
    get_execution_by_id,
    get_execution_for_request_api,
    retry_execution,
    to_execution_response,
)
from app.services.audit_query_service import (
    get_execution_timeline,
    get_request_timeline,
    search_audit_events,
)
from app.services.audit_service import (
    AuditAction,
    list_audit_events_for_request,
    record_audit_event,
)
from app.services.classifier import classify_request
from app.services.extractor import extract_request_data
from app.services.intake import (
    IdempotencyConflictError,
    IntakeError,
    IntakeResult,
    compute_content_hash,
    submit_request,
)
from app.services.money_parser import (
    MoneyParseResult,
    MoneyParseStatus,
    parse_idr_amount,
)
from app.services.policy_engine import (
    PolicyConfigurationError,
    PolicyDecisionStatus,
    PolicyEvaluationResult,
    ValidatedPolicy,
    evaluate_policy,
    load_and_validate_policy,
)
from app.services.request_processor import (
    InvalidProcessingStateError,
    ProcessResult,
    RequestNotFoundError,
    RequestProcessorError,
    find_request,
    get_request_extraction,
    process_request,
)

SERVICE_STAGE_STATUS = "stage_8_audit_intelligence_analytics"

__all__ = [
    "AnalyticsError",
    "ApprovalDecisionResult",
    "ApprovalError",
    "ApproverSelection",
    "AuditAction",
    "ExecutionError",
    "ExecutionOutcome",
    "IdempotencyConflictError",
    "IntakeError",
    "IntakeResult",
    "InvalidProcessingStateError",
    "InvalidRoutingStateError",
    "MoneyParseResult",
    "MoneyParseStatus",
    "PRIVILEGED_ANALYTICS_ROLES",
    "PolicyConfigurationError",
    "PolicyDecisionStatus",
    "PolicyEvaluationResult",
    "ProcessResult",
    "RequestNotFoundError",
    "RequestProcessorError",
    "RoutedPolicyResult",
    "RoutingError",
    "SERVICE_STAGE_STATUS",
    "ValidatedPolicy",
    "build_integration_payload",
    "build_logical_execution_key",
    "build_request_approval_summary",
    "classify_request",
    "compute_content_hash",
    "decide_request",
    "ensure_privileged_analytics_role",
    "evaluate_and_route_request",
    "evaluate_policy",
    "execute_request",
    "extract_request_data",
    "find_request",
    "get_approval_analytics",
    "get_category_analytics",
    "get_execution_by_id",
    "get_execution_for_request_api",
    "get_execution_timeline",
    "get_failure_analytics",
    "get_integration_analytics",
    "get_overview_analytics",
    "get_request_extraction",
    "get_request_timeline",
    "get_workflow_funnel",
    "list_audit_events_for_request",
    "list_my_approval_history",
    "list_my_pending_approvals",
    "load_and_validate_policy",
    "parse_idr_amount",
    "process_request",
    "record_audit_event",
    "resolve_time_window",
    "retry_execution",
    "search_audit_events",
    "select_eligible_approver",
    "submit_request",
    "to_execution_response",
]
