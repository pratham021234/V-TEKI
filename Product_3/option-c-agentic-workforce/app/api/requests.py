"""FastAPI endpoints for Stage 2 request intake, classification, extraction, and retrieval."""

from __future__ import annotations

import math
from datetime import date, datetime, time, timezone

from fastapi import APIRouter, Depends, Header, Query, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.core.config import get_settings
from app.core.security import get_current_employee_dev, require_active_employee
from app.core.states import ApprovalDecision, RequestCategory, WorkflowState
from app.database.connection import get_db
from app.models.employee import Employee
from app.models.extraction import RequestExtraction
from app.models.request import Request
from app.schemas.approval import (
    ApprovalDecisionResponse,
    ApproveRequestPayload,
    RejectRequestPayload,
)
from app.schemas.request import (
    ClassifyRequestOptions,
    ClassifyRequestResponse,
    EmployeeSummary,
    EvaluatePolicyOptions,
    EvaluatePolicyResponse,
    ExtractionResponse,
    PolicyDecisionResponse,
    RequestDetailResponse,
    RequestListItemResponse,
    RequestListResponse,
    RequestSubmitPayload,
    RequestSubmitResponse,
)
from app.services.approval_router import evaluate_and_route_request
from app.services.approval_service import (
    build_request_approval_summary,
    decide_request,
)
from app.services.intake import submit_request
from app.services.request_processor import (
    RequestNotFoundError,
    find_request,
    get_request_extraction,
    process_request,
)

router = APIRouter(prefix="/requests", tags=["requests"])
_settings = get_settings()


def _to_extraction_response(extraction: RequestExtraction) -> ExtractionResponse:
    extracted_data = dict(extraction.extracted_data or {})
    raw_warnings = extracted_data.get("warnings", [])
    warnings = [str(w) for w in raw_warnings] if isinstance(raw_warnings, list) else []
    monetary_norm = extracted_data.get("monetary_normalization")
    if monetary_norm is not None and not isinstance(monetary_norm, dict):
        monetary_norm = None
    return ExtractionResponse(
        id=extraction.id,
        category=extraction.category,
        amount_text=extracted_data.get("amount_text"),
        amount=extraction.amount,
        currency=extraction.currency,
        invoice_number=extraction.invoice_number,
        system_name=extraction.system_name,
        leave_start_date=extraction.leave_start_date,
        leave_end_date=extraction.leave_end_date,
        leave_duration=extraction.leave_duration,
        equipment_type=extraction.equipment_type,
        confidence=extraction.confidence,
        requires_review=extraction.requires_review,
        missing_fields=list(extraction.missing_fields or []),
        warnings=warnings,
        monetary_normalization=monetary_norm,
        extracted_data=extracted_data,
        created_at=extraction.created_at,
    )


def _to_employee_summary(employee: Employee) -> EmployeeSummary:
    return EmployeeSummary.model_validate(employee)


def _to_policy_decision_response(raw: dict | None) -> PolicyDecisionResponse | None:
    if not isinstance(raw, dict):
        return None
    return PolicyDecisionResponse.model_validate(raw)


@router.post(
    "",
    response_model=RequestSubmitResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Submit a new employee operations request",
    description=(
        "Validates the submitting employee (from request body or development "
        "`X-Employee-Id` header), preserves the original request text verbatim, "
        "enforces idempotency via optional `Idempotency-Key` header, persists "
        "the request in `SUBMITTED` state, and logs a `REQUEST_SUBMITTED` audit "
        "event.\n\n"
        "**Idempotency guidance:** Clients retrying a submission should supply "
        "a stable `Idempotency-Key` header. If omitted, a fresh key is generated "
        "for each submission."
    ),
    responses={
        status.HTTP_200_OK: {
            "model": RequestSubmitResponse,
            "description": "Idempotent replay: existing request returned without duplication.",
        },
        status.HTTP_403_FORBIDDEN: {
            "description": "Submitting employee is inactive or identity header mismatches body.",
        },
        status.HTTP_404_NOT_FOUND: {
            "description": "Submitting employee_id does not exist.",
        },
        status.HTTP_409_CONFLICT: {
            "description": "Idempotency-Key was previously used with different request content.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Payload validation failed (empty text, oversized text, or forbidden extra field).",
        },
    },
)
def create_request_endpoint(
    payload: RequestSubmitPayload,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    x_employee_id: str | None = Header(default=None, alias=_settings.dev_identity_header),
    db: Session = Depends(get_db),
) -> JSONResponse:
    result = submit_request(
        db,
        request_text=payload.request_text,
        employee_id=payload.employee_id,
        header_employee_id=x_employee_id,
        idempotency_key=idempotency_key,
    )
    body = RequestSubmitResponse(
        id=result.request.id,
        request_id=result.request.request_id,
        employee=_to_employee_summary(result.employee),
        original_text=result.request.original_text,
        category=result.request.category,
        status=result.request.status,
        idempotency_key=result.request.idempotency_key,
        content_hash=result.request.content_hash,
        is_duplicate=result.is_duplicate,
        created_at=result.request.created_at,
        updated_at=result.request.updated_at,
    )
    http_status = status.HTTP_200_OK if result.is_duplicate else status.HTTP_201_CREATED
    return JSONResponse(status_code=http_status, content=body.model_dump(mode="json"))


