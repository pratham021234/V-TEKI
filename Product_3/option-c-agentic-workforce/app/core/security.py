"""Role-based authorization and synthetic identity helpers for WorkFlowGuard.

IMPORTANT — ASSESSMENT NOTICE:
The header-based identity selector (``get_current_employee_dev``) exists ONLY
for local development and synthetic assessment testing. It is NOT
production-grade authentication (there is no SSO, JWT, OIDC, or password
verification in this stage). Even in development mode, client-supplied role
values are NEVER trusted: roles are always resolved from the database.
"""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.states import ApproverRole, EmployeeRole
from app.database.connection import get_db
from app.models.employee import Employee


class SecurityError(Exception):
    """Base error raised for authentication or authorization failures."""

    status_code: int = 403
    error_code: str = "authorization_error"

    def __init__(self, message: str, *, status_code: int | None = None, error_code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if status_code is not None:
            self.status_code = status_code
        if error_code is not None:
            self.error_code = error_code


class MissingIdentityError(SecurityError):
    """Raised when no synthetic employee identity header was supplied."""

    status_code = 401
    error_code = "missing_identity"


class UnknownEmployeeError(SecurityError):
    """Raised when an employee identifier does not exist in the directory."""

    status_code = 401
    error_code = "unknown_employee"


class InactiveEmployeeError(SecurityError):
    """Raised when a resolved employee account is inactive."""

    status_code = 403
    error_code = "inactive_employee"


class UnauthorizedRoleError(SecurityError):
    """Raised when an employee lacks the required database-backed role."""

    status_code = 403
    error_code = "unauthorized_role"


class SelfApprovalError(SecurityError):
    """Raised when a requester attempts to approve their own request."""

    status_code = 403
    error_code = "self_approval_forbidden"


def resolve_employee(db: Session, employee_id: str | None) -> Employee:
    """Resolve an employee record from the database by human-readable ``employee_id``.

    Raises ``MissingIdentityError`` for blank inputs and ``UnknownEmployeeError``
    when no matching directory entry exists.
    """
    cleaned = (employee_id or "").strip()
    if not cleaned:
        raise MissingIdentityError("Employee identity is required.")

    employee = db.scalar(select(Employee).where(Employee.employee_id == cleaned))
    if employee is None:
        raise UnknownEmployeeError(f"Unknown employee identifier: '{cleaned}'.")
    return employee


def check_employee_active(employee: Employee) -> Employee:
    """Ensure the resolved employee account is currently active."""
    if not employee.is_active:
        raise InactiveEmployeeError(
            f"Employee '{employee.employee_id}' is inactive and cannot perform actions."
        )
    return employee


def require_active_employee(db: Session, employee_id: str | None) -> Employee:
    """Resolve an employee from the database and verify active status."""
    employee = resolve_employee(db, employee_id)
    return check_employee_active(employee)


def _normalize_allowed_roles(
    required_roles: EmployeeRole | ApproverRole | str | Sequence[EmployeeRole | ApproverRole | str],
) -> frozenset[str]:
    if isinstance(required_roles, (EmployeeRole, ApproverRole)):
        return frozenset({required_roles.value})
    if isinstance(required_roles, str):
        return frozenset({required_roles.strip()})

    normalized: set[str] = set()
    for role in required_roles:
        if isinstance(role, (EmployeeRole, ApproverRole)):
            normalized.add(role.value)
        else:
            normalized.add(str(role).strip())
    return frozenset(normalized)


def has_required_role(
    employee: Employee,
    required_roles: EmployeeRole | ApproverRole | str | Sequence[EmployeeRole | ApproverRole | str],
) -> bool:
    """Return True iff the employee is active and their DB role is authorized."""
    if not employee.is_active:
        return False
    allowed = _normalize_allowed_roles(required_roles)
    if ApproverRole.MANUAL_REVIEW.value in allowed and len(allowed) == 1:
        return False
    return employee.role in allowed


def require_role(
    employee: Employee,
    required_roles: EmployeeRole | ApproverRole | str | Sequence[EmployeeRole | ApproverRole | str],
) -> Employee:
    """Verify the employee is active and possesses one of the required DB roles."""
    check_employee_active(employee)
    allowed = _normalize_allowed_roles(required_roles)
    if not has_required_role(employee, required_roles):
        allowed_text = ", ".join(sorted(allowed)) or "none"
        raise UnauthorizedRoleError(
            f"Employee '{employee.employee_id}' with role '{employee.role}' "
            f"is not authorized. Required role(s): {allowed_text}."
        )
    return employee


def ensure_not_self_approval(
    requester: Employee | str,
    approver: Employee | str,
) -> None:
    """Reject any attempt where the requester and approver are the same employee."""
    if isinstance(requester, Employee) and isinstance(approver, Employee):
        is_same = requester.id == approver.id or requester.employee_id == approver.employee_id
        requester_label = requester.employee_id
    elif isinstance(requester, Employee):
        candidate = approver.strip()
        is_same = candidate in {requester.id, requester.employee_id}
        requester_label = requester.employee_id
    elif isinstance(approver, Employee):
        candidate = requester.strip()
        is_same = candidate in {approver.id, approver.employee_id}
        requester_label = approver.employee_id
    else:
        is_same = requester.strip() == approver.strip()
        requester_label = requester.strip()

    if is_same:
        raise SelfApprovalError(
            f"Self-approval is prohibited for employee '{requester_label}'."
        )


def authorize_approver(
    db: Session,
    approver_employee_id: str | None,
    requester: Employee,
    required_roles: EmployeeRole | ApproverRole | str | Sequence[EmployeeRole | ApproverRole | str],
) -> Employee:
    """Resolve an approver from DB and enforce active, non-self, role checks.

    Never accepts a role argument supplied by an external caller or UI payload.
    """
    approver = require_active_employee(db, approver_employee_id)
    ensure_not_self_approval(requester, approver)
    return require_role(approver, required_roles)


def get_current_employee_dev(
    x_employee_id: str | None = Header(default=None, alias=settings.dev_identity_header),
    db: Session = Depends(get_db),
) -> Employee:
    """Development-only FastAPI dependency that resolves an active synthetic employee.

    Reads only the employee identifier header (default: ``X-Employee-Id``) and
    loads the employee's authoritative role and active flag from SQLite.
    Not intended for production authentication.
    """
    return require_active_employee(db, x_employee_id)
