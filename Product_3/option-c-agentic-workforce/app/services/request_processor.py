"""Coordinated Stage 2–3 classification, extraction, and IDR normalization pipeline."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.states import RequestCategory, WorkflowState, validate_state_transition
from app.models.employee import Employee
from app.models.extraction import RequestExtraction
from app.models.request import Request
from app.schemas.request import ClassificationResult
from app.services.audit_service import AuditAction, record_audit_event
from app.services.classifier import classify_request
from app.services.extractor import DEFAULT_REFERENCE_TIMEZONE, extract_request_data
from app.services.money_parser import MoneyParseStatus, parse_idr_amount

logger = logging.getLogger(__name__)


class RequestProcessorError(Exception):
    """Domain exception carrying an HTTP status code for processing failures."""

    def __init__(self, message: str, *, status_code: int, error_code: str) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class RequestNotFoundError(RequestProcessorError):
    """Raised when a request cannot be found by human-readable ID or UUID."""

    def __init__(self, request_identifier: str) -> None:
        super().__init__(
            f"Request '{request_identifier}' was not found.",
            status_code=404,
            error_code="request_not_found",
        )


class InvalidProcessingStateError(RequestProcessorError):
    """Raised when classification/reclassification is disallowed in the current state."""

    def __init__(self, request_id: str, current_status: str) -> None:
        super().__init__(
            f"Request '{request_id}' in status '{current_status}' cannot be classified.",
            status_code=409,
            error_code="invalid_state_transition",
        )


@dataclass(frozen=True)
class ProcessResult:
    """Output bundle returned by ``process_request``."""

    request: Request
    extraction: RequestExtraction
    previous_status: str
    classification: ClassificationResult | None
    reclassified: bool
    already_processed: bool
    processed_at: datetime


def find_request(db: Session, request_identifier: str) -> Request | None:
    """Locate a request by human-readable ``request_id`` or UUID ``id``."""
    cleaned = (request_identifier or "").strip()
    if not cleaned:
        return None
    stmt = select(Request).where(
        or_(Request.request_id == cleaned, Request.id == cleaned)
    )
    return db.scalar(stmt)


def get_request_extraction(db: Session, request_db_id: str) -> RequestExtraction | None:
    """Return the persisted extraction record for a request, if present."""
    stmt = (
        select(RequestExtraction)
        .where(RequestExtraction.request_id == request_db_id)
        .order_by(RequestExtraction.created_at.desc())
        .limit(1)
    )
    return db.scalar(stmt)


def _snapshot_extraction(extraction: RequestExtraction) -> dict:
    return {
        "extraction_id": extraction.id,
        "category": extraction.category,
        "amount": f"{extraction.amount:.2f}" if extraction.amount is not None else None,
        "currency": extraction.currency,
        "invoice_number": extraction.invoice_number,
        "system_name": extraction.system_name,
        "leave_start_date": extraction.leave_start_date.isoformat() if extraction.leave_start_date else None,
        "leave_end_date": extraction.leave_end_date.isoformat() if extraction.leave_end_date else None,
        "leave_duration": extraction.leave_duration,
        "equipment_type": extraction.equipment_type,
        "confidence": extraction.confidence,
        "requires_review": extraction.requires_review,
        "missing_fields": list(extraction.missing_fields or []),
        "extracted_data": dict(extraction.extracted_data or {}),
    }


def process_request(
    db: Session,
    request_identifier: str,
    *,
    reclassify: bool = False,
    actor_id: str | None = None,
    reference_date: date | None = None,
    reference_tz: str = DEFAULT_REFERENCE_TIMEZONE,
) -> ProcessResult:
    """Run deterministic classification & extraction on a persisted request.

    State behavior in Stage 2:
    - Incomplete, ambiguous, or unknown requests transition to ``NEEDS_INFO``.
    - Complete, unambiguous requests remain in ``VALIDATING`` until Stage 4
      implements policy-based routing (``PENDING_APPROVAL`` is NOT set here).
    - Repeating classification with ``reclassify=False`` returns the existing
      extraction without inserting duplicates or extra audit events.
    - Reclassifying with ``reclassify=True`` updates the existing extraction
      row in place while preserving the prior snapshot in an append-only
      ``REQUEST_RECLASSIFIED`` audit log entry.
    """
    request = find_request(db, request_identifier)
    if request is None:
        raise RequestNotFoundError(request_identifier)

    owner = db.get(Employee, request.employee_id)
    effective_actor = (actor_id or "").strip() or (owner.employee_id if owner else "SYSTEM")
    previous_status = request.status
    existing_extraction = get_request_extraction(db, request.id)

    # Idempotent short-circuit when already processed and reclassify is not requested.
    if existing_extraction is not None and not reclassify:
        return ProcessResult(
            request=request,
            extraction=existing_extraction,
            previous_status=previous_status,
            classification=None,
            reclassified=False,
            already_processed=True,
            processed_at=existing_extraction.created_at,
        )

    # Enforce centralized state transition rules.
    allowed_reclassify_states = {WorkflowState.VALIDATING.value, WorkflowState.NEEDS_INFO.value, WorkflowState.SUBMITTED.value}
    if previous_status not in allowed_reclassify_states:
        raise InvalidProcessingStateError(request.request_id, previous_status)

    if previous_status != WorkflowState.VALIDATING.value and not validate_state_transition(
        previous_status, WorkflowState.VALIDATING
    ):
        raise InvalidProcessingStateError(request.request_id, previous_status)

    previous_category = request.category
    previous_snapshot = _snapshot_extraction(existing_extraction) if existing_extraction else None

    try:
        # Step 2: Transition into VALIDATING and record start event.
        request.status = WorkflowState.VALIDATING.value
        record_audit_event(
            db,
            action=AuditAction.REQUEST_CLASSIFICATION_STARTED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=previous_status,
            new_status=WorkflowState.VALIDATING,
            details={"request_id": request.request_id, "reclassify": reclassify},
        )

        # Steps 3–4: Classify and extract structured information.
        classification = classify_request(request.original_text)
        extraction_result = extract_request_data(
            request.original_text,
            classification,
            requester_employee_id=owner.employee_id if owner else None,
            reference_date=reference_date,
            reference_tz=reference_tz,
        )

        # Record classification event before monetary normalization begins.
        record_audit_event(
            db,
            action=AuditAction.REQUEST_CLASSIFIED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=WorkflowState.VALIDATING,
            new_status=WorkflowState.VALIDATING,
            details={
                "request_id": request.request_id,
                "category": classification.category.value,
                "confidence": classification.confidence,
                "requires_review": classification.requires_review,
                "matched_indicators": classification.matched_indicators,
                "ambiguity_reason": classification.ambiguity_reason,
            },
        )

        # Stage 3: Deterministic IDR monetary normalization for invoice requests.
        normalized_amount = None
        resolved_currency = extraction_result.currency
        missing_fields = list(extraction_result.missing_fields)
        warnings = list(extraction_result.warnings)
        extracted_data = dict(extraction_result.extracted_data)
        money_review_required = False
        money_audit_action: AuditAction | None = None
        money_audit_details: dict | None = None
        raw_amount_text: str | None = None

        if extraction_result.category == RequestCategory.INVOICE:
            raw_amount_text = extracted_data.get("amount_text")
            candidate_amounts = extracted_data.get("candidate_amounts") or None

            record_audit_event(
                db,
                action=AuditAction.MONETARY_NORMALIZATION_STARTED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=WorkflowState.VALIDATING,
                new_status=WorkflowState.VALIDATING,
                details={
                    "request_id": request.request_id,
                    "original_amount_text": raw_amount_text,
                    "currency": extraction_result.currency,
                },
            )

            parse_result = parse_idr_amount(
                raw_amount_text,
                default_currency=None,
                candidate_amounts=candidate_amounts,
            )
            extracted_data["monetary_normalization"] = parse_result.to_summary_dict()

            if parse_result.success and parse_result.normalized_amount is not None:
                normalized_amount = parse_result.normalized_amount
                resolved_currency = parse_result.currency
                extracted_data["amount"] = f"{normalized_amount:.2f}"
                money_audit_action = AuditAction.MONETARY_NORMALIZATION_COMPLETED
                money_audit_details = {
                    "request_id": request.request_id,
                    "original_amount_text": parse_result.original_amount_text,
                    "normalized_amount": f"{normalized_amount:.2f}",
                    "currency": parse_result.currency,
                    "parse_status": parse_result.parse_status.value,
                }
            else:
                money_review_required = True
                extracted_data["amount"] = None
                if (
                    parse_result.error_message
                    and parse_result.error_message not in warnings
                ):
                    warnings.append(parse_result.error_message)
                if parse_result.parse_status == MoneyParseStatus.MISSING:
                    if "amount_text" not in missing_fields:
                        missing_fields.append("amount_text")
                else:
                    if "valid_amount" not in missing_fields:
                        missing_fields.append("valid_amount")

                # Protect previously normalized valid value from being wiped on unrelated reprocessing.
                if (
                    existing_extraction is not None
                    and existing_extraction.amount is not None
                    and existing_extraction.extracted_data.get("amount_text") == raw_amount_text
                    and existing_extraction.extracted_data.get("monetary_normalization", {}).get("status")
                    == MoneyParseStatus.NORMALIZED.value
                ):
                    normalized_amount = existing_extraction.amount
                    warnings.append(
                        "Preserved previously normalized amount during reprocessing."
                    )

                if parse_result.parse_status == MoneyParseStatus.INVALID:
                    money_audit_action = AuditAction.MONETARY_NORMALIZATION_FAILED
                else:
                    money_audit_action = AuditAction.MONETARY_NORMALIZATION_REQUIRES_REVIEW

                money_audit_details = {
                    "request_id": request.request_id,
                    "original_amount_text": parse_result.original_amount_text,
                    "currency": parse_result.currency,
                    "parse_status": parse_result.parse_status.value,
                    "error_code": parse_result.error_code,
                    "error_message": parse_result.error_message,
                }

            extracted_data["warnings"] = warnings
            extracted_data["missing_fields"] = missing_fields

        # Steps 5–6: Decide Stage 2–3 terminal status (never PENDING_APPROVAL).
        needs_info = bool(
            extraction_result.requires_review
            or classification.requires_review
            or classification.category == RequestCategory.UNKNOWN
            or missing_fields
            or money_review_required
        )
        final_status = WorkflowState.NEEDS_INFO if needs_info else WorkflowState.VALIDATING
        extracted_data["requires_review"] = needs_info

        # Step 7: Persist new extraction or update single existing record in place.
        if existing_extraction is not None:
            record_audit_event(
                db,
                action=AuditAction.REQUEST_RECLASSIFIED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=previous_status,
                new_status=final_status,
                details={
                    "request_id": request.request_id,
                    "previous_category": previous_category,
                    "new_category": extraction_result.category.value,
                    "previous_extraction": previous_snapshot,
                },
            )
            extraction_row = existing_extraction
        else:
            extraction_row = RequestExtraction(request_id=request.id)
            db.add(extraction_row)

        extraction_row.category = extraction_result.category.value
        extraction_row.amount = normalized_amount
        extraction_row.currency = resolved_currency
        extraction_row.invoice_number = extraction_result.invoice_number
        extraction_row.system_name = extraction_result.system_name
        extraction_row.leave_start_date = extraction_result.leave_start_date
        extraction_row.leave_end_date = extraction_result.leave_end_date
        extraction_row.leave_duration = extraction_result.leave_duration
        extraction_row.equipment_type = extraction_result.equipment_type
        extraction_row.confidence = extraction_result.confidence
        extraction_row.requires_review = needs_info
        extraction_row.missing_fields = missing_fields
        extraction_row.extracted_data = extracted_data

        request.category = extraction_result.category.value
        request.status = final_status.value

        # Steps 8–9: Record normalization outcome and extraction audit events.
        if money_audit_action is not None and money_audit_details is not None:
            record_audit_event(
                db,
                action=money_audit_action,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=WorkflowState.VALIDATING,
                new_status=final_status,
                details=money_audit_details,
            )
        record_audit_event(
            db,
            action=AuditAction.REQUEST_EXTRACTION_COMPLETED,
            actor_id=effective_actor,
            request_db_id=request.id,
            previous_status=WorkflowState.VALIDATING,
            new_status=final_status,
            details={
                "request_id": request.request_id,
                "category": extraction_result.category.value,
                "requires_review": needs_info,
                "missing_fields": missing_fields,
                "warnings": warnings,
            },
        )
        if needs_info:
            record_audit_event(
                db,
                action=AuditAction.REQUEST_NEEDS_INFORMATION,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=WorkflowState.VALIDATING,
                new_status=WorkflowState.NEEDS_INFO,
                details={
                    "request_id": request.request_id,
                    "missing_fields": missing_fields,
                    "ambiguity_reason": classification.ambiguity_reason,
                    "warnings": warnings,
                },
            )

        db.commit()
        db.refresh(request)
        db.refresh(extraction_row)

        return ProcessResult(
            request=request,
            extraction=extraction_row,
            previous_status=previous_status,
            classification=classification,
            reclassified=existing_extraction is not None and reclassify,
            already_processed=False,
            processed_at=datetime.now(timezone.utc),
        )
    except RequestProcessorError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Processing failed for request '%s'.", request.request_id)
        try:
            record_audit_event(
                db,
                action=AuditAction.REQUEST_CLASSIFICATION_FAILED,
                actor_id=effective_actor,
                request_db_id=request.id,
                previous_status=previous_status,
                new_status=previous_status,
                details={
                    "request_id": request.request_id,
                    "error_type": type(exc).__name__,
                },
            )
            db.commit()
        except Exception:
            db.rollback()
            logger.exception("Failed to record REQUEST_CLASSIFICATION_FAILED audit event.")
        raise
