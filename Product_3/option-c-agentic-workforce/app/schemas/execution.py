"""Pydantic v2 schemas for Stage 7 execution orchestration, retries, and idempotency."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class ExecuteRequestPayload(BaseModel):
    """Strict optional body for ``POST /api/requests/{request_id}/execute``.

    Extra fields (such as ``approved``, ``approver_id``, ``role``, ``adapter``,
    ``failure_mode``, or ``external_reference``) are strictly forbidden.
    """

    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(
        default=None,
        max_length=500,
        description="Optional operational note (never used for authorization or routing).",
    )


class RetryRequestPayload(BaseModel):
    """Strict optional body for ``POST /api/requests/{request_id}/retry``.

    Failure modes, adapter names, and approval overrides cannot be supplied
    by API callers.
    """

    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(
        default=None,
        max_length=500,
        description="Optional operator retry reason recorded in audit metadata.",
    )


class ExecutionAttemptRecord(BaseModel):
    """Immutable snapshot of a single execution attempt."""

    model_config = ConfigDict(extra="forbid")

    attempt_number: int = Field(..., ge=1)
    status: str
    integration_name: str
    operation: str
    started_at: datetime
    completed_at: datetime | None = None
    duration_ms: float | None = None
    external_reference: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    simulated: bool = True


class ExecutionResponse(BaseModel):
    """Structured API response representing a logical tool execution record."""

    model_config = ConfigDict(extra="forbid")

    execution_id: str
    request_id: str
    request_status: str
    execution_key: str
    idempotency_key: str
    integration_name: str
    operation: str
    category: str | None = None
    execution_status: str
    attempt_number: int
    max_attempts: int
    external_reference: str | None = None
    error_code: str | None = None
    error_message: str | None = None
    simulated: bool = True
    duplicate_suppressed: bool = False
    recovery_required: bool = False
    started_at: datetime | None = None
    completed_at: datetime | None = None
    attempts: list[ExecutionAttemptRecord] = Field(default_factory=list)
    simulation_result: dict[str, Any] = Field(default_factory=dict)
