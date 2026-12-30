"""Governance analytics derived strictly from persisted SQLite records."""

from __future__ import annotations

from collections import Counter
from datetime import timezone

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.connection import utc_now
from app.models import (
    Classification,
    DataSource,
    PolicyFinding,
    RemediationAction,
    ScanRun,
    SourceColumn,
)
from app.schemas.classification import SensitivityLevel
from app.schemas.governance import (
    FindingMetrics,
    FindingStatus,
    GovernanceAnalyticsResponse,
    GovernanceHealthIndicators,
    InventoryMetrics,
    RemediationMetrics,
    RemediationStatus,
)
from app.services.finding_service import get_review_status

ANALYTICS_DISCLAIMER = (
    "All indicators are computed live from persisted registry, scan, classification, "
    "finding, and remediation records. They are operational governance metrics, not "
    "legal or regulatory compliance scores."
)


def _is_non_empty(value: str | None) -> bool:
    return value is not None and value.strip() != ""


def get_governance_analytics(db: Session) -> GovernanceAnalyticsResponse:
    """Compute real-time aggregate governance metrics from persisted database state."""
    sources = db.scalars(select(DataSource)).all()
    total_sources = len(sources)
    total_columns = int(db.scalar(select(func.count(SourceColumn.column_id))) or 0)
    total_completed_scans = int(
        db.scalar(
            select(func.count(ScanRun.scan_id)).where(ScanRun.status == "COMPLETED")
        )
        or 0
    )

    all_classifications = db.scalars(select(Classification)).all()
    active_classifications = [
        c
        for c in all_classifications
        if bool((c.evidence or {}).get("is_active", True))
    ]
    sensitivity_counts: dict[str, int] = {
        level.value: 0 for level in SensitivityLevel
    }
    for cls_row in active_classifications:
        key = cls_row.sensitivity_level.upper()
        sensitivity_counts[key] = sensitivity_counts.get(key, 0) + 1

    all_findings = db.scalars(select(PolicyFinding)).all()
    active_findings = [f for f in all_findings if f.is_active]
    open_findings = sum(
        1 for f in active_findings if f.status == FindingStatus.OPEN.value
    )
    confirmed_findings = sum(
        1 for f in active_findings if f.status == FindingStatus.CONFIRMED.value
    )
    false_positives = sum(
        1 for f in all_findings if f.status == FindingStatus.FALSE_POSITIVE.value
    )
    needs_more_info = sum(
        1
        for f in active_findings
        if get_review_status(f) == "NEEDS_MORE_INFORMATION"
    )
    resolved_findings = sum(
        1 for f in all_findings if f.status == FindingStatus.RESOLVED.value
    )
    by_severity = dict(sorted(Counter(f.severity for f in active_findings).items()))
    by_policy = dict(sorted(Counter(f.policy_id for f in active_findings).items()))

    remediations = db.scalars(select(RemediationAction)).all()
    now = utc_now()
    rem_open = sum(1 for r in remediations if r.status == RemediationStatus.OPEN.value)
    rem_in_progress = sum(
        1 for r in remediations if r.status == RemediationStatus.IN_PROGRESS.value
    )
    rem_completed = sum(
        1 for r in remediations if r.status == RemediationStatus.COMPLETED.value
    )
    rem_cancelled = sum(
        1 for r in remediations if r.status == RemediationStatus.CANCELLED.value
    )
    rem_overdue = 0
    for r in remediations:
        if r.status in {RemediationStatus.OPEN.value, RemediationStatus.IN_PROGRESS.value} and r.due_date is not None:
            due = r.due_date if r.due_date.tzinfo is not None else r.due_date.replace(tzinfo=timezone.utc)
            if due < now:
                rem_overdue += 1

    # Transparent operational ratios (never labeled compliance).
    if total_sources > 0:
        populated_fields = sum(
            (1 if _is_non_empty(s.owner) else 0)
            + (1 if _is_non_empty(s.description) else 0)
            + (1 if _is_non_empty(s.business_purpose) else 0)
            for s in sources
        )
        metadata_completeness_ratio = round(populated_fields / (total_sources * 3), 4)
    else:
        metadata_completeness_ratio = 0.0

    total_active_cls = len(active_classifications)
    review_req_cls = sensitivity_counts.get(SensitivityLevel.REVIEW_REQUIRED.value, 0)
    classification_review_backlog_ratio = (
        round(review_req_cls / total_active_cls, 4) if total_active_cls > 0 else 0.0
    )

    open_high_severity = sum(
        1
        for f in active_findings
        if f.status == FindingStatus.OPEN.value and f.severity in {"high", "critical"}
    )

    rem_denom = len(remediations) - rem_cancelled
    remediation_completion_ratio = (
        round(rem_completed / rem_denom, 4) if rem_denom > 0 else None
    )

    return GovernanceAnalyticsResponse(
        inventory=InventoryMetrics(
            total_sources=total_sources,
            total_discovered_columns=total_columns,
            total_completed_scans=total_completed_scans,
            total_active_classifications=total_active_cls,
        ),
        sensitivity_overview=sensitivity_counts,
        findings=FindingMetrics(
            total_active_findings=len(active_findings),
            open_findings=open_findings,
            confirmed_findings=confirmed_findings,
            false_positives=false_positives,
            needs_more_information=needs_more_info,
            resolved_findings=resolved_findings,
            by_severity=by_severity,
            by_policy=by_policy,
        ),
        remediations=RemediationMetrics(
            total_remediations=len(remediations),
            open=rem_open,
            in_progress=rem_in_progress,
            completed=rem_completed,
            cancelled=rem_cancelled,
            overdue=rem_overdue,
        ),
        governance_health=GovernanceHealthIndicators(
            metadata_completeness_ratio=metadata_completeness_ratio,
            classification_review_backlog_ratio=classification_review_backlog_ratio,
            open_high_severity_findings=open_high_severity,
            remediation_completion_ratio=remediation_completion_ratio,
            formula_notes={
                "metadata_completeness_ratio": (
                    "Populated (owner, description, business_purpose) fields across all "
                    "registered sources divided by (total_sources * 3)."
                ),
                "classification_review_backlog_ratio": (
                    "Active REVIEW_REQUIRED classifications divided by total active classifications."
                ),
                "open_high_severity_findings": (
                    "Count of active OPEN findings with severity in {'high', 'critical'}."
                ),
                "remediation_completion_ratio": (
                    "Completed remediations divided by (total - cancelled); null if no active/completed items."
                ),
            },
        ),
        disclaimer=ANALYTICS_DISCLAIMER,
    )
