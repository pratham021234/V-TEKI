"""Pydantic request and response schemas for the RegIntel FastAPI layer (Phase 5)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class HealthResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str
    app_name: str
    environment: str
    fts5_available: bool
    database_connected: bool


class DemoUserSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    username: str
    display_name: str
    email: str
    role: str
    allowed_access_levels: list[str]
    is_demo: bool
    is_active: bool


class CurrentIdentityResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_id: str
    username: str
    display_name: str
    email: str
    role: str
    allowed_access_levels: list[str]
    is_demo: bool
    auth_notice: str


class DocumentSummaryResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    title: str
    document_type: str
    issuing_authority: str
    publication_date: date
    effective_date: date
    access_level: str
    version: str
    synthetic_source: str
    is_adversarial: bool
    content_hash: str


class DocumentListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    limit: int
    offset: int
    allowed_access_levels: list[str]
    items: list[DocumentSummaryResponse]


class DocumentDetailResponse(DocumentSummaryResponse):
    source_path: str
    raw_content: str
    section_count: int


class SectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    section_ref: str
    section_number: str
    heading: str
    sequence_order: int
    start_offset: int
    end_offset: int
    source_text: str
    body_start_offset: int | None = None
    body_end_offset: int | None = None
    body_text: str | None = None


class SectionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    document_id: str
    total: int
    items: list[SectionResponse]


class SearchHitResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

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
    relevance_score: float = Field(ge=0.0, le=1.0)
    matched_terms: list[str]
    exact_phrase_match: bool


class SearchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str
    exact_phrase: bool
    retrieval_backend: str
    score_type: str = "keyword_relevance"
    score_disclaimer: str = (
        "Keyword relevance score reflects matching query term fraction only; "
        "it is NOT extraction confidence, semantic similarity, or answer confidence."
    )
    allowed_access_levels: list[str]
    total: int
    limit: int
    offset: int
    results: list[SearchHitResponse]


class AuditEventResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    user_id: str | None = None
    role: str
    action: str
    resource: str
    status: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AuditLogListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    total: int
    limit: int
    offset: int
    items: list[AuditEventResponse]
