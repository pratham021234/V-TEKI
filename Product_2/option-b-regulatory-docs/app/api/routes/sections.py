"""Authorized section listing and single-section retrieval endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.schemas.api import SectionListResponse, SectionResponse
from app.services.authorization_service import AuthorizationContext
from app.services.document_access_service import (
    ResourceNotAccessibleError,
    get_section_for_user,
    list_sections_for_user,
)

router = APIRouter(prefix="/documents/{document_id}/sections", tags=["sections"])


@router.get("", response_model=SectionListResponse)
def list_sections(
    document_id: str,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> SectionListResponse:
    """List ordered sections belonging to an authorized document."""
    try:
        sections = list_sections_for_user(session, ctx, document_id)
    except ResourceNotAccessibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return SectionListResponse(
        document_id=document_id,
        total=len(sections),
        items=[
            SectionResponse(
                document_id=sec.document_id,
                section_ref=sec.section_ref,
                section_number=sec.section_number,
                heading=sec.heading,
                sequence_order=sec.sequence_order,
                start_offset=sec.start_offset,
                end_offset=sec.end_offset,
                source_text=sec.source_text,
                body_start_offset=sec.body_start_offset,
                body_end_offset=sec.body_end_offset,
                body_text=sec.body_text,
            )
            for sec in sections
        ],
    )


@router.get("/{section_ref}", response_model=SectionResponse)
def get_section(
    document_id: str,
    section_ref: str,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> SectionResponse:
    """Retrieve a single section, enforcing both authorization and document ownership."""
    try:
        sec, _doc = get_section_for_user(session, ctx, document_id, section_ref)
    except ResourceNotAccessibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc

    return SectionResponse(
        document_id=sec.document_id,
        section_ref=sec.section_ref,
        section_number=sec.section_number,
        heading=sec.heading,
        sequence_order=sec.sequence_order,
        start_offset=sec.start_offset,
        end_offset=sec.end_offset,
        source_text=sec.source_text,
        body_start_offset=sec.body_start_offset,
        body_end_offset=sec.body_end_offset,
        body_text=sec.body_text,
    )
