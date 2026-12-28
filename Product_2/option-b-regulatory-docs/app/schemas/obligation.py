"""Pydantic schemas for deterministic obligation extraction and deadline intelligence."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import (
    HIGH_CONFIDENCE_THRESHOLD,
    MEDIUM_CONFIDENCE_THRESHOLD,
    ConfidenceLevel,
    DeadlineKind,
    DeadlineUnit,
    ObligationType,
)


def confidence_band(score: float) -> ConfidenceLevel:
    """Map an internal extraction-confidence score to its blueprint band."""
    if score >= HIGH_CONFIDENCE_THRESHOLD:
        return ConfidenceLevel.HIGH
    if score >= MEDIUM_CONFIDENCE_THRESHOLD:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


class NormalizedDeadline(BaseModel):
    """Structured interpretation of a reliably parsed deadline or retention period."""

    model_config = ConfigDict(extra="forbid")

    value: int | None = Field(default=None, ge=1)
    unit: DeadlineUnit | None = None
    date_iso: date | None = None
    kind: DeadlineKind

    @model_validator(mode="after")
    def validate_deadline_semantics(self) -> NormalizedDeadline:
        if self.kind == DeadlineKind.ABSOLUTE_DATE:
            if self.date_iso is None:
                raise ValueError("absolute_date deadline must define date_iso.")
            if self.value is not None or self.unit is not None:
                raise ValueError("absolute_date deadline must not set value or unit.")
        elif self.kind == DeadlineKind.AMBIGUOUS:
            if self.date_iso is not None or self.value is not None or self.unit is not None:
                raise ValueError(
                    "ambiguous deadline must not invent value, unit, or date_iso."
                )
        else:
            if self.value is None or self.unit is None:
                raise ValueError(f"{self.kind.value} deadline must define both value and unit.")
            if self.date_iso is not None:
                raise ValueError(
                    f"{self.kind.value} relative deadline must not invent an absolute date_iso."
                )
        return self


class AdditionalTimingExpression(BaseModel):
    """Secondary timing phrase retained when a sentence contains multiple timing expressions."""

    model_config = ConfigDict(extra="forbid")

    deadline_text: str = Field(min_length=1)
    deadline_type: DeadlineKind
    deadline_normalized: NormalizedDeadline | None = None


class ExtractedStatement(BaseModel):
    """Validated normative statement extracted with exact original-document offsets."""

    model_config = ConfigDict(extra="forbid")

    statement_id: str = Field(min_length=1, max_length=80)
    obligation_id: str | None = Field(default=None, max_length=80)
    document_id: str = Field(min_length=1, max_length=32)
    section_ref: str = Field(min_length=1, max_length=64)
    document_content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    obligation_type: ObligationType
    in_mandatory_register: bool
    wording: str = Field(min_length=1)
    normalized_summary: str = Field(min_length=1)
    normative_marker: str | None = Field(default=None, max_length=64)
    deadline_text: str | None = Field(default=None, max_length=255)
    deadline_normalized: NormalizedDeadline | None = None
    deadline_type: DeadlineKind | None = None
    additional_deadlines: list[AdditionalTimingExpression] = Field(default_factory=list)
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel
    review_required: bool
    uncertainty_reason: str | None = None
    start_offset: int = Field(ge=0)
    end_offset: int = Field(gt=0)

    @model_validator(mode="after")
    def validate_statement_integrity(self) -> ExtractedStatement:
        if not self.wording.strip():
            raise ValueError("Extracted wording cannot be blank or whitespace-only.")
        if not self.normalized_summary.strip():
            raise ValueError("normalized_summary cannot be blank.")
        if not self.section_ref.startswith(f"{self.document_id}:"):
            raise ValueError(
                f"section_ref '{self.section_ref}' must start with '{self.document_id}:'."
            )
        if self.end_offset <= self.start_offset:
            raise ValueError("end_offset must be greater than start_offset.")
        if (self.end_offset - self.start_offset) != len(self.wording):
            raise ValueError(
                f"Span length ({self.end_offset - self.start_offset}) does not match "
                f"wording length ({len(self.wording)})."
            )

        expected_band = confidence_band(self.confidence)
        if self.confidence_level != expected_band:
            raise ValueError(
                f"confidence_level '{self.confidence_level.value}' does not match "
                f"confidence score {self.confidence} (expected '{expected_band.value}')."
            )

        is_mandatory_type = self.obligation_type in {
            ObligationType.REQUIREMENT,
            ObligationType.PROHIBITION,
        }
        if self.in_mandatory_register:
            if not is_mandatory_type:
                raise ValueError(
                    f"Statement of type '{self.obligation_type.value}' cannot enter the "
                    "mandatory obligation register."
                )
            if self.confidence < MEDIUM_CONFIDENCE_THRESHOLD:
                raise ValueError(
                    "Low-confidence statements (< 0.70) cannot automatically enter the "
                    "mandatory obligation register."
                )
            if not self.obligation_id:
                raise ValueError("Mandatory obligations must have a non-empty obligation_id.")
        else:
            if self.obligation_id is not None:
                raise ValueError(
                    "Non-mandatory statements must have obligation_id set to None."
                )

        if self.confidence < MEDIUM_CONFIDENCE_THRESHOLD and not self.review_required:
            raise ValueError("Low-confidence statements must have review_required=True.")
        if self.obligation_type == ObligationType.UNCERTAIN and not self.review_required:
            raise ValueError("Uncertain statements must have review_required=True.")
        if self.deadline_type == DeadlineKind.AMBIGUOUS and not self.review_required:
            raise ValueError("Statements with ambiguous deadlines must have review_required=True.")
        if self.review_required and not (self.uncertainty_reason and self.uncertainty_reason.strip()):
            raise ValueError("review_required=True requires a non-empty uncertainty_reason.")

        if self.deadline_normalized is not None:
            if self.deadline_type != self.deadline_normalized.kind:
                raise ValueError(
                    f"deadline_type '{self.deadline_type}' does not match "
                    f"deadline_normalized.kind '{self.deadline_normalized.kind.value}'."
                )
            if not self.deadline_text:
                raise ValueError("deadline_text is required when deadline_normalized is set.")
        elif self.deadline_type is not None:
            if self.deadline_type != DeadlineKind.AMBIGUOUS:
                raise ValueError(
                    "Only ambiguous deadlines may omit deadline_normalized while setting deadline_type."
                )
            if not self.deadline_text:
                raise ValueError("deadline_text is required when deadline_type is set.")
        elif self.deadline_text is not None:
            raise ValueError(
                "deadline_text cannot be set without deadline_type classification."
            )

        return self


class DocumentExtractionResult(BaseModel):
    """Extraction output and summary metrics for a single source document."""

    model_config = ConfigDict(extra="forbid")

    document_id: str
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    access_level: str
    is_adversarial: bool
    sections_examined: int = Field(ge=0)
    statements_classified: int = Field(ge=0)
    mandatory_obligations: int = Field(ge=0)
    counts_by_type: dict[str, int]
    deadlines_extracted: int = Field(ge=0)
    ambiguous_deadlines: int = Field(ge=0)
    review_required_count: int = Field(ge=0)
    statements: list[ExtractedStatement]


class ExtractionRunOutput(BaseModel):
    """Complete Phase 3 artifact saved to data/processed/obligation_extraction.json."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0")
    extracted_at: datetime
    extractor_name: str = Field(default="deterministic_rule_engine_v1")
    disclaimer: str = Field(
        default=(
            "Assessment prototype for synthetic fictional documents only. "
            "Confidence scores are internal extraction heuristics, not probabilities "
            "of legal correctness or regulatory compliance."
        )
    )
    source_documents: list[dict[str, Any]]
    total_documents: int = Field(ge=0)
    total_sections_examined: int = Field(ge=0)
    total_statements_classified: int = Field(ge=0)
    requirement_count: int = Field(ge=0)
    prohibition_count: int = Field(ge=0)
    permission_count: int = Field(ge=0)
    guidance_count: int = Field(ge=0)
    uncertain_count: int = Field(ge=0)
    mandatory_obligation_count: int = Field(ge=0)
    deadline_counts_by_kind: dict[str, int]
    total_deadlines_extracted: int = Field(ge=0)
    review_required_count: int = Field(ge=0)
    validation_errors: list[str] = Field(default_factory=list)
    documents: list[DocumentExtractionResult]


class ExtractionSummary(BaseModel):
    """Concise summary artifact saved to evidence/phase-03-extraction-summary.json."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0")
    extracted_at: datetime
    extractor_name: str
    disclaimer: str
    source_documents: list[dict[str, Any]]
    total_documents: int
    total_sections_examined: int
    total_statements_classified: int
    requirement_count: int
    prohibition_count: int
    permission_count: int
    guidance_count: int
    uncertain_count: int
    mandatory_obligation_count: int
    deadline_counts_by_kind: dict[str, int]
    total_deadlines_extracted: int
    review_required_count: int
    validation_errors: list[str]
    per_document: list[dict[str, Any]]
