"""Controlled vocabulary and Pydantic schemas for PII classification results."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict


class ClassificationCategory(str, Enum):
    """Controlled vocabulary for detected data categories."""

    EMAIL = "EMAIL"
    PHONE = "PHONE"
    PERSON_NAME = "PERSON_NAME"
    NATIONAL_ID = "NATIONAL_ID"
    ADDRESS = "ADDRESS"
    FINANCIAL_DATA = "FINANCIAL_DATA"
    FREE_TEXT_PII = "FREE_TEXT_PII"
    INTERNAL_IDENTIFIER = "INTERNAL_IDENTIFIER"
    DATE_INFORMATION = "DATE_INFORMATION"
    ORGANIZATIONAL_DATA = "ORGANIZATIONAL_DATA"
    UNKNOWN = "UNKNOWN"


class SensitivityLevel(str, Enum):
    """Controlled sensitivity levels assigned based on category and context."""

    PUBLIC = "PUBLIC"
    INTERNAL = "INTERNAL"
    CONFIDENTIAL = "CONFIDENTIAL"
    RESTRICTED = "RESTRICTED"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"


class ClassificationResponse(BaseModel):
    """Privacy-safe serialized classification record (never contains raw values)."""

    model_config = ConfigDict(extra="forbid")

    classification_id: str
    source_id: str
    scan_id: str
    column_id: str
    column_name: str
    detected_type: ClassificationCategory
    sensitivity_level: SensitivityLevel
    confidence: float
    confidence_band: str
    is_uncertain: bool
    requires_review: bool
    is_active: bool
    rule_id: str
    detection_method: str
    rationale: str
    reasons: list[str]
    evidence: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class ClassificationSummaryResponse(BaseModel):
    """Aggregate summary returned when running or listing classifications for a source."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    scan_id: str
    total_columns_evaluated: int
    classified_columns: int
    unknown_columns: int
    review_required_columns: int
    counts_by_category: dict[str, int]
    counts_by_sensitivity: dict[str, int]
    confidence_note: str
    classifications: list[ClassificationResponse]
