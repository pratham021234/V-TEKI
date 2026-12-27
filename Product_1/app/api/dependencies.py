"""FastAPI authentication and RBAC dependencies."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import Depends, Header
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import UserRole
from app.core.exceptions import ForbiddenError, UnauthorizedError
from app.core.security import decode_access_token
from app.database.connection import get_db
from app.models.audit import User
from app.services.audit_service import record_audit


@dataclass
class CurrentUser:
    username: str
    display_name: str
    role: str


def get_current_user(
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> CurrentUser:
    """Validate HMAC-signed bearer token and ensure the user is still active in DB."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise UnauthorizedError("Authentication required. Provide a valid Bearer token.")
    token = authorization.split(" ", 1)[1].strip()
    claims = decode_access_token(token)
    if claims is None:
        raise UnauthorizedError("Invalid or expired authentication token.")

    user = db.execute(select(User).where(User.username == claims["sub"])).scalar_one_or_none()
    if user is None or not user.is_active:
        raise UnauthorizedError("User account is inactive or no longer exists.")

    return CurrentUser(username=user.username, display_name=user.display_name, role=user.role)


def require_roles(*allowed_roles: UserRole) -> Callable[..., CurrentUser]:
    """Dependency factory enforcing backend role-based access control."""
    allowed = {r.value for r in allowed_roles}

    def _checker(
        current_user: CurrentUser = Depends(get_current_user),
        db: Session = Depends(get_db),
    ) -> CurrentUser:
        if current_user.role not in allowed:
            record_audit(
                db,
                action="authorization_denied",
                actor=current_user.username,
                actor_role=current_user.role,
                entity_type="endpoint_rbac",
                status="denied",
                details={"required_roles": sorted(allowed)},
                commit=True,
            )
            raise ForbiddenError(
                f"Role '{current_user.role}' is not authorized for this operation. "
                f"Required role: {', '.join(sorted(allowed))}."
            )
        return current_user

    return _checker


require_any_user = require_roles(UserRole.ANALYST, UserRole.ADMIN)
require_admin = require_roles(UserRole.ADMIN)
