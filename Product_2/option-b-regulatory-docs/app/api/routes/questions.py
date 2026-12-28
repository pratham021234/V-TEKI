"""Grounded Q&A endpoints (`POST /api/v1/questions`, history, and detail)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.dependencies import get_auth_context, get_db_session
from app.core.exceptions import AnswerGenerationError, CitationValidationError
from app.schemas.qa import AnswerResponse, QuestionHistoryResponse, QuestionRequest
from app.services.authorization_service import AuthorizationContext
from app.services.qa_service import (
    QuestionNotAccessibleError,
    ask_question,
    get_question_detail,
    list_question_history,
)

router = APIRouter(prefix="/questions", tags=["questions"])


@router.post("", response_model=AnswerResponse)
def submit_question(
    payload: QuestionRequest,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> AnswerResponse:
    """Ask a question answered strictly from authorized retrieved documents with validated citations."""
    try:
        return ask_question(session, ctx, payload)
    except (CitationValidationError, AnswerGenerationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Generated answer failed grounding or citation validation.",
        ) from exc


@router.get("", response_model=QuestionHistoryResponse)
def get_question_history(
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> QuestionHistoryResponse:
    """Return authorized question/answer history for the resolved identity."""
    items, total = list_question_history(session, ctx, limit=limit, offset=offset)
    return QuestionHistoryResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=items,
    )


@router.get("/{question_id}", response_model=AnswerResponse)
def get_question(
    question_id: str,
    ctx: AuthorizationContext = Depends(get_auth_context),
    session: Session = Depends(get_db_session),
) -> AnswerResponse:
    """Retrieve a single authorized question/answer record and its verified citations."""
    try:
        return get_question_detail(session, ctx, question_id)
    except QuestionNotAccessibleError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
