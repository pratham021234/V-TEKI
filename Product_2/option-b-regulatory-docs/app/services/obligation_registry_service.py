"""Idempotent obligation register synchronization, query, and extraction-review services.

Authoritative source-of-truth split:
    - Mandatory obligation register (`obligations` SQLite table):
      Authoritative store for eligible mandatory obligations (`requirement` and
      `prohibition` with extraction confidence >= 0.70) and human review decisions.
    - Full extraction classification artifact (`data/processed/obligation_extraction.json`):
      Authoritative read-only view for ALL extracted statements (including excluded
      `permission`, `guidance`, and `uncertain` items).
"""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any

from pydantic import ValidationError
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.config import get_settings
from app.core.constants import (
    MANDATORY_OBLIGATION_TYPES,
    MEDIUM_CONFIDENCE_THRESHOLD,
    AuditStatus,
    ConfidenceLevel,
    DeadlineKind,
    ObligationType,
    RegistrySyncOutcome,
    ReviewStatus,
    Role,
)
from app.core.exceptions import (
    ObligationExtractionError,
    ObligationNotFoundError,
    SourceIntegrityError,
)
from app.core.permissions import assert_can_access_level, get_allowed_level_values
from app.database.base import utc_now
from app.database.connection import get_engine
from app.database.init_db import init_db
from app.models.document import Document
from app.models.document_section import DocumentSection
from app.models.obligation import Obligation
from app.models.user import User
from app.repositories import document_repository, obligation_repository
from app.schemas.obligation import (
    AdditionalTimingExpression,
    ExtractedStatement,
    ExtractionRunOutput,
    NormalizedDeadline,
)
from app.schemas.obligation_registry import (
    ExtractionReviewResponse,
    ObligationListResponse,
    ObligationQueryFilters,
    ObligationRecord,
    ObligationSyncItemResult,
    ObligationSyncSummary,
)
from app.services.audit_service import record_audit_event, record_audit_event_isolated
from app.services.obligation_extractor import DEFAULT_EXTRACTION_OUTPUT_PATH


def obligation_to_record(obl: Obligation, access_level: str) -> ObligationRecord:
    """Convert a persisted Obligation ORM row into a typed ObligationRecord."""
    deadline_norm = (
        NormalizedDeadline.model_validate_json(obl.deadline_normalized_json)
        if obl.deadline_normalized_json
        else None
    )
    additional_dl = (
        [
            AdditionalTimingExpression.model_validate(item)
            for item in json.loads(obl.additional_deadlines_json)
        ]
        if obl.additional_deadlines_json
        else []
    )
    return ObligationRecord(
        obligation_id=obl.obligation_id,
        statement_id=obl.statement_id,
        document_id=obl.document_id,
        section_ref=obl.section_ref,
        access_level=access_level,
        obligation_type=obl.obligation_type,  # type: ignore[arg-type]
        wording=obl.wording,
        normalized_summary=obl.normalized_summary,
        deadline_text=obl.deadline_text,
        deadline_type=DeadlineKind(obl.deadline_type) if obl.deadline_type else None,
        deadline_normalized=deadline_norm,
        additional_deadlines=additional_dl,
        confidence=obl.confidence,
        confidence_level=ConfidenceLevel(obl.confidence_level) if obl.confidence_level else None,
        review_required=obl.review_required,
        uncertainty_reason=obl.uncertainty_reason,
        review_status=ReviewStatus(obl.review_status),
        reviewed_by=obl.reviewed_by,
        reviewed_at=obl.reviewed_at,
        review_note=obl.review_note,
        revision_review_required=obl.revision_review_required,
        source_hash=obl.document_content_hash,
        start_offset=obl.start_offset,
        end_offset=obl.end_offset,
        created_at=obl.created_at,
        updated_at=obl.updated_at,
    )


