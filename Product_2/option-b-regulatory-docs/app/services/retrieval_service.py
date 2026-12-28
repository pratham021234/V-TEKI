"""Secure keyword and exact-phrase section retrieval service (Phase 5).

Security model:
    - Permissions are resolved via `AuthorizationContext` BEFORE searching.
    - SQLite FTS5 (or controlled SQL fallback) filters `documents.access_level IN (...)`
      directly inside the SQL query so unauthorized sections never enter ranking
      or snippet extraction.
    - Keyword relevance scores are explicitly distinct from extraction confidence
      and answer confidence.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy.orm import Session

from app.core.constants import AuditStatus
from app.repositories.retrieval_repository import (
    RetrievalCandidate,
    search_authorized_sections,
)
from app.services.audit_service import record_audit_event
from app.services.authorization_service import AuthorizationContext


@dataclass(frozen=True)
class SearchHit:
    """Authorized search match with snippet and non-semantic keyword relevance score."""

    document_id: str
    document_title: str
    document_type: str
    access_level: str
    section_ref: str
    section_number: str
    heading: str
    matched_snippet: str
    start_offset: int
    end_offset: int
    relevance_score: float
    matched_terms: list[str]
    exact_phrase_match: bool


@dataclass(frozen=True)
class SearchResultSet:
    """Paginated result returned by secure section retrieval."""

    query: str
    exact_phrase: bool
    retrieval_backend: str
    score_type: str
    allowed_access_levels: list[str]
    total: int
    limit: int
    offset: int
    results: list[SearchHit]


def _extract_snippet(candidate: RetrievalCandidate, query: str, max_len: int = 240) -> str:
    """Extract a bounded verbatim snippet strictly from an already-authorized section."""
    text = candidate.body_text or candidate.source_text
    if len(text) <= max_len:
        return text

    lowered = text.lower()
    pos = -1
    if candidate.exact_phrase_match:
        pos = lowered.find(query.strip().lower())
    if pos == -1:
        for term in candidate.matched_terms:
            match = re.search(rf"\b{re.escape(term)}\b", lowered)
            if match:
                pos = match.start()
                break
    if pos == -1:
        pos = 0

    start = max(0, pos - 60)
    end = min(len(text), start + max_len)
    return text[start:end]


def search_sections_for_user(
    session: Session,
    ctx: AuthorizationContext,
    *,
    query: str,
    document_id: str | None = None,
    document_type: str | None = None,
    access_level: str | None = None,
    exact_phrase: bool = False,
    limit: int = 20,
    offset: int = 0,
) -> SearchResultSet:
    """Execute pre-filtered authorized keyword/phrase search over persisted sections."""
    cleaned_query = query.strip()
    if not cleaned_query:
        return SearchResultSet(
            query=cleaned_query,
            exact_phrase=exact_phrase,
            retrieval_backend="none",
            score_type="keyword_relevance",
            allowed_access_levels=list(ctx.allowed_level_values),
            total=0,
            limit=limit,
            offset=offset,
            results=[],
        )

    # Reject widening access_level filter without leaking hidden document counts.
    if access_level is not None and access_level.strip().lower() not in ctx.allowed_level_values:
        record_audit_event(
            session,
            action="SEARCH_DENIED_FILTER",
            resource="search:sections",
            status=AuditStatus.DENIED,
            role=ctx.role.value,
            user_id=ctx.user_id,
            details={
                "reason_code": "unauthorized_access_level_filter",
                "requested_level": access_level.strip().lower(),
            },
        )
        session.commit()
        return SearchResultSet(
            query=cleaned_query,
            exact_phrase=exact_phrase,
            retrieval_backend="none",
            score_type="keyword_relevance",
            allowed_access_levels=list(ctx.allowed_level_values),
            total=0,
            limit=limit,
            offset=offset,
            results=[],
        )

    normalized_level = access_level.strip().lower() if access_level else None
    candidates, total, backend = search_authorized_sections(
        session,
        query=cleaned_query,
        allowed_levels=ctx.allowed_level_values,
        document_id=document_id,
        document_type=document_type,
        access_level=normalized_level,
        exact_phrase=exact_phrase,
        limit=limit,
        offset=offset,
    )

    hits = [
        SearchHit(
            document_id=c.document_id,
            document_title=c.document_title,
            document_type=c.document_type,
            access_level=c.access_level,
            section_ref=c.section_ref,
            section_number=c.section_number,
            heading=c.heading,
            matched_snippet=_extract_snippet(c, cleaned_query),
            start_offset=c.start_offset,
            end_offset=c.end_offset,
            relevance_score=c.relevance_score,
            matched_terms=c.matched_terms,
            exact_phrase_match=c.exact_phrase_match,
        )
        for c in candidates
    ]

    # Never store raw query text, snippets, or restricted document content in audit logs.
    record_audit_event(
        session,
        action="SEARCH_EXECUTED",
        resource="search:sections",
        status=AuditStatus.SUCCESS,
        role=ctx.role.value,
        user_id=ctx.user_id,
        details={
            "retrieval_backend": backend,
            "exact_phrase": exact_phrase,
            "returned_count": len(hits),
            "total_matches": total,
            "document_filter": document_id,
        },
    )
    session.commit()

    return SearchResultSet(
        query=cleaned_query,
        exact_phrase=exact_phrase,
        retrieval_backend=backend,
        score_type="keyword_relevance",
        allowed_access_levels=list(ctx.allowed_level_values),
        total=total,
        limit=limit,
        offset=offset,
        results=hits,
    )
