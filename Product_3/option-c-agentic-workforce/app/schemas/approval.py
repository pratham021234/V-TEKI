"""Pydantic v2 schemas for Stage 5 human approval, rejection, queue, and history."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.schemas.request import EmployeeSummary, RequestApprovalSummary

MAX_DECISION_COMMENT_LENGTH = 2_000


class ApproveRequestPayload(BaseModel):
    """Optional payload for ``POST /api/requests/{request_id}/approve``.

    Extra fields (such as client-supplied ``approver_id``, ``role``,
    ``decision``, ``status``, or ``decided_at``) are strictly forbidden.
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {"comment": "Reviewed the invoice and supporting details."}
            ]
        },
    )

    comment: str | None = Field(
        default=None,
        max_length=MAX_DECISION_COMMENT_LENGTH,
        description="Optional approval comment (max 2,000 characters).",
    )

    @field_validator("comment")
    @classmethod
    def _clean_optional_comment(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if len(cleaned) > MAX_DECISION_COMMENT_LENGTH:
            raise ValueError(
                f"comment exceeds maximum length of {MAX_DECISION_COMMENT_LENGTH} characters."
            )
        return cleaned or None


class RejectRequestPayload(BaseModel):
    """Payload for ``POST /api/requests/{request_id}/reject``.

    A non-empty rejection reason is mandatory. Extra fields are strictly forbidden.
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "comment": (
                        "The invoice does not include sufficient supporting documentation."
                    )
                }
            ]
        },
    )

    comment: str = Field(
        ...,
        max_length=MAX_DECISION_COMMENT_LENGTH,
        description="Mandatory human rejection reason (max 2,000 characters).",
    )

    @field_validator("comment")
    @classmethod
    def _require_nonempty_comment(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Rejection comment is required and cannot be empty or whitespace.")
        if len(cleaned) > MAX_DECISION_COMMENT_LENGTH:
            raise ValueError(
                f"comment exceeds maximum length of {MAX_DECISION_COMMENT_LENGTH} characters."
            )
        return cleaned


class ApprovalDecisionResponse(BaseModel):
    """Response returned by ``/approve`` and ``/reject`` endpoints."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    approval_id: str
    status: str
    decision: str
    approver_id: str
    approver_name: str
    approver_role: str
    decision_comment: str | None = None
    decided_at: datetime
    approved_at: datetime | None = None
    policy_version: str


class PendingApprovalQueueItem(BaseModel):
    """Single item returned by ``GET /api/approvals/my-pending``."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    request_id: str
    category: str | None = None
    status: str
    submitter: EmployeeSummary
    submitted_at: datetime
    assigned_at: datetime
    required_role: str
    policy_version: str
    policy_reason: str | None = None
    amount_text: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    extraction_summary: dict[str, Any] = Field(default_factory=dict)


class PendingApprovalQueueResponse(BaseModel):
    """Paginated response returned by ``GET /api/approvals/my-pending``."""

    model_config = ConfigDict(extra="forbid")

    approver_id: str
    items: list[PendingApprovalQueueItem]
    total: int
    page: int
    page_size: int
    total_pages: int


class ApprovalHistoryItem(BaseModel):
    """Single decision record returned by ``GET /api/approvals/my-history``."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    request_id: str
    category: str | None = None
    request_status: str
    decision: str
    decision_comment: str | None = None
    decided_at: datetime | None = None
    approved_at: datetime | None = None
    policy_version: str
    submitter_employee_id: str
    submitter_name: str
    amount_text: str | None = None
    amount: Decimal | None = None
    currency: str | None = None


class ApprovalHistoryResponse(BaseModel):
    """Paginated response returned by ``GET /api/approvals/my-history``."""

    model_config = ConfigDict(extra="forbid")

    approver_id: str
    items: list[ApprovalHistoryItem]
    total: int
    page: int
    page_size: int
    total_pages: int