def verify_source_span_against_db(
    session: Session,
    *,
    document_id: str,
    section_ref: str,
    source_hash: str,
    start_offset: int,
    end_offset: int,
    wording: str,
) -> tuple[Document, DocumentSection]:
    """Verify document existence, section ownership, hash match, and exact [start, end) slice."""
    doc = document_repository.get_document_by_id(session, document_id)
    if doc is None:
        raise SourceIntegrityError(f"Source document '{document_id}' does not exist in database.")

    section = session.scalar(
        select(DocumentSection).where(DocumentSection.section_ref == section_ref)
    )
    if section is None:
        raise SourceIntegrityError(
            f"Source section '{section_ref}' does not exist in database."
        )
    if section.document_id != doc.document_id:
        raise SourceIntegrityError(
            f"Source section '{section_ref}' belongs to '{section.document_id}', "
            f"not '{doc.document_id}'."
        )
    if source_hash != doc.content_hash:
        raise SourceIntegrityError(
            f"Source hash mismatch for '{document_id}': "
            f"statement={source_hash}, ingested_doc={doc.content_hash}."
        )
    raw = doc.raw_content
    if start_offset < 0 or end_offset <= start_offset or end_offset > len(raw):
        raise SourceIntegrityError(
            f"Invalid offset range [{start_offset},{end_offset}) for '{document_id}' "
            f"(document length={len(raw)})."
        )
    if raw[start_offset:end_offset] != wording:
        raise SourceIntegrityError(
            f"Exact source wording mismatch for '{section_ref}' at "
            f"[{start_offset},{end_offset})."
        )
    return doc, section


def _load_and_validate_extraction(
    extraction_output: ExtractionRunOutput | dict[str, Any] | None,
    extraction_path: Path | None,
) -> tuple[ExtractionRunOutput, str]:
    if extraction_output is not None:
        artifact_label = "<in-memory>"
        if isinstance(extraction_output, ExtractionRunOutput):
            return extraction_output, artifact_label
        try:
            return ExtractionRunOutput.model_validate(extraction_output), artifact_label
        except ValidationError as exc:
            raise ObligationExtractionError(f"Invalid extraction output schema: {exc}") from exc

    resolved_path = (extraction_path or DEFAULT_EXTRACTION_OUTPUT_PATH).resolve()
    if not resolved_path.exists():
        raise ObligationExtractionError(
            f"Extraction artifact not found: {resolved_path}. Run Phase 3 extraction first."
        )
    try:
        payload = json.loads(resolved_path.read_text(encoding="utf-8"))
        validated = ExtractionRunOutput.model_validate(payload)
    except (OSError, json.JSONDecodeError, ValidationError) as exc:
        raise ObligationExtractionError(
            f"Failed to load/validate extraction artifact '{resolved_path}': {exc}"
        ) from exc
    return validated, resolved_path.as_posix()


def _resolve_actor(session: Session, actor_user_id: str | None) -> tuple[str | None, str]:
    if actor_user_id is None:
        return None, Role.COMPLIANCE_OFFICER.value
    user = session.scalar(select(User).where(User.user_id == actor_user_id))
    if user is None:
        return None, Role.COMPLIANCE_OFFICER.value
    return user.user_id, user.role


