"""Pydantic request schemas for Prompt 07 Investigation Workflow & Case Management."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class CaseCreateRequest(BaseModel):
    customer_id: str = Field(..., min_length=1, max_length=64)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    case_type: str = Field(default="RISK_REVIEW", max_length=64)
    priority: str = Field(default="MEDIUM", max_length=16)
    initial_rationale: str = Field(..., min_length=1)
    source_type: str = Field(default="MANUAL", max_length=64)
    source_reference: Optional[str] = Field(default=None, max_length=128)
    assigned_to: Optional[str] = Field(default=None, max_length=64)
    risk_snapshot_id: Optional[int] = None
    anomaly_result_id: Optional[int] = None
    feature_snapshot_id: Optional[int] = None
    allow_duplicate: bool = False
    duplicate_override_reason: Optional[str] = None


class CaseUpdateRequest(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, min_length=1)
    case_type: Optional[str] = Field(default=None, max_length=64)
    priority: Optional[str] = Field(default=None, max_length=16)
    expected_version: Optional[int] = Field(default=None, ge=1)


class CaseTransitionRequest(BaseModel):
    new_status: str = Field(..., min_length=1, max_length=32)
    reason: str = Field(..., min_length=1)
    note: Optional[str] = None
    closure_outcome: Optional[str] = Field(default=None, max_length=64)
    closure_summary: Optional[str] = None
    expected_version: Optional[int] = Field(default=None, ge=1)


class CaseReopenRequest(BaseModel):
    reason: str = Field(..., min_length=1)
    note: Optional[str] = None
    expected_version: Optional[int] = Field(default=None, ge=1)


class CaseAssignRequest(BaseModel):
    assignee: str = Field(..., min_length=1, max_length=64)
    reason: str = Field(..., min_length=1)
    expected_version: Optional[int] = Field(default=None, ge=1)


class CaseUnassignRequest(BaseModel):
    reason: str = Field(..., min_length=1)
    expected_version: Optional[int] = Field(default=None, ge=1)


class CaseNoteCreateRequest(BaseModel):
    note_type: str = Field(default="GENERAL", max_length=32)
    content: str = Field(..., min_length=1)
    is_sensitive: bool = False


class CaseNoteCorrectionRequest(BaseModel):
    new_content: str = Field(..., min_length=1)
    correction_reason: str = Field(..., min_length=1)


class CaseEvidenceCreateRequest(BaseModel):
    evidence_type: str = Field(..., min_length=1, max_length=48)
    title: str = Field(..., min_length=1, max_length=200)
    description: str = Field(..., min_length=1)
    source_type: str = Field(..., min_length=1, max_length=64)
    source_reference: str = Field(..., min_length=1, max_length=128)
    captured_at: Optional[str] = None
    metadata: Optional[dict[str, Any]] = None
    is_sensitive: bool = False


class CaseDecisionCreateRequest(BaseModel):
    decision: str = Field(..., min_length=1, max_length=64)
    findings: str = Field(..., min_length=1)
    rationale: str = Field(..., min_length=1)
    supporting_evidence_references: list[str] = Field(default_factory=list)
    no_evidence_reason: Optional[str] = None
    requires_follow_up: bool = False
    follow_up_summary: Optional[str] = None
