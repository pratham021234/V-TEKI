"""Centralized backend authorization service for RegIntel (Phase 5).

Single source of truth for resolving an authenticated/demo user identity from
persistent storage and deriving their allowed document access levels from
`app.core.permissions`.

ASSESSMENT-ONLY DEMO IDENTITY NOTICE:
The `X-Demo-User-Id` mechanism resolves existing seeded demo users from SQLite
for local assessment role-switching. It is NOT production authentication.
Client-supplied roles, access levels, or permission lists are NEVER trusted.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import AccessLevel, AuditStatus, Role
from app.core.exceptions import (
    InvalidIdentityError,
    UnauthorizedAccessError,
    UnknownRoleError,
)
from app.core.permissions import (
    assert_can_access_level,
    get_allowed_access_levels,
    resolve_access_level,
    resolve_role,
)
from app.models.user import User
from app.services.audit_service import record_audit_event_isolated


@dataclass(frozen=True)
class AuthorizationContext:
    """Immutable server-derived authorization context for the active request."""

    user_id: str
    username: str
    display_name: str
    email: str
    role: Role
    allowed_access_levels: tuple[AccessLevel, ...]
    allowed_level_values: tuple[str, ...]
    is_demo: bool

    def can_access(self, access_level: str | AccessLevel) -> bool:
        target = resolve_access_level(access_level)
        return target in self.allowed_access_levels

    def assert_can_access(self, access_level: str | AccessLevel) -> None:
        assert_can_access_level(self.role, access_level)


def resolve_authorization_context(
    session: Session,
    user_id: str | None,
) -> AuthorizationContext:
    """Resolve user identity and backend role strictly from the persisted `users` table.

    Raises:
        InvalidIdentityError: If `user_id` is missing, blank, unknown, inactive,
            or assigned an unrecognized role.
    """
    bind = session.get_bind()
    engine = bind if hasattr(bind, "dispose") else None

    if not user_id or not isinstance(user_id, str) or not user_id.strip():
        record_audit_event_isolated(
            engine,
            action="IDENTITY_RESOLUTION_DENIED",
            resource="auth:identity",
            status=AuditStatus.DENIED,
            role=Role.VIEWER.value,
            user_id=None,
            details={"reason_code": "missing_user_id"},
        )
        raise InvalidIdentityError("A valid user identity is required.")

    cleaned_id = user_id.strip()
    user = session.scalar(select(User).where(User.user_id == cleaned_id))
    if user is None:
        record_audit_event_isolated(
            engine,
            action="IDENTITY_RESOLUTION_DENIED",
            resource="auth:identity",
            status=AuditStatus.DENIED,
            role=Role.VIEWER.value,
            user_id=None,
            details={"reason_code": "unknown_user_id"},
        )
        raise InvalidIdentityError("Invalid or inactive user identity.")

    if not user.is_active:
        record_audit_event_isolated(
            engine,
            action="IDENTITY_RESOLUTION_DENIED",
            resource=f"user:{user.user_id}",
            status=AuditStatus.DENIED,
            role=user.role if user.role in {r.value for r in Role} else Role.VIEWER.value,
            user_id=user.user_id,
            details={"reason_code": "inactive_user"},
        )
        raise InvalidIdentityError("Invalid or inactive user identity.")

    try:
        resolved_role = resolve_role(user.role)
        allowed_levels = get_allowed_access_levels(resolved_role)
    except UnknownRoleError as exc:
        record_audit_event_isolated(
            engine,
            action="IDENTITY_RESOLUTION_DENIED",
            resource=f"user:{user.user_id}",
            status=AuditStatus.DENIED,
            role=Role.VIEWER.value,
            user_id=user.user_id,
            details={"reason_code": "unknown_persisted_role"},
        )
        raise InvalidIdentityError("Invalid or inactive user identity.") from exc

    return AuthorizationContext(
        user_id=user.user_id,
        username=user.username,
        display_name=user.display_name,
        email=user.email,
        role=resolved_role,
        allowed_access_levels=allowed_levels,
        allowed_level_values=tuple(level.value for level in allowed_levels),
        is_demo=user.is_demo,
    )


def ensure_authorized(ctx: AuthorizationContext, access_level: str | AccessLevel) -> None:
    """Thin delegate enforcing the centralized permission policy."""
    try:
        ctx.assert_can_access(access_level)
    except UnauthorizedAccessError:
        raise
