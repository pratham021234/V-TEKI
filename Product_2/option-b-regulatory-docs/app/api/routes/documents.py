"""Authorized document listing and detail endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.schemas.api import (
    DocumentDetailResponse,
    DocumentListResponse,
    DocumentSummaryResponse,
)
from app.services.authorization_service import AuthorizationContext
from app.services.document_access_service import (
    ResourceNotAccessibleError,
    get_document_for_user,
    list_documents_for_user,
)

router = APIRouter(prefix="/documents", tags=["documents"])


@router.get("", response_model=DocumentListResponse)
def list_documents(
    document_type: str | None = Query(default=None),
    access_level: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> DocumentListResponse:
    """List only documents permitted for the backend-resolved role."""
    items, total = list_documents_for_user(
        session,
        ctx,
        document_type=document_type,
        access_level=access_level,
        limit=limit,
        offset=offset,
    )
    return DocumentListResponse(
        total=total,
        limit=limit,
        offset=offset,
        allowed_access_levels=list(ctx.allowed_level_values),
        items=[
            DocumentSummaryResponse(
                document_id=doc.document_id,
                title=doc.title,
                document_type=doc.document_type,
                issuing_authority=doc.issuing_authority,
                publication_date=doc.publication_date,
                effective_date=doc.effective_date,
                access_level=doc.access_level,
                version=doc.version,
                synthetic_source=doc.synthetic_source,
                is_adversarial=doc.is_adversarial,
                content_hash=doc.content_hash,
            )
            for doc in items
        ],
    )


@router.get("/{document_id}", response_model=DocumentDetailResponse)
def get_document(
    document_id: str,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> DocumentDetailResponse:
    """Return authorized document metadata and preserved raw source text."""
    try:
        doc = get_document_for_user(session, ctx, document_id)
    except ResourceNotAccessibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return DocumentDetailResponse(
        document_id=doc.document_id,
        title=doc.title,
        document_type=doc.document_type,
        issuing_authority=doc.issuing_authority,
        publication_date=doc.publication_date,
        effective_date=doc.effective_date,
        access_level=doc.access_level,
        version=doc.version,
        synthetic_source=doc.synthetic_source,
        is_adversarial=doc.is_adversarial,
        content_hash=doc.content_hash,
        source_path=doc.source_path,
        raw_content=doc.raw_content,
        section_count=len(doc.sections),
    )