@router.post(
    "/{request_id}/classify",
    response_model=ClassifyRequestResponse,
    status_code=status.HTTP_200_OK,
    summary="Classify a request and extract structured fields",
    description=(
        "Runs deterministic rule-based classification and structured field "
        "extraction against the request's immutable `original_text`. "
        "Incomplete, ambiguous, or unknown requests move to `NEEDS_INFO`; "
        "complete requests remain in `VALIDATING` until Stage 4 adds "
        "policy-based routing.\n\n"
        "Deterministic IDR monetary normalization (Stage 3) runs automatically "
        "for invoice requests. Approval routing (Stage 4) is intentionally not "
        "performed by this endpoint. Repeating this call with "
        "`reclassify=false` returns the existing extraction without duplicating "
        "records or audit events. Pass `reclassify=true` (query parameter or "
        "JSON body) to re-run while preserving previous values in the audit log."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Optional X-Employee-Id header supplied an unknown employee.",
        },
        status.HTTP_403_FORBIDDEN: {
            "description": "Optional X-Employee-Id header supplied an inactive employee.",
        },
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
        status.HTTP_409_CONFLICT: {
            "description": "Request is not in a state that allows classification.",
        },
    },
)
def classify_request_endpoint(
    request_id: str,
    reclassify: bool = Query(
        default=False,
        description="Re-run classification/extraction and snapshot prior values to audit history.",
    ),
    options: ClassifyRequestOptions | None = None,
    x_employee_id: str | None = Header(default=None, alias=_settings.dev_identity_header),
    db: Session = Depends(get_db),
) -> ClassifyRequestResponse:
    actor_id: str | None = None
    if x_employee_id is not None:
        actor = require_active_employee(db, x_employee_id)
        actor_id = actor.employee_id

    should_reclassify = bool(reclassify or (options.reclassify if options else False))
    processed = process_request(
        db,
        request_id,
        reclassify=should_reclassify,
        actor_id=actor_id,
    )
    extraction_response = _to_extraction_response(processed.extraction)
    return ClassifyRequestResponse(
        request_id=processed.request.request_id,
        previous_status=processed.previous_status,
        status=processed.request.status,
        category=processed.request.category or RequestCategory.UNKNOWN.value,
        requires_review=processed.extraction.requires_review,
        reclassified=processed.reclassified,
        already_processed=processed.already_processed,
        classification=processed.classification,
        extraction=extraction_response,
        missing_fields=extraction_response.missing_fields,
        warnings=extraction_response.warnings,
        processed_at=processed.processed_at,
    )


@router.post(
    "/{request_id}/evaluate-policy",
    response_model=EvaluatePolicyResponse,
    status_code=status.HTTP_200_OK,
    summary="Evaluate deterministic approval policy and route to an eligible approver",
    description=(
        "Evaluates a validated request against `data/approval_policy.yaml` and "
        "assigns an eligible, active, non-self human approver deterministically.\n\n"
        "**Security boundary:** This endpoint only assigns a pending approver "
        "(`PENDING_APPROVAL`). It never approves, rejects, or executes requests. "
        "Extra request body fields (such as `approver_id` or `role`) are rejected "
        "with HTTP 422. Incomplete, ambiguous, or unroutable requests remain in "
        "`NEEDS_INFO`."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {
            "description": "Optional X-Employee-Id header supplied an unknown employee.",
        },
        status.HTTP_403_FORBIDDEN: {
            "description": "Optional X-Employee-Id header supplied an inactive employee.",
        },
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
        status.HTTP_409_CONFLICT: {
            "description": "Request is unextracted (`SUBMITTED`) or has already left pre-approval states.",
        },
        status.HTTP_422_UNPROCESSABLE_CONTENT: {
            "description": "Invalid payload or forbidden override field (e.g., approver_id, role).",
        },
    },
)
def evaluate_policy_endpoint(
    request_id: str,
    reevaluate: bool = Query(
        default=False,
        description="Explicitly re-evaluate policy for an already pending assignment.",
    ),
    options: EvaluatePolicyOptions | None = None,
    x_employee_id: str | None = Header(default=None, alias=_settings.dev_identity_header),
    db: Session = Depends(get_db),
) -> EvaluatePolicyResponse:
    actor_id: str | None = None
    if x_employee_id is not None:
        actor = require_active_employee(db, x_employee_id)
        actor_id = actor.employee_id

    should_reevaluate = bool(reevaluate or (options.reevaluate if options else False))
    routed = evaluate_and_route_request(
        db,
        request_id,
        actor_id=actor_id,
        reevaluate=should_reevaluate,
    )
    decision_resp = PolicyDecisionResponse.model_validate(routed.policy_decision)
    return EvaluatePolicyResponse(
        request_id=routed.request.request_id,
        status=routed.request.status,
        required_approver_role=routed.request.required_approver_role,
        assigned_approver_id=decision_resp.assigned_approver_id,
        already_routed=routed.already_routed,
        reevaluated=routed.reevaluated,
        policy_decision=decision_resp,
    )


