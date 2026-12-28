"""Demo user listing and resolved current-identity endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.core.constants import DEMO_AUTH_NOTICE
from app.core.permissions import get_allowed_level_values
from app.models.user import User
from app.schemas.api import CurrentIdentityResponse, DemoUserSummary
from app.services.authorization_service import AuthorizationContext

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/demo", response_model=list[DemoUserSummary])
def list_demo_users(session: Session = Depends(get_db_session)) -> list[DemoUserSummary]:
    """List seeded assessment-only demo identities for local role switching."""
    users = session.scalars(select(User).where(User.is_demo.is_(True)).order_by(User.user_id)).all()
    return [
        DemoUserSummary(
            user_id=u.user_id,
            username=u.username,
            display_name=u.display_name,
            email=u.email,
            role=u.role,
            allowed_access_levels=get_allowed_level_values(u.role),
            is_demo=u.is_demo,
            is_active=u.is_active,
        )
        for u in users
    ]


@router.get("/me", response_model=CurrentIdentityResponse)
def get_current_identity(
    ctx: AuthorizationContext = Depends(get_auth_context),
) -> CurrentIdentityResponse:
    """Return the server-resolved identity, role, and permitted document access levels."""
    return CurrentIdentityResponse(
        user_id=ctx.user_id,
        username=ctx.username,
        display_name=ctx.display_name,
        email=ctx.email,
        role=ctx.role.value,
        allowed_access_levels=list(ctx.allowed_level_values),
        is_demo=ctx.is_demo,
        auth_notice=DEMO_AUTH_NOTICE,
    )