def sync_extraction_to_registry(
    extraction_output: ExtractionRunOutput | dict[str, Any] | None = None,
    *,
    extraction_path: Path | None = None,
    engine: Engine | None = None,
    actor_user_id: str | None = None,
) -> ObligationSyncSummary:
    """Idempotently persist eligible mandatory obligations from validated Phase 3 output.

    Rules:
        - `requirement` / `prohibition` with `confidence >= 0.70` enter the register.
        - `permission`, `guidance`, `uncertain`, and low-confidence statements are excluded
          from the mandatory table and remain inspectable via extraction review.
        - Existing reviewer decisions are NEVER reset on routine re-sync of unchanged data.
        - Changed source revisions for existing IDs are flagged as `revision_conflict`
          and never silently overwrite reviewed records.
        - Any source-integrity or database error rolls back all staged writes atomically.
    """
    started_at = utc_now()
    validated, artifact_label = _load_and_validate_extraction(extraction_output, extraction_path)

    target_engine = engine or get_engine()
    init_db(target_engine)
    factory = sessionmaker(
        bind=target_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
    )

    results: list[ObligationSyncItemResult] = []
    errors: list[str] = []
    statements_examined = 0
    inserted = 0
    unchanged = 0
    requirements_persisted = 0
    prohibitions_persisted = 0
    permissions_excluded = 0
    guidance_excluded = 0
    uncertain_excluded = 0
    low_confidence_excluded = 0
    revision_conflicts = 0
    failed = 0
    rolled_back = False

    actor_id: str | None = None
    actor_role: str = Role.COMPLIANCE_OFFICER.value

    try:
        with factory() as session:
            actor_id, actor_role = _resolve_actor(session, actor_user_id)
            try:
                for doc_bundle in validated.documents:
                    for stmt in doc_bundle.statements:
                        statements_examined += 1

                        # 1. Classify eligibility (never insert permission, guidance, uncertain, or low-conf).
                        if stmt.obligation_type in {ObligationType.PERMISSION, ObligationType.GUIDANCE}:
                            if stmt.obligation_type == ObligationType.PERMISSION:
                                permissions_excluded += 1
                            else:
                                guidance_excluded += 1
                            results.append(
                                ObligationSyncItemResult(
                                    statement_id=stmt.statement_id,
                                    obligation_id=None,
                                    document_id=stmt.document_id,
                                    section_ref=stmt.section_ref,
                                    obligation_type=stmt.obligation_type,
                                    outcome=RegistrySyncOutcome.EXCLUDED_NON_MANDATORY,
                                    reason=f"'{stmt.obligation_type.value}' statements are excluded from the mandatory register.",
                                )
                            )
                            continue

                        if stmt.obligation_type == ObligationType.UNCERTAIN:
                            uncertain_excluded += 1
                            results.append(
                                ObligationSyncItemResult(
                                    statement_id=stmt.statement_id,
                                    obligation_id=None,
                                    document_id=stmt.document_id,
                                    section_ref=stmt.section_ref,
                                    obligation_type=stmt.obligation_type,
                                    outcome=RegistrySyncOutcome.EXCLUDED_UNCERTAIN,
                                    reason="Uncertain statements are retained for human review and not auto-promoted.",
                                )
                            )
                            continue

                        if (
                            stmt.obligation_type.value not in MANDATORY_OBLIGATION_TYPES
                            or stmt.confidence < MEDIUM_CONFIDENCE_THRESHOLD
                            or not stmt.in_mandatory_register
                            or not stmt.obligation_id
                        ):
                            low_confidence_excluded += 1
                            results.append(
                                ObligationSyncItemResult(
                                    statement_id=stmt.statement_id,
                                    obligation_id=None,
                                    document_id=stmt.document_id,
                                    section_ref=stmt.section_ref,
                                    obligation_type=stmt.obligation_type,
                                    outcome=RegistrySyncOutcome.EXCLUDED_LOW_CONFIDENCE,
                                    reason="Low-confidence statement is excluded from automatic mandatory registration.",
                                )
                            )
                            continue

                        # 2. Check existing record by obligation_id or statement_id BEFORE overwriting anything.
                        existing = obligation_repository.get_by_obligation_id(
                            session, stmt.obligation_id
                        )
                        if existing is None:
                            existing = obligation_repository.get_by_statement_id(
                                session, stmt.statement_id
                            )

                        if existing is not None:
                            same_revision = (
                                existing.document_content_hash == stmt.document_content_hash
                                and existing.document_id == stmt.document_id
                                and existing.section_ref == stmt.section_ref
                                and existing.start_offset == stmt.start_offset
                                and existing.end_offset == stmt.end_offset
                                and existing.wording == stmt.wording
                                and existing.obligation_type == stmt.obligation_type.value
                            )
                            if same_revision:
                                unchanged += 1
                                if existing.obligation_type == ObligationType.REQUIREMENT.value:
                                    requirements_persisted += 1
                                else:
                                    prohibitions_persisted += 1
                                results.append(
                                    ObligationSyncItemResult(
                                        statement_id=stmt.statement_id,
                                        obligation_id=existing.obligation_id,
                                        document_id=stmt.document_id,
                                        section_ref=stmt.section_ref,
                                        obligation_type=stmt.obligation_type,
                                        outcome=RegistrySyncOutcome.UNCHANGED,
                                        reason="Unchanged revision; existing record and review decision preserved.",
                                    )
                                )
                                continue

                            # Revision conflict: never silently overwrite reviewed or stored records.
                            revision_conflicts += 1
                            conflict_msg = (
                                f"{stmt.obligation_id}: incoming revision differs from stored record "
                                f"(stored_hash={existing.document_content_hash[:12]}..., "
                                f"incoming_hash={stmt.document_content_hash[:12]}...). "
                                "Existing record and review decision were preserved."
                            )
                            errors.append(conflict_msg)
                            results.append(
                                ObligationSyncItemResult(
                                    statement_id=stmt.statement_id,
                                    obligation_id=existing.obligation_id,
                                    document_id=stmt.document_id,
                                    section_ref=stmt.section_ref,
                                    obligation_type=stmt.obligation_type,
                                    outcome=RegistrySyncOutcome.REVISION_CONFLICT,
                                    reason=conflict_msg,
                                )
                            )
                            record_audit_event(
                                session,
                                action="OBLIGATION_REVISION_DETECTED",
                                resource=f"obligation:{existing.obligation_id}",
                                status=AuditStatus.FAILURE,
                                role=actor_role,
                                user_id=actor_id,
                                details={
                                    "obligation_id": existing.obligation_id,
                                    "document_id": stmt.document_id,
                                    "stored_hash": existing.document_content_hash,
                                    "incoming_hash": stmt.document_content_hash,
                                },
                            )
                            continue

                        # 3. Independently verify source existence, ownership, hash, and exact offsets.
                        try:
                            verify_source_span_against_db(
                                session,
                                document_id=stmt.document_id,
                                section_ref=stmt.section_ref,
                                source_hash=stmt.document_content_hash,
                                start_offset=stmt.start_offset,
                                end_offset=stmt.end_offset,
                                wording=stmt.wording,
                            )
                        except SourceIntegrityError as exc:
                            err_msg = f"{stmt.obligation_id}: {exc}"
                            failed += 1
                            errors.append(err_msg)
                            results.append(
                                ObligationSyncItemResult(
                                    statement_id=stmt.statement_id,
                                    obligation_id=stmt.obligation_id,
                                    document_id=stmt.document_id,
                                    section_ref=stmt.section_ref,
                                    obligation_type=stmt.obligation_type,
                                    outcome=RegistrySyncOutcome.FAILED,
                                    reason=err_msg,
                                )
                            )
                            raise

                        # 4. Stage new immutable mandatory obligation row (review_status="pending").
                        deadline_norm_json = (
                            stmt.deadline_normalized.model_dump_json()
                            if stmt.deadline_normalized is not None
                            else None
                        )
                        additional_dl_json = (
                            json.dumps([item.model_dump(mode="json") for item in stmt.additional_deadlines])
                            if stmt.additional_deadlines
                            else None
                        )
                        new_obl = Obligation(
                            obligation_id=stmt.obligation_id,
                            statement_id=stmt.statement_id,
                            document_id=stmt.document_id,
                            section_ref=stmt.section_ref,
                            obligation_type=stmt.obligation_type.value,
                            wording=stmt.wording,
                            normalized_summary=stmt.normalized_summary,
                            deadline_text=stmt.deadline_text,
                            deadline_type=stmt.deadline_type.value if stmt.deadline_type else None,
                            deadline_normalized_json=deadline_norm_json,
                            additional_deadlines_json=additional_dl_json,
                            confidence=stmt.confidence,
                            confidence_level=stmt.confidence_level.value,
                            review_required=stmt.review_required,
                            uncertainty_reason=stmt.uncertainty_reason,
                            review_status=ReviewStatus.PENDING.value,
                            reviewed_by=None,
                            reviewed_at=None,
                            review_note=None,
                            revision_review_required=False,
                            document_content_hash=stmt.document_content_hash,
                            start_offset=stmt.start_offset,
                            end_offset=stmt.end_offset,
                        )
                        obligation_repository.add_obligation(session, new_obl)
                        inserted += 1
                        if stmt.obligation_type == ObligationType.REQUIREMENT:
                            requirements_persisted += 1
                        else:
                            prohibitions_persisted += 1

                        results.append(
                            ObligationSyncItemResult(
                                statement_id=stmt.statement_id,
                                obligation_id=stmt.obligation_id,
                                document_id=stmt.document_id,
                                section_ref=stmt.section_ref,
                                obligation_type=stmt.obligation_type,
                                outcome=RegistrySyncOutcome.INSERTED,
                            )
                        )
                        record_audit_event(
                            session,
                            action="OBLIGATION_CREATED",
                            resource=f"obligation:{stmt.obligation_id}",
                            status=AuditStatus.SUCCESS,
                            role=actor_role,
                            user_id=actor_id,
                            details={
                                "obligation_id": stmt.obligation_id,
                                "statement_id": stmt.statement_id,
                                "document_id": stmt.document_id,
                                "section_ref": stmt.section_ref,
                                "obligation_type": stmt.obligation_type.value,
                                "source_hash": stmt.document_content_hash,
                            },
                        )

                record_audit_event(
                    session,
                    action="OBLIGATIONS_SYNCHRONIZED",
                    resource="obligation_register",
                    status=(
                        AuditStatus.FAILURE
                        if (failed > 0 or revision_conflicts > 0)
                        else AuditStatus.SUCCESS
                    ),
                    role=actor_role,
                    user_id=actor_id,
                    details={
                        "source_artifact": artifact_label,
                        "statements_examined": statements_examined,
                        "inserted": inserted,
                        "unchanged": unchanged,
                        "permissions_excluded": permissions_excluded,
                        "guidance_excluded": guidance_excluded,
                        "uncertain_excluded": uncertain_excluded,
                        "low_confidence_excluded": low_confidence_excluded,
                        "revision_conflicts": revision_conflicts,
                        "failed": failed,
                    },
                )
                session.commit()
            except Exception as exc:
                session.rollback()
                rolled_back = True
                inserted = 0
                requirements_persisted = 0
                prohibitions_persisted = 0
                if not isinstance(exc, SourceIntegrityError):
                    failed += 1
                    errors.append(f"{type(exc).__name__}: {exc}")
    finally:
        if rolled_back:
            record_audit_event_isolated(
                target_engine,
                action="OBLIGATIONS_SYNC_ROLLED_BACK",
                resource="obligation_register",
                status=AuditStatus.FAILURE,
                role=actor_role,
                user_id=actor_id,
                details={
                    "source_artifact": artifact_label,
                    "statements_examined": statements_examined,
                    "failed": failed,
                    "error_count": len(errors),
                },
            )

    return ObligationSyncSummary(
        source_artifact=artifact_label,
        statements_examined=statements_examined,
        inserted=inserted,
        unchanged=unchanged,
        requirements_persisted=requirements_persisted,
        prohibitions_persisted=prohibitions_persisted,
        permissions_excluded=permissions_excluded,
        guidance_excluded=guidance_excluded,
        uncertain_excluded=uncertain_excluded,
        low_confidence_excluded=low_confidence_excluded,
        revision_conflicts=revision_conflicts,
        failed=failed,
        rolled_back=rolled_back,
        started_at=started_at,
        completed_at=utc_now(),
        errors=errors,
        results=results,
    )


