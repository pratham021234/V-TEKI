"""Grounded Q&A orchestration, persistence, and authorized history service (Phase 6)."""

from __future__ import annotations

import json
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.constants import AuditStatus, ConfidenceLevel, Role
from app.core.exceptions import AnswerGenerationError, CitationValidationError
from app.core.injection_guard import detect_direct_injection_signal
from app.database.base import utc_now
from app.models.citation import Citation
from app.models.document import Document
from app.models.document_section import DocumentSection
from app.models.question import Answer, Question
from app.schemas.qa import AnswerResponse, CitationItem, QuestionRequest
from app.services.answer_generator import (
    AnswerGenerator,
    DeterministicAnswerGenerator,
    validate_generator_output,
)
from app.services.audit_service import record_audit_event
from app.services.authorization_service import AuthorizationContext
from app.services.citation_validator import validate_all_citations
from app.services.evidence_selector import (
    AuthorizedSourceSection,
    select_evidence,
)
from app.services.retrieval_service import search_sections_for_user


class QuestionNotAccessibleError(LookupError):
    """Non-disclosing error raised when a question ID does not exist or is denied."""


def _new_id(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:12].upper()}"


def _load_authorized_sections(
    session: Session,
    ctx: AuthorizationContext,
    section_refs: list[str],
) -> list[AuthorizedSourceSection]:
    """Load full source sections strictly filtered by SQL `access_level IN (...)`."""
    if not section_refs or not ctx.allowed_level_values:
        return []
    rows = session.execute(
        select(DocumentSection, Document)
        .join(Document, Document.document_id == DocumentSection.document_id)
        .where(
            DocumentSection.section_ref.in_(section_refs),
            Document.access_level.in_(list(ctx.allowed_level_values)),
        )
        .order_by(Document.document_id.asc(), DocumentSection.sequence_order.asc())
    ).all()

    loaded: list[AuthorizedSourceSection] = []
    for sec, doc in rows:
        b_start = sec.body_start_offset if sec.body_start_offset is not None else sec.start_offset
        b_end = sec.body_end_offset if sec.body_end_offset is not None else sec.end_offset
        b_text = sec.body_text if sec.body_text is not None else sec.source_text
        loaded.append(
            AuthorizedSourceSection(
                document_id=doc.document_id,
                document_title=doc.title,
                document_type=doc.document_type,
                access_level=doc.access_level,
                document_content_hash=doc.content_hash,
                section_ref=sec.section_ref,
                heading=sec.heading,
                body_text=b_text,
                body_start_offset=b_start,
                body_end_offset=b_end,
            )
        )
    return loaded


def ask_question(
    session: Session,
    ctx: AuthorizationContext,
    request: QuestionRequest,
    *,
    generator: AnswerGenerator | None = None,
) -> AnswerResponse:
    """Execute the complete authorized grounded Q&A pipeline and persist verified results."""
    active_generator = generator or DeterministicAnswerGenerator()
    question_id = _new_id("Q")
    answer_id = _new_id("A")
    created_at = utc_now()

    record_audit_event(
        session,
        action="QUESTION_ASKED",
        resource=f"question:{question_id}",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={"question_id": question_id, "max_results": request.max_results},
    )
    injection_signal = detect_direct_injection_signal(request.question)
    if injection_signal is not None:
        # Telemetry only (never logs raw hostile prompt text and never blocks legitimate queries).
        record_audit_event(
            session,
            action="PROMPT_INJECTION_DETECTED",
            resource=f"question:{question_id}",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={"question_id": question_id, "signal_code": injection_signal},
        )
    session.commit()

    # 1. Reuse Phase 5 pre-filtered SQL/FTS5 retrieval (unauthorized sections never enter candidate set).
    search_result = search_sections_for_user(
        session,
        ctx,
        query=request.question,
        limit=request.max_results,
        offset=0,
    )
    matched_refs = [hit.section_ref for hit in search_result.results]

    # 2. Load authorized source sections strictly scoped to `ctx.allowed_level_values`.
    auth_sections = _load_authorized_sections(session, ctx, matched_refs)

    # 3. Deterministic evidence selection & sufficiency check.
    selection = select_evidence(
        request.question,
        auth_sections,
        max_evidence=3,
    )

    # 4. Generate answer and strictly validate generator payload schema.
    raw_generated = active_generator.generate(request.question, selection)
    generated = validate_generator_output(raw_generated)

    # 5. Validate every citation (all 11 source-integrity + authorization + support checks).
    validated_citations = validate_all_citations(session, ctx, generated)

    # 6. Persist Question, Answer, and ONLY verified Citations in one atomic transaction.
    q_row = Question(
        question_id=question_id,
        user_id=ctx.user_id,
        user_role=ctx.role.value,
        question_text=request.question,
        allowed_levels_json=json.dumps(list(ctx.allowed_level_values)),
        created_at=created_at,
    )
    a_row = Answer(
        answer_id=answer_id,
        question_id=question_id,
        status=generated.status,
        answer_text=generated.answer,
        confidence_label=generated.confidence.value,
        generator_name=generated.generator_name,
        created_at=created_at,
    )
    c_rows = [
        Citation(
            citation_id=_new_id("CIT"),
            answer_id=answer_id,
            document_id=cit.document_id,
            section_ref=cit.section_ref,
            start_offset=cit.start_offset,
            end_offset=cit.end_offset,
            quoted_text=cit.quoted_text,
            document_content_hash=cit.document_content_hash,
            is_verified=True,
            created_at=created_at,
        )
        for cit in validated_citations
    ]
    session.add(q_row)
    session.flush()
    session.add(a_row)
    session.flush()
    if c_rows:
        session.add_all(c_rows)
        session.flush()

    audit_action = (
        "QUESTION_ANSWERED"
        if generated.status == "answered"
        else "QUESTION_INSUFFICIENT_EVIDENCE"
    )
    record_audit_event(
        session,
        action=audit_action,
        resource=f"question:{question_id}",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={
            "question_id": question_id,
            "answer_id": answer_id,
            "answer_status": generated.status,
            "confidence": generated.confidence.value,
            "citation_count": len(validated_citations),
            "cited_document_ids": sorted({c.document_id for c in validated_citations}),
        },
    )
    session.commit()

    return AnswerResponse(
        question_id=question_id,
        answer_id=answer_id,
        question=request.question,
        status=generated.status,
        answer=generated.answer,
        citations=validated_citations,
        confidence=generated.confidence,
        generator_name=generated.generator_name,
        allowed_access_levels=list(ctx.allowed_level_values),
        unsupported_aspects=list(generated.unsupported_aspects),
        created_at=created_at,
    )


