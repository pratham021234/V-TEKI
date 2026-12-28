"""FastAPI dependency injection for DB sessions and backend-resolved identity."""

from __future__ import annotations

from collections.abc import Generator

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.core.exceptions import InvalidIdentityError
from app.database.connection import get_db
from app.services.authorization_service import (
    AuthorizationContext,
    resolve_authorization_context,
)


def get_db_session() -> Generator[Session, None, None]:
    """Yield a SQLAlchemy session per request."""
    yield from get_db()


def get_auth_context(
    x_demo_user_id: str | None = Header(default=None, alias="X-Demo-User-Id"),
    session: Session = Depends(get_db_session),
) -> AuthorizationContext:
    """Resolve user identity and backend role strictly from SQLite.

    NOTE: Assessment-only demo identity mechanism. Never accepts client-supplied
    role or permission claims.
    """
    try:
        return resolve_authorization_context(session, x_demo_user_id)
    except InvalidIdentityError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
        ) from exc
