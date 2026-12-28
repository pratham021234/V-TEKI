"""Strict Pydantic schemas for grounded Q&A requests, citations, and answers (Phase 6)."""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.core.constants import ConfidenceLevel
from app.core.injection_guard import contains_disallowed_control_chars


class QuestionRequest(BaseModel):
    """Client question payload (identity comes strictly from backend auth dependency)."""

    model_config = ConfigDict(extra="forbid")

    question: str = Field(min_length=3, max_length=500)
    max_results: int = Field(default=6, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def validate_non_blank_question(cls, value: str) -> str:
        if contains_disallowed_control_chars(value):
            raise ValueError("Question contains disallowed control characters.")
        cleaned = value.strip()
        if len(cleaned) < 3:
            raise ValueError("Question must contain at least 3 non-whitespace characters.")
        return cleaned


class CitationItem(BaseModel):
    """Exact source citation verified against persisted original document text."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(min_length=1, max_length=32)
    document_title: str = Field(min_length=1, max_length=255)
    section_ref: str = Field(min_length=1, max_length=64)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    quoted_text: str = Field(min_length=1)
    document_content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    source_integrity_verified: bool = True
    supports_answer_verified: bool = True

    @model_validator(mode="after")
    def validate_span_bounds(self) -> CitationItem:
        if not self.quoted_text.strip():
            raise ValueError("Citation quoted_text cannot be blank.")
        if self.end_offset <= self.start_offset:
            raise ValueError("Citation end_offset must be greater than start_offset.")
        if (self.end_offset - self.start_offset) != len(self.quoted_text):
            raise ValueError(
                f"Citation span length ({self.end_offset - self.start_offset}) does not match "
                f"quoted_text length ({len(self.quoted_text)})."
            )
        if not self.section_ref.startswith(f"{self.document_id}:"):
            raise ValueError(
                f"Citation section_ref '{self.section_ref}' does not belong to '{self.document_id}'."
            )
        return self


class GeneratedAnswerPayload(BaseModel):
    """Strict validation schema for any answer generator output before persistence."""

    model_config = ConfigDict(extra="forbid")

    status: Literal["answered", "insufficient_evidence"]
    answer: str = Field(min_length=1)
    citations: list[CitationItem]
    confidence: ConfidenceLevel
    generator_name: str = Field(default="deterministic_grounded_v1", min_length=1, max_length=64)
    unsupported_aspects: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_answer_citation_contract(self) -> GeneratedAnswerPayload:
        if not self.answer.strip():
            raise ValueError("Answer text cannot be blank.")
        if self.status == "insufficient_evidence" and len(self.citations) > 0:
            raise ValueError("insufficient_evidence responses must not include unsupported citations.")
        if self.status == "answered" and len(self.citations) == 0:
            raise ValueError("answered responses must include at least one supporting citation.")
        return self


class AnswerResponse(BaseModel):
    """Final persisted API response for `POST /api/v1/questions` and detail lookups."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    answer_id: str
    question: str
    status: Literal["answered", "insufficient_evidence"]
    answer: str
    citations: list[CitationItem]
    confidence: ConfidenceLevel
    confidence_disclaimer: str = (
        "Answer confidence is an internal evidence-support assessment for synthetic "
        "assessment documents; it is NOT a probability of legal correctness."
    )
    generator_name: str
    allowed_access_levels: list[str]
    unsupported_aspects: list[str] = Field(default_factory=list)
    created_at: datetime


class QuestionHistoryResponse(BaseModel):
    """Paginated authorized question/answer history response."""

    model_config = ConfigDict(extra="forbid")

    total: int
    limit: int
    offset: int
    items: list[AnswerResponse]