def list_obligations(
    filters: ObligationQueryFilters | None = None,
    *,
    engine: Engine | None = None,
    role: str | Role | None = None,
) -> ObligationListResponse:
    """Query the persistent mandatory obligation register with filtering and pagination."""
    effective_filters = (filters or ObligationQueryFilters()).model_copy(deep=True)
    if role is not None:
        role_levels = tuple(get_allowed_level_values(role))
        if effective_filters.allowed_access_levels is not None:
            effective_filters.allowed_access_levels = tuple(
                lvl for lvl in effective_filters.allowed_access_levels if lvl in role_levels
            )
        else:
            effective_filters.allowed_access_levels = role_levels

    target_engine = engine or get_engine()
    factory = sessionmaker(bind=target_engine, autocommit=False, autoflush=False)
    with factory() as session:
        rows, total, summary_counts = obligation_repository.query_obligations(
            session, effective_filters
        )
        items = [obligation_to_record(obl, access_level) for obl, access_level in rows]

    return ObligationListResponse(
        total=total,
        limit=effective_filters.limit,
        offset=effective_filters.offset,
        items=items,
        summary_counts=summary_counts,
    )


def get_obligation_detail(
    obligation_id: str,
    *,
    engine: Engine | None = None,
    role: str | Role | None = None,
) -> ObligationRecord:
    """Fetch a single obligation by ID, enforcing centralized role access when supplied."""
    target_engine = engine or get_engine()
    factory = sessionmaker(bind=target_engine, autocommit=False, autoflush=False)
    with factory() as session:
        obl = obligation_repository.get_by_obligation_id(session, obligation_id)
        if obl is None:
            raise ObligationNotFoundError(f"Obligation '{obligation_id}' not found.")
        doc = document_repository.get_document_by_id(session, obl.document_id)
        access_level = doc.access_level if doc is not None else "restricted"
        if role is not None:
            assert_can_access_level(role, access_level)
        return obligation_to_record(obl, access_level)


