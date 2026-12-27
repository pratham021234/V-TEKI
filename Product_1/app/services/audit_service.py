"""Append-only audit logging service with sensitive-field sanitization."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger, sanitize_dict
from app.models.audit import AuditLog

logger = get_logger("audit")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def record_audit(
    db: Session,
    *,
    action: str,
    actor: str,
    actor_role: str,
    entity_type: str,
    entity_id: str | None = None,
    status: str = "success",
    details: dict[str, Any] | None = None,
    request_id: str | None = None,
    commit: bool = False,
) -> AuditLog:
    """Append an audit log entry. Never logs raw secrets or credentials."""
    merged = dict(details or {})
    if request_id:
        merged["request_id"] = request_id
    safe_details = sanitize_dict(merged)
    entry = AuditLog(
        action=action,
        actor=actor,
        actor_role=actor_role,
        entity_type=entity_type,
        entity_id=entity_id,
        status=status,
        details_json=json.dumps(safe_details, sort_keys=True),
        created_at=utc_now_iso(),
    )
    db.add(entry)
    if commit:
        db.commit()
        db.refresh(entry)
    logger.info(
        "audit action=%s actor=%s role=%s entity=%s:%s status=%s",
        action,
        actor,
        actor_role,
        entity_type,
        entity_id or "-",
        status,
    )
    return entry