@router.post(
    "/{request_id}/approve",
    response_model=ApprovalDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Approve a request assigned to the current employee",
    description=(
        "Transitions a `PENDING_APPROVAL` request to `APPROVED` only when the "
        "current employee (from `X-Employee-Id`) is active, not the requester, "
        "holds the required role, AND is the exact assigned approver on the "
        "pending approval record. Does NOT execute any downstream integration."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Inactive, self-approval, wrong role, or not assigned approver."},
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
        status.HTTP_409_CONFLICT: {"description": "Request not pending approval or already decided."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Invalid comment or forbidden extra field."},
    },
)
def approve_request_endpoint(
    request_id: str,
    payload: ApproveRequestPayload | None = None,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ApprovalDecisionResponse:
    comment = payload.comment if payload is not None else None
    result = decide_request(
        db,
        request_id,
        actor_employee_id=current_employee.employee_id,
        decision=ApprovalDecision.APPROVED,
        comment=comment,
    )
    return ApprovalDecisionResponse(
        request_id=result.request.request_id,
        approval_id=result.approval.id,
        status=result.request.status,
        decision=result.approval.decision,
        approver_id=result.approver.employee_id,
        approver_name=result.approver.full_name,
        approver_role=result.approver.role,
        decision_comment=result.decision_comment,
        decided_at=result.decided_at,
        approved_at=result.approval.approved_at,
        policy_version=result.approval.approval_policy_version,
    )


@router.post(
    "/{request_id}/reject",
    response_model=ApprovalDecisionResponse,
    status_code=status.HTTP_200_OK,
    summary="Reject a request assigned to the current employee",
    description=(
        "Transitions a `PENDING_APPROVAL` request to `REJECTED` with a mandatory "
        "rejection reason (`comment`). Only the exact active assigned approver may "
        "reject. Leaves `approved_at` as `null` while persisting `decided_at`."
    ),
    responses={
        status.HTTP_401_UNAUTHORIZED: {"description": "Missing or unknown X-Employee-Id header."},
        status.HTTP_403_FORBIDDEN: {"description": "Inactive, self-rejection, wrong role, or not assigned approver."},
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
        status.HTTP_409_CONFLICT: {"description": "Request not pending approval or already decided."},
        status.HTTP_422_UNPROCESSABLE_CONTENT: {"description": "Missing/empty/oversized comment or forbidden extra field."},
    },
)
def reject_request_endpoint(
    request_id: str,
    payload: RejectRequestPayload,
    current_employee: Employee = Depends(get_current_employee_dev),
    db: Session = Depends(get_db),
) -> ApprovalDecisionResponse:
    result = decide_request(
        db,
        request_id,
        actor_employee_id=current_employee.employee_id,
        decision=ApprovalDecision.REJECTED,
        comment=payload.comment,
    )
    return ApprovalDecisionResponse(
        request_id=result.request.request_id,
        approval_id=result.approval.id,
        status=result.request.status,
        decision=result.approval.decision,
        approver_id=result.approver.employee_id,
        approver_name=result.approver.full_name,
        approver_role=result.approver.role,
        decision_comment=result.decision_comment,
        decided_at=result.decided_at,
        approved_at=result.approval.approved_at,
        policy_version=result.approval.approval_policy_version,
    )


@router.get(
    "",
    response_model=RequestListResponse,
    status_code=status.HTTP_200_OK,
    summary="List persisted requests with filtering and pagination",
)
def list_requests_endpoint(
    category: RequestCategory | None = Query(
        default=None,
        description="Filter by classified request category.",
    ),
    status_filter: WorkflowState | None = Query(
        default=None,
        alias="status",
        description="Filter by workflow status.",
    ),
    employee_id: str | None = Query(
        default=None,
        description="Filter by submitting human-readable employee_id (e.g. EMP-001).",
    ),
    date_from: date | None = Query(
        default=None,
        description="Include requests created on or after this UTC date (YYYY-MM-DD).",
    ),
    date_to: date | None = Query(
        default=None,
        description="Include requests created on or before this UTC date (YYYY-MM-DD).",
    ),
    page: int = Query(default=1, ge=1, description="1-based page number."),
    page_size: int = Query(default=20, ge=1, le=100, description="Items per page (max 100)."),
    db: Session = Depends(get_db),
) -> RequestListResponse | JSONResponse:
    if date_from is not None and date_to is not None and date_from > date_to:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content={
                "error": "invalid_date_range",
                "detail": "date_from cannot be after date_to.",
                "status_code": 422,
                "metadata": None,
            },
        )

    filters = []
    if category is not None:
        filters.append(Request.category == category.value)
    if status_filter is not None:
        filters.append(Request.status == status_filter.value)
    if employee_id is not None and employee_id.strip():
        filters.append(Employee.employee_id == employee_id.strip())
    if date_from is not None:
        start_dt = datetime.combine(date_from, time.min, tzinfo=timezone.utc)
        filters.append(Request.created_at >= start_dt)
    if date_to is not None:
        end_dt = datetime.combine(date_to, time.max, tzinfo=timezone.utc)
        filters.append(Request.created_at <= end_dt)

    count_stmt = select(func.count(Request.id)).join(Employee, Request.employee_id == Employee.id)
    if filters:
        count_stmt = count_stmt.where(*filters)
    total = int(db.scalar(count_stmt) or 0)

    items_stmt = (
        select(Request)
        .join(Employee, Request.employee_id == Employee.id)
        .options(
            selectinload(Request.employee),
            selectinload(Request.extractions),
        )
        .order_by(Request.created_at.desc(), Request.request_id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    if filters:
        items_stmt = items_stmt.where(*filters)

    rows = db.scalars(items_stmt).all()
    items: list[RequestListItemResponse] = []
    for req in rows:
        latest_extraction = (
            sorted(req.extractions, key=lambda x: x.created_at, reverse=True)[0]
            if req.extractions
            else None
        )
        preview = req.original_text if len(req.original_text) <= 120 else req.original_text[:117] + "..."
        items.append(
            RequestListItemResponse(
                id=req.id,
                request_id=req.request_id,
                employee_id=req.employee.employee_id,
                employee_name=req.employee.full_name,
                category=req.category,
                status=req.status,
                requires_review=latest_extraction.requires_review if latest_extraction else None,
                original_text_preview=preview,
                created_at=req.created_at,
                updated_at=req.updated_at,
            )
        )

    total_pages = math.ceil(total / page_size) if total > 0 else 0
    return RequestListResponse(
        items=items,
        total=total,
        page=page,
        page_size=page_size,
        total_pages=total_pages,
    )


@router.get(
    "/{request_id}",
    response_model=RequestDetailResponse,
    status_code=status.HTTP_200_OK,
    summary="Retrieve full details for a single request",
    responses={
        status.HTTP_404_NOT_FOUND: {"description": "Request ID not found."},
    },
)
def get_request_detail_endpoint(
    request_id: str,
    db: Session = Depends(get_db),
) -> RequestDetailResponse:
    req = find_request(db, request_id)
    if req is None:
        raise RequestNotFoundError(request_id)

    employee = db.get(Employee, req.employee_id)
    if employee is None:
        raise RequestNotFoundError(request_id)

    extraction = get_request_extraction(db, req.id)
    extraction_response = _to_extraction_response(extraction) if extraction else None
    policy_decision_response = (
        _to_policy_decision_response((extraction.extracted_data or {}).get("policy_decision"))
        if extraction
        else None
    )

    approval_summary = build_request_approval_summary(db, req.id, extraction)

    return RequestDetailResponse(
        id=req.id,
        request_id=req.request_id,
        employee=_to_employee_summary(employee),
        original_text=req.original_text,
        category=req.category,
        status=req.status,
        idempotency_key=req.idempotency_key,
        content_hash=req.content_hash,
        required_approver_role=req.required_approver_role,
        extraction=extraction_response,
        policy_decision=policy_decision_response,
        approval=approval_summary,
        missing_fields=extraction_response.missing_fields if extraction_response else [],
        warnings=extraction_response.warnings if extraction_response else [],
        created_at=req.created_at,
        updated_at=req.updated_at,
    )