def get_extraction_review_statements(
    *,
    extraction_path: Path | None = None,
    document_id: str | None = None,
    obligation_type: ObligationType | None = None,
    review_required: bool | None = None,
    role: str | Role | None = None,
) -> ExtractionReviewResponse:
    """Read all Phase 3 extracted statements (including excluded permissions, guidance, uncertain)."""
    validated, artifact_label = _load_and_validate_extraction(None, extraction_path)
    allowed_levels = set(get_allowed_level_values(role)) if role is not None else None

    items: list[ExtractedStatement] = []
    counts: Counter[str] = Counter()

    for doc_bundle in validated.documents:
        if allowed_levels is not None and doc_bundle.access_level not in allowed_levels:
            continue
        if document_id is not None and doc_bundle.document_id != document_id:
            continue
        for stmt in doc_bundle.statements:
            if obligation_type is not None and stmt.obligation_type != obligation_type:
                continue
            if review_required is not None and stmt.review_required != review_required:
                continue
            items.append(stmt)
            counts[stmt.obligation_type.value] += 1

    return ExtractionReviewResponse(
        source_artifact=artifact_label,
        total=len(items),
        counts_by_type=dict(sorted(counts.items())),
        items=items,
        metadata={
            "extracted_at": validated.extracted_at.isoformat(),
            "extractor_name": validated.extractor_name,
            "total_documents": validated.total_documents,
            "total_statements_classified": validated.total_statements_classified,
        },
    )


def verify_persisted_obligations_integrity(engine: Engine | None = None) -> tuple[int, list[str]]:
    """Independently verify every persisted obligation row against its ingested source document."""
    target_engine = engine or get_engine()
    factory = sessionmaker(bind=target_engine, autocommit=False, autoflush=False)
    errors: list[str] = []
    checked = 0

    with factory() as session:
        for obl in obligation_repository.list_all_obligations(session):
            checked += 1
            try:
                verify_source_span_against_db(
                    session,
                    document_id=obl.document_id,
                    section_ref=obl.section_ref,
                    source_hash=obl.document_content_hash,
                    start_offset=obl.start_offset,
                    end_offset=obl.end_offset,
                    wording=obl.wording,
                )
            except SourceIntegrityError as exc:
                errors.append(f"{obl.obligation_id}: {exc}")

    return checked, errors


def get_default_extraction_path() -> Path:
    return get_settings().processed_data_dir / "obligation_extraction.json"
