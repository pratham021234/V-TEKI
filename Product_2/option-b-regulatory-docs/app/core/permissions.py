"""Centralized role-based access policy for RegIntel.

IMPORTANT:
All document, section, obligation, retrieval, and Q&A access checks MUST
delegate to this module. Do not duplicate role-to-access-level mappings
elsewhere in the codebase.

DEMO IDENTITY NOTICE:
The seeded demo identities associated with these roles are strictly for
local technical assessment and are NOT production authentication.
"""

from __future__ import annotations

from app.core.constants import AccessLevel, Role
from app.core.exceptions import (
    InvalidAccessLevelError,
    UnauthorizedAccessError,
    UnknownRoleError,
)

# Immutable single source of truth mapping each role to its authorized access levels.
ROLE_ACCESS_POLICY: dict[Role, tuple[AccessLevel, ...]] = {
    Role.VIEWER: (AccessLevel.PUBLIC,),
    Role.ANALYST: (AccessLevel.PUBLIC, AccessLevel.INTERNAL),
    Role.COMPLIANCE_OFFICER: (
        AccessLevel.PUBLIC,
        AccessLevel.INTERNAL,
        AccessLevel.RESTRICTED,
    ),
}


def resolve_role(role: str | Role) -> Role:
    """Validate and normalize a role identifier.

    Raises:
        UnknownRoleError: If the role is missing, blank, or not defined in Role.
    """
    if isinstance(role, Role):
        if role not in ROLE_ACCESS_POLICY:
            raise UnknownRoleError(f"Unknown role: '{role.value}'.")
        return role

    if not isinstance(role, str):
        raise UnknownRoleError(f"Unknown role type: {type(role).__name__}.")

    normalized = role.strip().lower()
    if not normalized:
        raise UnknownRoleError("Role cannot be empty.")

    try:
        resolved = Role(normalized)
    except ValueError as exc:
        valid = ", ".join(r.value for r in Role)
        raise UnknownRoleError(
            f"Unknown role '{role}'. Allowed roles: {valid}."
        ) from exc

    if resolved not in ROLE_ACCESS_POLICY:
        raise UnknownRoleError(f"Unknown role '{role}'.")
    return resolved


def resolve_access_level(access_level: str | AccessLevel) -> AccessLevel:
    """Validate and normalize a document access level.

    Raises:
        InvalidAccessLevelError: If the access level is not supported.
    """
    if isinstance(access_level, AccessLevel):
        return access_level

    if not isinstance(access_level, str):
        raise InvalidAccessLevelError(
            f"Invalid access level type: {type(access_level).__name__}."
        )

    normalized = access_level.strip().lower()
    try:
        return AccessLevel(normalized)
    except ValueError as exc:
        valid = ", ".join(level.value for level in AccessLevel)
        raise InvalidAccessLevelError(
            f"Invalid access level '{access_level}'. Allowed values: {valid}."
        ) from exc


def get_allowed_access_levels(role: str | Role) -> tuple[AccessLevel, ...]:
    """Return the immutable tuple of AccessLevel values granted to the given role.

    Raises:
        UnknownRoleError: If the role is not recognized.
    """
    resolved = resolve_role(role)
    return ROLE_ACCESS_POLICY[resolved]


def get_allowed_level_values(role: str | Role) -> list[str]:
    """Return lowercase string access level values authorized for the given role."""
    return [level.value for level in get_allowed_access_levels(role)]


def can_access_level(role: str | Role, access_level: str | AccessLevel) -> bool:
    """Check whether a role is authorized to view a specific document access level."""
    allowed = get_allowed_access_levels(role)
    target = resolve_access_level(access_level)
    return target in allowed


def assert_can_access_level(role: str | Role, access_level: str | AccessLevel) -> None:
    """Enforce document access permission or raise UnauthorizedAccessError."""
    resolved_role = resolve_role(role)
    target_level = resolve_access_level(access_level)
    if target_level not in ROLE_ACCESS_POLICY[resolved_role]:
        raise UnauthorizedAccessError(
            f"Role '{resolved_role.value}' is not authorized to access "
            f"'{target_level.value}' documents."
        )
