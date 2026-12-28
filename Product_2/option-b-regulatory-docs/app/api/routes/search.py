"""Authorized keyword and exact-phrase section search endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.core.injection_guard import contains_disallowed_control_chars
from app.schemas.api import SearchHitResponse, SearchResponse
from app.services.authorization_service import AuthorizationContext
from app.services.retrieval_service import search_sections_for_user

router = APIRouter(prefix="/search", tags=["search"])


@router.get("", response_model=SearchResponse)
def search_sections(
    q: str = Query(..., min_length=1, max_length=300, description="Keyword or phrase query"),
    document_id: str | None = Query(default=None, max_length=64),
    document_type: str | None = Query(default=None, max_length=64),
    access_level: str | None = Query(default=None, max_length=32),
    exact_phrase: bool = Query(default=False),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> SearchResponse:
    """Search authorized sections only (access filter enforced inside SQL before ranking)."""
    if contains_disallowed_control_chars(q):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Search query contains disallowed control characters.",
        )
    result = search_sections_for_user(
        session,
        ctx,
        query=q,
        document_id=document_id,
        document_type=document_type,
        access_level=access_level,
        exact_phrase=exact_phrase,
        limit=limit,
        offset=offset,
    )
    return SearchResponse(
        query=result.query,
        exact_phrase=result.exact_phrase,
        retrieval_backend=result.retrieval_backend,
        score_type=result.score_type,
        allowed_access_levels=result.allowed_access_levels,
        total=result.total,
        limit=result.limit,
        offset=result.offset,
        results=[
            SearchHitResponse(
                document_id=hit.document_id,
                document_title=hit.document_title,
                document_type=hit.document_type,
                access_level=hit.access_level,
                section_ref=hit.section_ref,
                section_number=hit.section_number,
                heading=hit.heading,
                matched_snippet=hit.matched_snippet,
                start_offset=hit.start_offset,
                end_offset=hit.end_offset,
                relevance_score=hit.relevance_score,
                matched_terms=hit.matched_terms,
                exact_phrase_match=hit.exact_phrase_match,
            )
            for hit in result.results
        ],
    )