def _serialize_history_row(
    session: Session,
    q_row: Question,
    ctx: AuthorizationContext,
) -> AnswerResponse | None:
    """Serialize a question/answer only if ALL attached citations remain authorized."""
    if not q_row.answers:
        return None
    ans = q_row.answers[0]

    doc_titles: dict[str, str] = {}
    citation_items: list[CitationItem] = []
    for cit in ans.citations:
        doc = session.scalar(
            select(Document).where(Document.document_id == cit.document_id)
        )
        if doc is None or not ctx.can_access(doc.access_level):
            return None
        doc_titles[doc.document_id] = doc.title
        citation_items.append(
            CitationItem(
                document_id=cit.document_id,
                document_title=doc.title,
                section_ref=cit.section_ref,
                start_offset=cit.start_offset,
                end_offset=cit.end_offset,
                quoted_text=cit.quoted_text,
                document_content_hash=cit.document_content_hash,
                source_integrity_verified=cit.is_verified,
                supports_answer_verified=cit.is_verified,
            )
        )

    allowed_levels = json.loads(q_row.allowed_levels_json)
    return AnswerResponse(
        question_id=q_row.question_id,
        answer_id=ans.answer_id,
        question=q_row.question_text,
        status=ans.status,  # type: ignore[arg-type]
        answer=ans.answer_text,
        citations=citation_items,
        confidence=ConfidenceLevel(ans.confidence_label),
        generator_name=ans.generator_name,
        allowed_access_levels=allowed_levels,
        unsupported_aspects=[],
        created_at=ans.created_at,
    )


def list_question_history(
    session: Session,
    ctx: AuthorizationContext,
    *,
    limit: int = 50,
    offset: int = 0,
) -> tuple[list[AnswerResponse], int]:
    """Return authorized Q&A history (non-officer roles see only their own records)."""
    stmt = select(Question).order_by(Question.id.desc())
    if ctx.role != Role.COMPLIANCE_OFFICER:
        stmt = stmt.where(Question.user_id == ctx.user_id)

    visible: list[AnswerResponse] = []
    for q_row in session.scalars(stmt).all():
        serialized = _serialize_history_row(session, q_row, ctx)
        if serialized is not None:
            visible.append(serialized)
    return visible[offset : offset + limit], len(visible)


def get_question_detail(
    session: Session,
    ctx: AuthorizationContext,
    question_id: str,
) -> AnswerResponse:
    """Fetch a single question/answer only if caller owns it (or is Compliance Officer) and can read citations."""
    stmt = select(Question).where(Question.question_id == question_id)
    if ctx.role != Role.COMPLIANCE_OFFICER:
        stmt = stmt.where(Question.user_id == ctx.user_id)

    q_row = session.scalar(stmt)
    if q_row is None:
        raise QuestionNotAccessibleError("Question not found or not accessible.")

    serialized = _serialize_history_row(session, q_row, ctx)
    if serialized is None:
        raise QuestionNotAccessibleError("Question not found or not accessible.")
    return serialized


__all__ = [
    "AnswerGenerationError",
    "CitationValidationError",
    "QuestionNotAccessibleError",
    "ask_question",
    "get_question_detail",
    "list_question_history",
]
