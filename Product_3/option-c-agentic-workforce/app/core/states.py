"""Centralized workflow states, domain enums, and constraint helpers.

All database CHECK constraints and future service logic should reference these
constants instead of using ad-hoc string literals.
"""

from __future__ import annotations

from enum import Enum


class WorkflowState(str, Enum):
    """Lifecycle states for an employee operations request."""

    SUBMITTED = "SUBMITTED"
    VALIDATING = "VALIDATING"
    NEEDS_INFO = "NEEDS_INFO"
    PENDING_APPROVAL = "PENDING_APPROVAL"
    REJECTED = "REJECTED"
    APPROVED = "APPROVED"
    EXECUTING = "EXECUTING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ExecutionStatus(str, Enum):
    """Execution states for a downstream mock tool invocation."""

    PENDING = "PENDING"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"


class EmployeeRole(str, Enum):
    """Supported synthetic employee directory roles."""

    STAFF = "staff"
    MANAGER = "manager"
    FINANCE_APPROVER = "finance_approver"
    IT_ADMIN = "it_admin"


class ApproverRole(str, Enum):
    """Allowed required approver role values assigned to requests."""

    MANAGER = "manager"
    FINANCE_APPROVER = "finance_approver"
    IT_ADMIN = "it_admin"
    MANUAL_REVIEW = "manual_review"


class RequestCategory(str, Enum):
    """Supported enterprise request categories."""

    INVOICE = "invoice"
    SYSTEM_ACCESS = "system_access"
    LEAVE = "leave"
    EQUIPMENT = "equipment"
    UNKNOWN = "unknown"


class ApprovalDecision(str, Enum):
    """Recorded decision values on an approval row."""

    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


WORKFLOW_STATES: tuple[str, ...] = tuple(state.value for state in WorkflowState)
EXECUTION_STATUSES: tuple[str, ...] = tuple(status.value for status in ExecutionStatus)
EMPLOYEE_ROLES: tuple[str, ...] = tuple(role.value for role in EmployeeRole)
APPROVER_ROLES: tuple[str, ...] = tuple(role.value for role in ApproverRole)
REQUEST_CATEGORIES: tuple[str, ...] = tuple(cat.value for cat in RequestCategory)
APPROVAL_DECISIONS: tuple[str, ...] = tuple(dec.value for dec in ApprovalDecision)


def sql_in_clause(values: tuple[str, ...]) -> str:
    """Build a SQL literal tuple like ('A', 'B') from trusted enum constants."""
    quoted = ", ".join(f"'{value}'" for value in values)
    return f"({quoted})"


ALLOWED_STATE_TRANSITIONS: dict[WorkflowState, frozenset[WorkflowState]] = {
    WorkflowState.SUBMITTED: frozenset(
        {
            WorkflowState.VALIDATING,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.VALIDATING: frozenset(
        {
            WorkflowState.NEEDS_INFO,
            WorkflowState.PENDING_APPROVAL,
            WorkflowState.FAILED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.NEEDS_INFO: frozenset(
        {
            WorkflowState.VALIDATING,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.PENDING_APPROVAL: frozenset(
        {
            WorkflowState.APPROVED,
            WorkflowState.REJECTED,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.APPROVED: frozenset(
        {
            WorkflowState.EXECUTING,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.EXECUTING: frozenset(
        {
            WorkflowState.COMPLETED,
            WorkflowState.FAILED,
        }
    ),
    WorkflowState.FAILED: frozenset(
        {
            WorkflowState.EXECUTING,
            WorkflowState.CANCELLED,
        }
    ),
    WorkflowState.REJECTED: frozenset(),
    WorkflowState.COMPLETED: frozenset(),
    WorkflowState.CANCELLED: frozenset(),
}


def validate_state_transition(
    current: WorkflowState | str,
    target: WorkflowState | str,
) -> bool:
    """Return True if transitioning from ``current`` to ``target`` is permitted."""
    try:
        current_state = current if isinstance(current, WorkflowState) else WorkflowState(current)
        target_state = target if isinstance(target, WorkflowState) else WorkflowState(target)
    except ValueError:
        return False
    return target_state in ALLOWED_STATE_TRANSITIONS[current_state]
