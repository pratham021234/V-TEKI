"""Centralized audit logging helper ensuring sensitive content is never logged."""

from __future__ import annotations

import json
from typing import Any
from uuid import uuid4

from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.constants import AuditStatus, Role
from app.database.base import utc_now
from app.database.connection import get_engine
from app.models.audit_log import AuditLog

# Keys explicitly stripped if a caller ever accidentally passes source wording/content.
_FORBIDDEN_DETAIL_KEYS: frozenset[str] = frozenset(
    {
        "wording",
        "source_text",
        "raw_content",
        "body_text",
        "quoted_text",
        "content",
        "snippet",
        "matched_snippet",
        "raw_snippet",
        "review_note",
        "section_text",
        "query_text",
        "text",
    }
)


def _sanitize_details(details: dict[str, Any] | None) -> str | None:
    if not details:
        return None
    safe = {k: v for k, v in details.items() if k.lower() not in _FORBIDDEN_DETAIL_KEYS}
    return json.dumps(safe, default=str, sort_keys=True) if safe else None


def new_event_id() -> str:
    return f"EVT-{uuid4().hex[:12].upper()}"


def record_audit_event(
    session: Session,
    *,
    action: str,
    resource: str,
    status: AuditStatus,
    role: str = Role.COMPLIANCE_OFFICER.value,
    user_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable audit log record inside the provided SQLAlchemy session."""
    entry = AuditLog(
        event_id=new_event_id(),
        user_id=user_id,
        role=role,
        action=action,
        resource=resource,
        status=status.value,
        details_json=_sanitize_details(details),
        created_at=utc_now(),
    )
    session.add(entry)
    session.flush()
    return entry


def record_audit_event_isolated(
    engine: Engine | None = None,
    *,
    action: str,
    resource: str,
    status: AuditStatus,
    role: str = Role.COMPLIANCE_OFFICER.value,
    user_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Best-effort audit log writer using its own committed transaction."""
    target = engine or get_engine()
    factory = sessionmaker(bind=target, autocommit=False, autoflush=False)
    try:
        with factory() as session:
            record_audit_event(
                session,
                action=action,
                resource=resource,
                status=status,
                role=role,
                user_id=user_id,
                details=details,
            )
            session.commit()
    except Exception:
        return


def list_audit_events(
    engine: Engine | None = None,
    *,
    action: str | None = None,
    resource: str | None = None,
    limit: int = 100,
) -> list[AuditLog]:
    """Read audit history ordered chronologically (oldest first)."""
    target = engine or get_engine()
    factory = sessionmaker(bind=target, autocommit=False, autoflush=False)
    with factory() as session:
        stmt = select(AuditLog).order_by(AuditLog.id).limit(limit)
        if action is not None:
            stmt = stmt.where(AuditLog.action == action)
        if resource is not None:
            stmt = stmt.where(AuditLog.resource == resource)
        return list(session.scalars(stmt).all())


def _is_audit_entry_visible(
    entry: AuditLog,
    *,
    user_id: str,
    role: str,
    authorized_doc_ids: set[str],
) -> bool:
    """Restrict non-Compliance-Officer roles to their own authorized-resource audit events."""
    if role == Role.COMPLIANCE_OFFICER.value:
        return True
    if entry.user_id != user_id:
        return False
    # Exclude events whose details reference a document outside the caller's access level.
    if entry.details_json:
        try:
            details = json.loads(entry.details_json)
            doc_id = details.get("document_id")
            if doc_id is not None and doc_id not in authorized_doc_ids:
                return False
        except (ValueError, TypeError):
            return False
    return True


def list_authorized_audit_events(
    session: Session,
    *,
    user_id: str,
    role: str,
    allowed_levels: tuple[str, ...],
    action: str | None = None,
    status: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AuditLog], int]:
    """Return audit events visible to the resolved identity with deterministic pagination."""
    from app.models.document import Document

    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if role != Role.COMPLIANCE_OFFICER.value:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if action is not None:
        stmt = stmt.where(AuditLog.action == action)
    if status is not None:
        stmt = stmt.where(AuditLog.status == status)

    authorized_doc_ids = set(
        session.scalars(
            select(Document.document_id).where(Document.access_level.in_(list(allowed_levels)))
        ).all()
    )

    visible = [
        evt
        for evt in session.scalars(stmt).all()
        if _is_audit_entry_visible(
            evt,
            user_id=user_id,
            role=role,
            authorized_doc_ids=authorized_doc_ids,
        )
    ]
    total = len(visible)
    return visible[offset : offset + limit], total


def get_authorized_audit_event(
    session: Session,
    event_id: str,
    *,
    user_id: str,
    role: str,
    allowed_levels: tuple[str, ...],
) -> AuditLog | None:
    """Fetch a single audit event only if visible to the resolved identity."""
    from app.models.document import Document

    stmt = select(AuditLog).where(AuditLog.event_id == event_id)
    if role != Role.COMPLIANCE_OFFICER.value:
        stmt = stmt.where(AuditLog.user_id == user_id)
    entry = session.scalar(stmt)
    if entry is None:
        return None
    authorized_doc_ids = set(
        session.scalars(
            select(Document.document_id).where(Document.access_level.in_(list(allowed_levels)))
        ).all()
    )
    if not _is_audit_entry_visible(
        entry,
        user_id=user_id,
        role=role,
        authorized_doc_ids=authorized_doc_ids,
    ):
        return None
    return entry
