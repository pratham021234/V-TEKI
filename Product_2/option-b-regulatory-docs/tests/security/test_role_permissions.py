"""Security tests verifying centralized role policy and demo identity definitions."""

from __future__ import annotations

import pytest

from app.core.constants import DEMO_IDENTITIES, AccessLevel, Role
from app.core.exceptions import (
    InvalidAccessLevelError,
    UnauthorizedAccessError,
    UnknownRoleError,
)
from app.core.permissions import (
    assert_can_access_level,
    can_access_level,
    get_allowed_access_levels,
    get_allowed_level_values,
)


def test_three_demo_roles_are_valid() -> None:
    assert len(DEMO_IDENTITIES) == 3
    role_values = {identity.role for identity in DEMO_IDENTITIES}
    assert role_values == {Role.VIEWER, Role.ANALYST, Role.COMPLIANCE_OFFICER}

    for identity in DEMO_IDENTITIES:
        levels = get_allowed_access_levels(identity.role)
        assert len(levels) >= 1


def test_viewer_only_receives_public_access() -> None:
    assert get_allowed_access_levels("viewer") == (AccessLevel.PUBLIC,)
    assert get_allowed_level_values("VIEWER") == ["public"]
    assert can_access_level("viewer", "public") is True
    assert can_access_level("viewer", "internal") is False
    assert can_access_level("viewer", "restricted") is False

    with pytest.raises(UnauthorizedAccessError):
        assert_can_access_level("viewer", AccessLevel.INTERNAL)
    with pytest.raises(UnauthorizedAccessError):
        assert_can_access_level("viewer", AccessLevel.RESTRICTED)


def test_analyst_cannot_receive_restricted_access() -> None:
    assert get_allowed_access_levels("analyst") == (
        AccessLevel.PUBLIC,
        AccessLevel.INTERNAL,
    )
    assert get_allowed_level_values("analyst") == ["public", "internal"]
    assert can_access_level("analyst", "public") is True
    assert can_access_level("analyst", "internal") is True
    assert can_access_level("analyst", "restricted") is False

    with pytest.raises(UnauthorizedAccessError):
        assert_can_access_level("analyst", AccessLevel.RESTRICTED)


def test_compliance_officer_receives_all_three_access_levels() -> None:
    assert get_allowed_access_levels("compliance_officer") == (
        AccessLevel.PUBLIC,
        AccessLevel.INTERNAL,
        AccessLevel.RESTRICTED,
    )
    assert can_access_level("compliance_officer", "public") is True
    assert can_access_level("compliance_officer", "internal") is True
    assert can_access_level("compliance_officer", "restricted") is True
    assert_can_access_level("compliance_officer", AccessLevel.RESTRICTED)


@pytest.mark.parametrize("bad_role", ["admin", "superuser", "root", "", "   ", "unknown_role"])
def test_unknown_roles_are_rejected(bad_role: str) -> None:
    with pytest.raises(UnknownRoleError):
        get_allowed_access_levels(bad_role)


def test_unknown_role_is_permission_error_subclass() -> None:
    with pytest.raises(PermissionError):
        get_allowed_access_levels("nonexistent")


def test_invalid_access_level_is_rejected() -> None:
    with pytest.raises(InvalidAccessLevelError):
        can_access_level("compliance_officer", "top_secret")
