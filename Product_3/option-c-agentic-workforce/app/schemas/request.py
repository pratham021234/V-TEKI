"""Pydantic v2 schemas for Stage 2 request intake, classification, extraction, and retrieval."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.states import RequestCategory, WorkflowState

MAX_REQUEST_TEXT_LENGTH = 10_000


class RequestSubmitPayload(BaseModel):
    """Payload accepted by ``POST /api/requests``.

    Extra fields (such as client-supplied ``role``) are forbidden so callers
    cannot attempt to inject authorization claims.
    """

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "employee_id": "EMP-001",
                    "request_text": (
                        "Please pay supplier invoice Rp 4,750,000. "
                        "Invoice number INV-2026-104."
                    ),
                }
            ]
        },
    )

    employee_id: str | None = Field(
        default=None,
        min_length=1,
        max_length=32,
        description=(
            "Synthetic employee identifier (e.g. EMP-001). May be omitted when "
            "provided via the development X-Employee-Id header."
        ),
    )
    request_text: str = Field(
        ...,
        max_length=MAX_REQUEST_TEXT_LENGTH,
        description="Original free-form employee request text (preserved permanently).",
    )

    @field_validator("employee_id")
    @classmethod
    def _clean_employee_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("employee_id cannot be empty or whitespace.")
        return cleaned

    @field_validator("request_text")
    @classmethod
    def _validate_request_text(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("request_text cannot be empty or whitespace.")
        if len(value) > MAX_REQUEST_TEXT_LENGTH:
            raise ValueError(
                f"request_text exceeds maximum length of {MAX_REQUEST_TEXT_LENGTH} characters."
            )
        return value


class ClassifyRequestOptions(BaseModel):
    """Optional request body for ``POST /api/requests/{request_id}/classify``."""

    model_config = ConfigDict(extra="forbid")

    reclassify: bool = Field(
        default=False,
        description=(
            "When true, re-runs classification and extraction on an existing "
            "request while snapshotting previous values into the audit log "
            "and avoiding duplicate extraction rows."
        ),
    )


class EmployeeSummary(BaseModel):
    """Safe employee projection returned inside request responses."""

    model_config = ConfigDict(from_attributes=True, extra="forbid")

    employee_id: str
    full_name: str
    email: str
    role: str
    department: str
    is_active: bool


class ClassificationResult(BaseModel):
    """Deterministic rule-based classification output.

    NOTE: ``confidence`` is a deterministic heuristic score reflecting rule
    match strength, NOT statistically measured AI/ML model accuracy.
    """

    model_config = ConfigDict(extra="forbid")

    category: RequestCategory
    confidence: float = Field(ge=0.0, le=1.0)
    matched_indicators: list[str] = Field(default_factory=list)
    category_scores: dict[str, float] = Field(default_factory=dict)
    requires_review: bool = False
    ambiguity_reason: str | None = None


class InvoiceExtractionData(BaseModel):
    """Structured fields extracted from an invoice payment request.

    Monetary normalization is intentionally deferred to Stage 3; ``amount_text``
    preserves the raw amount representation from the original request text.
    """

    model_config = ConfigDict(extra="forbid")

    category: Literal["invoice"] = "invoice"
    amount_text: str | None = None
    currency: str | None = None
    invoice_number: str | None = None
    supplier_name: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    requires_review: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class SystemAccessExtractionData(BaseModel):
    """Structured fields extracted from a system access request."""

    model_config = ConfigDict(extra="forbid")

    category: Literal["system_access"] = "system_access"
    system_name: str | None = None
    requested_access_level: str | None = None
    employee_id: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    requires_review: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class LeaveExtractionData(BaseModel):
    """Structured fields extracted from an employee leave request."""

    model_config = ConfigDict(extra="forbid")

    category: Literal["leave"] = "leave"
    leave_start_date: date | None = None
    leave_end_date: date | None = None
    leave_duration: int | None = Field(default=None, gt=0)
    leave_type: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    requires_review: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class EquipmentExtractionData(BaseModel):
    """Structured fields extracted from an equipment procurement request."""

    model_config = ConfigDict(extra="forbid")

    category: Literal["equipment"] = "equipment"
    equipment_type: str | None = None
    quantity: int | None = Field(default=None, gt=0)
    specifications: list[str] = Field(default_factory=list)
    business_justification: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    requires_review: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class UnknownExtractionData(BaseModel):
    """Fallback extraction payload when category cannot be determined reliably."""

    model_config = ConfigDict(extra="forbid")

    category: Literal["unknown"] = "unknown"
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    requires_review: bool = True
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    """Unified structured extraction bundle produced by ``extractor.py``."""

    model_config = ConfigDict(extra="forbid")

    category: RequestCategory
    currency: str | None = None
    invoice_number: str | None = None
    system_name: str | None = None
    leave_start_date: date | None = None
    leave_end_date: date | None = None
    leave_duration: int | None = None
    equipment_type: str | None = None
    confidence: float = Field(ge=0.0, le=1.0)
    requires_review: bool = False
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    extracted_data: dict[str, Any] = Field(default_factory=dict)


class ExtractionResponse(BaseModel):
    """API response view of a persisted ``RequestExtraction`` record."""

    model_config = ConfigDict(extra="forbid")

    id: str
    category: str | None = None
    amount_text: str | None = None
    amount: Decimal | None = None
    currency: str | None = None
    invoice_number: str | None = None
    system_name: str | None = None
    leave_start_date: date | None = None
    leave_end_date: date | None = None
    leave_duration: int | None = None
    equipment_type: str | None = None
    confidence: float | None = None
    requires_review: bool
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    monetary_normalization: dict[str, Any] | None = None
    extracted_data: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class RequestSubmitResponse(BaseModel):
    """API response returned by ``POST /api/requests``."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "id": "5b0c7d32-9b8f-4e6c-a2d1-3d92f7b1f001",
                    "request_id": "REQ-2026-00001",
                    "employee": {
                        "employee_id": "EMP-001",
                        "full_name": "Alex Morgan",
                        "email": "alex.morgan@workflowguard.example",
                        "role": "staff",
                        "department": "Operations",
                        "is_active": True,
                    },
                    "original_text": (
                        "Please pay supplier invoice Rp 4,750,000. "
                        "Invoice number INV-2026-104."
                    ),
                    "category": None,
                    "status": "SUBMITTED",
                    "idempotency_key": "client-key-001",
                    "content_hash": "0123456789abcdef" * 4,
                    "is_duplicate": False,
                    "created_at": "2026-12-28T16:45:00Z",
                    "updated_at": "2026-12-28T16:45:00Z",
                }
            ]
        },
    )

    id: str
    request_id: str
    employee: EmployeeSummary
    original_text: str
    category: str | None = None
    status: str
    idempotency_key: str
    content_hash: str
    is_duplicate: bool = False
    created_at: datetime
    updated_at: datetime


