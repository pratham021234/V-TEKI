"""Pydantic response schemas for Prompt 08 Executive Intelligence Dashboard & Analytics."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel


class RiskDistributionResponse(BaseModel):
    as_of: Optional[str]
    available_as_of_cutoffs: list[str]
    method_version: Optional[str]
    filters: dict[str, Any]
    total_customers: int
    customers_assessed: int
    unassessed_customers: int
    customers_with_active_case: int
    customers_without_active_case: int
    risk_bands: dict[str, int]
    assessment_status_distribution: dict[str, int]
    score_histogram: list[dict[str, Any]]
    risk_trend: list[dict[str, Any]]
    trend_sufficient: bool
    trend_note: str


class RiskReasonsResponse(BaseModel):
    as_of: Optional[str]
    method_version: Optional[str]
    filters: dict[str, Any]
    assessed_customers: int
    items: list[dict[str, Any]]


class InvestigationAnalyticsResponse(BaseModel):
    filters: dict[str, Any]
    total_cases: int
    unique_customers_with_cases: int
    unique_customers_with_active_cases: int
    status_distribution: dict[str, int]
    priority_distribution: dict[str, int]
    cases_by_assignee: list[dict[str, Any]]
    unassigned_active_cases: int
    decisions_by_outcome: dict[str, int]
    reopened_cases: int
    follow_up_required_cases: int
    avg_case_age_hours: Optional[float]
    avg_resolution_hours: Optional[float]
    cases_created_over_time: list[dict[str, Any]]
    cases_resolved_over_time: list[dict[str, Any]]


class SlaAnalyticsResponse(BaseModel):
    sla_basis: str
    evaluated_at_utc: str
    targets_hours: dict[str, int]
    filters: dict[str, Any]
    total_cases: int
    active_cases_count: int
    completed_cases_count: int
    within_sla: int
    at_risk: int
    overdue: int
    resolved_within_sla: int
    resolved_after_sla: int
    non_breached_cases: int
    breached_cases: int
    sla_compliance_pct: Optional[float]
    completed_sla_compliance_pct: Optional[float]
    overall_sla_compliance_pct: Optional[float]
    sla_compliance_scope: str
    sla_compliance_explanation: str
    distribution: dict[str, int]


class ActivityFeedResponse(BaseModel):
    scope: str
    total: int
    items: list[dict[str, Any]]
