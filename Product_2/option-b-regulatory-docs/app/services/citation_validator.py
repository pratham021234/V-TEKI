"""Dedicated 11-check citation integrity and claim-support validator (Phase 6).

Clearly separates two distinct validations:
    1. Source integrity verification:
       - Document exists
       - Section exists
       - Section belongs to stated document
       - Current user is authorized to access the document
       - Source hash matches persisted document revision
       - Offsets are valid zero-based half-open `[start_offset, end_offset)` bounds
       - Exact slice `raw_content[start_offset:end_offset] == quoted_text`
       - Citation section_ref matches parent section and lies inside section span
    2. Answer-support verification:
       - Confirms substantive terms from the generated answer claim appear in the
         cited quote (so an exact quote from an unrelated clause is rejected).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import AuditStatus
from app.core.exceptions import CitationValidationError
from app.models.document import Document
from app.models.document_section import DocumentSection
from app.schemas.qa import CitationItem, GeneratedAnswerPayload
from app.services.audit_service import record_audit_event
from app.services.authorization_service import AuthorizationContext
from app.services.evidence_selector import normalize_question_tokens, stem_token


@dataclass(frozen=True)
class CitationValidationResult:
    """Detailed outcome separating source integrity from claim-support checks."""

    is_valid: bool
    source_integrity_valid: bool
    supports_answer_valid: bool
    error_codes: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


def _quote_supports_answer(answer_text: str, quoted_text: str) -> bool:
    """Deterministic lexical-support check verifying the quote actually backs the answer claim."""
    # Exact substring containment is strong deterministic evidence for templated answers.
    if quoted_text in answer_text:
        return True

    _raw, answer_stems = normalize_question_tokens(answer_text)
    quote_stems = {stem_token(tok) for tok in re.findall(r"[A-Za-z0-9]+", quoted_text.lower())}
    # Ignore boilerplate template words when checking claim grounding.
    boilerplate = {
        "base",
        "based",
        "authorized",
        "synthetic",
        "source",
        "section",
        "doc",
        "state",
        "states",
        "according",
        "per",
        "follow",
        "follows",
        "following",
        "summary",
        "governs",
        "govern",
        "refer",
    }
    claim_stems = {s for s in answer_stems if s not in boilerplate and not s.isdigit()}
    if not claim_stems:
        return False

    overlap = claim_stems & quote_stems
    return len(overlap) >= 2 and (len(overlap) / len(claim_stems)) >= 0.40


def validate_citation(
    session: Session,
    ctx: AuthorizationContext,
    citation: CitationItem,
    answer_text: str,
) -> CitationValidationResult:
    """Run all 11 citation integrity, authorization, and claim-support checks."""
    error_codes: list[str] = []
    errors: list[str] = []
    source_ok = True
    support_ok = True

    # 1. Document exists.
    doc = session.scalar(
        select(Document).where(Document.document_id == citation.document_id)
    )
    if doc is None:
        return CitationValidationResult(
            is_valid=False,
            source_integrity_valid=False,
            supports_answer_valid=False,
            error_codes=["document_not_found"],
            errors=[f"Document '{citation.document_id}' does not exist."],
        )

    # 2. Section exists.
    section = session.scalar(
        select(DocumentSection).where(DocumentSection.section_ref == citation.section_ref)
    )
    if section is None:
        return CitationValidationResult(
            is_valid=False,
            source_integrity_valid=False,
            supports_answer_valid=False,
            error_codes=["section_not_found"],
            errors=[f"Section '{citation.section_ref}' does not exist."],
        )

    # 3. Section belongs to stated document.
    if section.document_id != doc.document_id:
        source_ok = False
        error_codes.append("cross_document_section_reference")
        errors.append(
            f"Section '{citation.section_ref}' belongs to '{section.document_id}', "
            f"not '{doc.document_id}'."
        )

    # 4. Current user is authorized to access the document.
    if not ctx.can_access(doc.access_level):
        source_ok = False
        error_codes.append("unauthorized_document")
        errors.append("Current user is not authorized to cite this document.")

    # 5. Source hash matches persisted document revision.
    if citation.document_content_hash != doc.content_hash:
        source_ok = False
        error_codes.append("source_hash_mismatch")
        errors.append("Citation source hash does not match the ingested document revision.")

    raw = doc.raw_content
    raw_len = len(raw)

    # 6-8. Zero-based half-open bounds validation.
    if citation.start_offset < 0:
        source_ok = False
        error_codes.append("invalid_start_offset")
        errors.append("start_offset cannot be negative.")
    if citation.end_offset <= citation.start_offset:
        source_ok = False
        error_codes.append("invalid_end_offset")
        errors.append("end_offset must be greater than start_offset.")
    if citation.end_offset > raw_len:
        source_ok = False
        error_codes.append("end_offset_out_of_bounds")
        errors.append(f"end_offset ({citation.end_offset}) exceeds source length ({raw_len}).")

    # 9. Exact source slice matches quoted_text verbatim.
    if (
        0 <= citation.start_offset < citation.end_offset <= raw_len
        and raw[citation.start_offset : citation.end_offset] != citation.quoted_text
    ):
        source_ok = False
        error_codes.append("quoted_text_mismatch")
        errors.append("Original source slice does not match citation quoted_text verbatim.")

    # 10. Section reference matches and span lies inside parent section bounds.
    if section.document_id == doc.document_id and (
        citation.section_ref != section.section_ref
        or citation.start_offset < section.start_offset
        or citation.end_offset > section.end_offset
    ):
        source_ok = False
        error_codes.append("offset_outside_section")
        errors.append(
            f"Citation span [{citation.start_offset},{citation.end_offset}) lies outside "
            f"section '{section.section_ref}' [{section.start_offset},{section.end_offset})."
        )

    # 11. Separate answer-support check (exact quote alone does NOT prove support).
    if not _quote_supports_answer(answer_text, citation.quoted_text):
        support_ok = False
        error_codes.append("citation_does_not_support_answer")
        errors.append("Cited source text does not substantively support the answer claim.")

    return CitationValidationResult(
        is_valid=(source_ok and support_ok),
        source_integrity_valid=source_ok,
        supports_answer_valid=support_ok,
        error_codes=error_codes,
        errors=errors,
    )


def validate_all_citations(
    session: Session,
    ctx: AuthorizationContext,
    payload: GeneratedAnswerPayload,
) -> list[CitationItem]:
    """Validate every citation in a generated answer; reject on any failure and log audit event."""
    if payload.status == "insufficient_evidence":
        if payload.citations:
            record_audit_event(
                session,
                action="CITATION_VALIDATION_FAILED",
                resource="qa:citation",
                status=AuditStatus.FAILURE,
                role=ctx.role.value,
                user_id=ctx.user_id,
                details={"error_codes": ["unexpected_citations_on_insufficient_evidence"]},
            )
            session.commit()
            raise CitationValidationError(
                "insufficient_evidence responses must not contain citations."
            )
        return []

    validated: list[CitationItem] = []
    all_errors: list[str] = []
    all_codes: list[str] = []

    for idx, citation in enumerate(payload.citations):
        result = validate_citation(session, ctx, citation, payload.answer)
        if not result.is_valid:
            all_codes.extend(result.error_codes)
            all_errors.append(f"citation[{idx}]: " + "; ".join(result.errors))
            continue
        validated.append(
            citation.model_copy(
                update={
                    "source_integrity_verified": result.source_integrity_valid,
                    "supports_answer_verified": result.supports_answer_valid,
                }
            )
        )

    if all_errors:
        record_audit_event(
            session,
            action="CITATION_VALIDATION_FAILED",
            resource="qa:citation",
            status=AuditStatus.FAILURE,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "failed_count": len(all_errors),
                "error_codes": sorted(set(all_codes)),
            },
        )
        session.commit()
        raise CitationValidationError(
            "Citation validation failed: " + " | ".join(all_errors)
        )

    return validated