class PolicyDecisionResponse(BaseModel):
    """Explainable persisted policy-evaluation and approver-routing decision."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    policy_id: str
    policy_version: str
    decision: str
    request_category: str | None = None
    request_amount: str | None = None
    currency: str | None = None
    required_approver_role: str | None = None
    assigned_approver_id: str | None = None
    assigned_approver_name: str | None = None
    selection_strategy: str | None = None
    rule_matched: str | None = None
    decision_reason: str
    routing_status: str
    requires_human_intervention: bool
    decision_context: dict[str, Any] = Field(default_factory=dict)
    evaluated_at: datetime


class EvaluatePolicyOptions(BaseModel):
    """Optional request body for ``POST /api/requests/{request_id}/evaluate-policy``.

    Extra fields (such as client-supplied ``approver_id`` or ``role``) are
    explicitly rejected so callers cannot override deterministic routing.
    """

    model_config = ConfigDict(extra="forbid")

    reevaluate: bool = Field(
        default=False,
        description=(
            "Explicitly re-evaluate policy for an already pending request. "
            "Ordinary repeated calls return the existing assignment."
        ),
    )


class EvaluatePolicyResponse(BaseModel):
    """Response returned by ``POST /api/requests/{request_id}/evaluate-policy``."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    status: WorkflowState | str
    required_approver_role: str | None = None
    assigned_approver_id: str | None = None
    already_routed: bool = False
    reevaluated: bool = False
    policy_decision: PolicyDecisionResponse


class RequestApprovalSummary(BaseModel):
    """Current approval summary embedded in ``GET /api/requests/{request_id}``."""

    model_config = ConfigDict(extra="forbid")

    approval_id: str
    decision: str
    approver_id: str
    approver_name: str
    approver_role: str
    decision_comment: str | None = None
    decided_at: datetime | None = None
    approved_at: datetime | None = None
    policy_version: str
    is_pending: bool


class RequestDetailResponse(BaseModel):
    """Detailed API view returned by ``GET /api/requests/{request_id}``."""

    model_config = ConfigDict(extra="forbid")

    id: str
    request_id: str
    employee: EmployeeSummary
    original_text: str
    category: str | None = None
    status: str
    idempotency_key: str
    content_hash: str
    required_approver_role: str | None = None
    extraction: ExtractionResponse | None = None
    policy_decision: PolicyDecisionResponse | None = None
    approval: RequestApprovalSummary | None = None
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    created_at: datetime
    updated_at: datetime


class RequestListItemResponse(BaseModel):
    """Compact request row returned in paginated list responses."""

    model_config = ConfigDict(extra="forbid")

    id: str
    request_id: str
    employee_id: str
    employee_name: str
    category: str | None = None
    status: str
    requires_review: bool | None = None
    original_text_preview: str
    created_at: datetime
    updated_at: datetime


class RequestListResponse(BaseModel):
    """Paginated response returned by ``GET /api/requests``."""

    model_config = ConfigDict(extra="forbid")

    items: list[RequestListItemResponse]
    total: int
    page: int
    page_size: int
    total_pages: int


class ClassifyRequestResponse(BaseModel):
    """Response returned by ``POST /api/requests/{request_id}/classify``."""

    model_config = ConfigDict(extra="forbid")

    request_id: str
    previous_status: str
    status: WorkflowState | str
    category: str
    requires_review: bool
    reclassified: bool = False
    already_processed: bool = False
    classification: ClassificationResult | None = None
    extraction: ExtractionResponse
    missing_fields: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    processed_at: datetime
