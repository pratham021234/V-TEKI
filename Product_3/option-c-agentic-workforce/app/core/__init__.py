"""Core configuration, workflow states, and security foundations."""

from app.core.config import BASE_DIR, Settings, get_settings, load_approval_policy, settings
from app.core.states import (
    ALLOWED_STATE_TRANSITIONS,
    APPROVAL_DECISIONS,
    APPROVER_ROLES,
    EMPLOYEE_ROLES,
    EXECUTION_STATUSES,
    REQUEST_CATEGORIES,
    WORKFLOW_STATES,
    ApprovalDecision,
    ApproverRole,
    EmployeeRole,
    ExecutionStatus,
    RequestCategory,
    WorkflowState,
    validate_state_transition,
)

__all__ = [
    "BASE_DIR",
    "Settings",
    "get_settings",
    "load_approval_policy",
    "settings",
    "ALLOWED_STATE_TRANSITIONS",
    "APPROVAL_DECISIONS",
    "APPROVER_ROLES",
    "EMPLOYEE_ROLES",
    "EXECUTION_STATUSES",
    "REQUEST_CATEGORIES",
    "WORKFLOW_STATES",
    "ApprovalDecision",
    "ApproverRole",
    "EmployeeRole",
    "ExecutionStatus",
    "RequestCategory",
    "WorkflowState",
    "validate_state_transition",
]
