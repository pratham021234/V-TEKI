"""Pydantic schemas for deterministic section extraction and ingestion runs."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import IngestionOutcome, IngestionStatus


class ExtractedSection(BaseModel):
    """Section extracted from unmodified source text with exact [start, end) offsets."""

    model_config = ConfigDict(extra="forbid")

    section_ref: str = Field(min_length=1, max_length=64)
    section_number: str = Field(min_length=1, max_length=32)
    heading: str = Field(default="", max_length=255)
    sequence_order: int = Field(ge=0)
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)
    source_text: str = Field(min_length=1)
    body_start_offset: int = Field(ge=0)
    body_end_offset: int = Field(gt=0)
    body_text: str = Field(min_length=1)
    is_intro: bool = Field(default=False)

    @model_validator(mode="after")
    def validate_spans(self) -> ExtractedSection:
        if self.end_offset <= self.start_offset:
            raise ValueError("Section end_offset must be greater than start_offset.")
        if self.body_end_offset <= self.body_start_offset:
            raise ValueError("Section body_end_offset must be greater than body_start_offset.")
        if self.body_start_offset < self.start_offset or self.body_end_offset > self.end_offset:
            raise ValueError("Body span must fall within the section source span.")
        return self


class OffsetVerificationResult(BaseModel):
    """Verification report checking stored offsets against original source text."""

    model_config = ConfigDict(extra="forbid")

    section_ref: str
    start_offset: int
    end_offset: int
    in_bounds: bool
    matches_source: bool
    body_matches_source: bool
    expected_length: int
    actual_length: int


class DocumentIngestionResult(BaseModel):
    """Per-document result produced by the ingestion pipeline."""

    model_config = ConfigDict(extra="forbid")

    document_id: str | None = None
    source_path: str
    outcome: IngestionOutcome
    status: IngestionStatus
    run_id: str | None = None
    sections_extracted: int = Field(ge=0, default=0)
    content_hash: str | None = None
    expected_hash: str | None = None
    error_message: str | None = None
    warnings: list[str] = Field(default_factory=list)


class IngestionSummary(BaseModel):
    """Aggregate summary of a manifest-driven ingestion run."""

    model_config = ConfigDict(extra="forbid")

    manifest_path: str
    discovered: int = Field(ge=0)
    processed: int = Field(ge=0)
    ingested: int = Field(ge=0)
    unchanged: int = Field(ge=0)
    source_changed: int = Field(ge=0)
    failed: int = Field(ge=0)
    total_sections_extracted: int = Field(ge=0)
    started_at: datetime
    completed_at: datetime
    results: list[DocumentIngestionResult]

    @property
    def has_failures(self) -> bool:
        return self.failed > 0 or self.source_changed > 0
