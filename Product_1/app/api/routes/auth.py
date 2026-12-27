"""Authentication routes for seeded demo users."""

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.dependencies import CurrentUser, get_current_user
from app.core.exceptions import UnauthorizedError
from app.core.security import create_access_token, verify_password
from app.database.connection import get_db
from app.models.audit import User
from app.schemas.auth import LoginRequest, LoginResponse, UserProfile
from app.services.audit_service import record_audit

router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post("/login", response_model=LoginResponse)
def login(payload: LoginRequest, db: Session = Depends(get_db)) -> LoginResponse:
    username = payload.username.strip().lower()
    user = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
    if user is None or not user.is_active or not verify_password(payload.password, user.password_hash):
        record_audit(
            db,
            action="auth_login_failed",
            actor=username or "unknown",
            actor_role="anonymous",
            entity_type="auth",
            status="denied",
            details={"reason": "invalid_credentials"},
            commit=True,
        )
        raise UnauthorizedError("Invalid username or password.")

    token, exp = create_access_token(
        username=user.username,
        role=user.role,
        display_name=user.display_name,
    )
    record_audit(
        db,
        action="auth_login_success",
        actor=user.username,
        actor_role=user.role,
        entity_type="auth",
        status="success",
        commit=True,
    )
    return LoginResponse(
        access_token=token,
        expires_at=exp,
        user=UserProfile(username=user.username, display_name=user.display_name, role=user.role),
    )


@router.get("/me", response_model=UserProfile)
def me(current_user: CurrentUser = Depends(get_current_user)) -> UserProfile:
    return UserProfile(
        username=current_user.username,
        display_name=current_user.display_name,
        role=current_user.role,
    )
