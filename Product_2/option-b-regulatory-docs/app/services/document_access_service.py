"""Authorized document, section, and obligation access service (Phase 5).

Every operation enforces backend role permissions in SQL BEFORE fetching
document, section, or obligation content, and returns non-disclosing denials
for inaccessible resources while writing sanitized audit trail entries.
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import AuditStatus
from app.core.exceptions import SourceIntegrityError
from app.models.document import Document
from app.models.document_section import DocumentSection
from app.models.obligation import Obligation
from app.repositories import document_repository, obligation_repository
from app.schemas.obligation_registry import (
    ObligationListResponse,
    ObligationQueryFilters,
    ObligationRecord,
)
from app.services.audit_service import record_audit_event
from app.services.authorization_service import AuthorizationContext
from app.services.obligation_registry_service import (
    obligation_to_record,
    verify_source_span_against_db,
)


class ResourceNotAccessibleError(LookupError):
    """Non-disclosing error raised when a resource does not exist or is denied."""


def _commit_audit(session: Session) -> None:
    session.commit()


def list_documents_for_user(
    session: Session,
    ctx: AuthorizationContext,
    *,
    document_type: str | None = None,
    access_level: str | None = None,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[Document], int]:
    """List only documents permitted by `ctx.allowed_level_values` in SQL."""
    # If caller requests an access level outside their role, log sanitized denial & return empty set.
    if access_level is not None and access_level.strip().lower() not in ctx.allowed_level_values:
        record_audit_event(
            session,
            action="DOCUMENT_LIST_DENIED_FILTER",
            resource="documents",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "reason_code": "unauthorized_access_level_filter",
                "requested_level": access_level.strip().lower(),
            },
        )
        _commit_audit(session)
        return [], 0

    normalized_level = access_level.strip().lower() if access_level else None
    items, total = document_repository.list_authorized_documents(
        session,
        ctx.allowed_level_values,
        document_type=document_type,
        access_level=normalized_level,
        limit=limit,
        offset=offset,
    )
    record_audit_event(
        session,
        action="DOCUMENT_LIST_ACCESSED",
        resource="documents",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={"returned_count": len(items), "total_visible": total},
    )
    _commit_audit(session)
    return items, total


def get_document_for_user(
    session: Session,
    ctx: AuthorizationContext,
    document_id: str,
) -> Document:
    """Fetch a single document if authorized in SQL; otherwise log denial and raise non-disclosing error."""
    doc = document_repository.get_authorized_document(
        session,
        document_id,
        ctx.allowed_level_values,
    )
    if doc is None:
        exists_restricted = (
            session.scalar(
                select(Document.document_id).where(Document.document_id == document_id)
            )
            is not None
        )
        record_audit_event(
            session,
            action="DOCUMENT_ACCESS_DENIED",
            resource=f"document:{document_id}",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "document_id": document_id,
                "reason_code": "unauthorized_access_level" if exists_restricted else "not_found",
            },
        )
        _commit_audit(session)
        raise ResourceNotAccessibleError("Document not found or not accessible.")

    record_audit_event(
        session,
        action="DOCUMENT_ACCESSED",
        resource=f"document:{doc.document_id}",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={"document_id": doc.document_id, "access_level": doc.access_level},
    )
    _commit_audit(session)
    return doc


def list_sections_for_user(
    session: Session,
    ctx: AuthorizationContext,
    document_id: str,
) -> list[DocumentSection]:
    """List ordered sections only if parent document is authorized in SQL."""
    doc = document_repository.get_authorized_document(
        session,
        document_id,
        ctx.allowed_level_values,
    )
    if doc is None:
        exists_restricted = (
            session.scalar(
                select(Document.document_id).where(Document.document_id == document_id)
            )
            is not None
        )
        record_audit_event(
            session,
            action="SECTION_ACCESS_DENIED",
            resource=f"document:{document_id}/sections",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "document_id": document_id,
                "reason_code": "unauthorized_access_level" if exists_restricted else "not_found",
            },
        )
        _commit_audit(session)
        raise ResourceNotAccessibleError("Document not found or not accessible.")

    sections = document_repository.list_authorized_sections(
        session,
        document_id,
        ctx.allowed_level_values,
    )
    record_audit_event(
        session,
        action="SECTION_LIST_ACCESSED",
        resource=f"document:{doc.document_id}/sections",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={"document_id": doc.document_id, "section_count": len(sections)},
    )
    _commit_audit(session)
    return sections


def get_section_for_user(
    session: Session,
    ctx: AuthorizationContext,
    document_id: str,
    section_ref: str,
) -> tuple[DocumentSection, Document]:
    """Fetch a single section enforcing both document ownership and SQL-level authorization."""
    pair = document_repository.get_authorized_section(
        session,
        document_id,
        section_ref,
        ctx.allowed_level_values,
    )
    if pair is None:
        doc_exists = (
            session.scalar(
                select(Document.document_id).where(Document.document_id == document_id)
            )
            is not None
        )
        sec_owner = session.scalar(
            select(DocumentSection.document_id).where(DocumentSection.section_ref == section_ref)
        )
        if sec_owner is not None and sec_owner != document_id:
            reason_code = "cross_document_section_reference"
        elif doc_exists:
            reason_code = "unauthorized_or_missing_section"
        else:
            reason_code = "not_found"

        record_audit_event(
            session,
            action="SECTION_ACCESS_DENIED",
            resource=f"section:{section_ref}",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "document_id": document_id,
                "section_ref": section_ref,
                "reason_code": reason_code,
            },
        )
        _commit_audit(session)
        raise ResourceNotAccessibleError("Section not found or not accessible.")

    section, doc = pair
    record_audit_event(
        session,
        action="SECTION_ACCESSED",
        resource=f"section:{section.section_ref}",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={"document_id": doc.document_id, "section_ref": section.section_ref},
    )
    _commit_audit(session)
    return section, doc


def list_obligations_for_user(
    session: Session,
    ctx: AuthorizationContext,
    filters: ObligationQueryFilters,
    *,
    requested_access_level: str | None = None,
) -> ObligationListResponse:
    """Query persistent obligations strictly constrained by backend-resolved access levels."""
    effective = filters.model_copy(deep=True)
    if requested_access_level is not None:
        norm = requested_access_level.strip().lower()
        if norm not in ctx.allowed_level_values:
            record_audit_event(
                session,
                action="OBLIGATION_LIST_DENIED_FILTER",
                resource="obligations",
                status=AuditStatus.DENIED,
                role=ctx.role.value,
                user_id=ctx.user_id,
                details={
                    "reason_code": "unauthorized_access_level_filter",
                    "requested_level": norm,
                },
            )
            _commit_audit(session)
            effective.allowed_access_levels = ()
        else:
            effective.allowed_access_levels = (norm,)
    else:
        effective.allowed_access_levels = ctx.allowed_level_values

    rows, total, summary_counts = obligation_repository.query_obligations(session, effective)
    items = [obligation_to_record(obl, access_level) for obl, access_level in rows]

    if effective.allowed_access_levels:
        record_audit_event(
            session,
            action="OBLIGATION_LIST_ACCESSED",
            resource="obligations",
            status=AuditStatus.SUCCESS,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={"returned_count": len(items), "total_visible": total},
        )
        _commit_audit(session)

    return ObligationListResponse(
        total=total,
        limit=effective.limit,
        offset=effective.offset,
        items=items,
        summary_counts=summary_counts,
    )


def get_obligation_for_user(
    session: Session,
    ctx: AuthorizationContext,
    obligation_id: str,
) -> ObligationRecord:
    """Fetch an obligation only if parent document is authorized in SQL, preserving integrity checks."""
    row = obligation_repository.get_authorized_obligation(
        session,
        obligation_id,
        ctx.allowed_level_values,
    )
    if row is None:
        exists_in_db = (
            session.scalar(
                select(Obligation.obligation_id).where(Obligation.obligation_id == obligation_id)
            )
            is not None
        )
        record_audit_event(
            session,
            action="OBLIGATION_ACCESS_DENIED",
            resource=f"obligation:{obligation_id}",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "obligation_id": obligation_id,
                "reason_code": "unauthorized_access_level" if exists_in_db else "not_found",
            },
        )
        _commit_audit(session)
        raise ResourceNotAccessibleError("Obligation not found or not accessible.")

    obl, access_level = row
    # Preserve Phase 4 source-integrity guarantee before returning the obligation.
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
    except SourceIntegrityError:
        record_audit_event(
            session,
            action="OBLIGATION_INTEGRITY_FAILED",
            resource=f"obligation:{obl.obligation_id}",
            status=AuditStatus.FAILURE,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={"obligation_id": obl.obligation_id, "document_id": obl.document_id},
        )
        _commit_audit(session)
        raise

    record_audit_event(
        session,
        action="OBLIGATION_ACCESSED",
        resource=f"obligation:{obl.obligation_id}",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={"obligation_id": obl.obligation_id, "document_id": obl.document_id},
    )
    _commit_audit(session)
    return obligation_to_record(obl, access_level)
