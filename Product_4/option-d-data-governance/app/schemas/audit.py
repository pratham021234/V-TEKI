"""Read-only Pydantic schema for append-only governance audit events."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict


class AuditLogResponse(BaseModel):
    """Safe read-only representation of an audit trail record."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    event_id: str
    source_id: str | None = None
    finding_id: str | None = None
    actor: str
    action: str
    entity_type: str
    entity_id: str
    previous_status: str | None = None
    new_status: str | None = None
    details: dict[str, Any]
    timestamp: datetime
