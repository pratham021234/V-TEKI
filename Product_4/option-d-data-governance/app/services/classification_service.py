"""Orchestration and persistence service for deterministic PII classification."""

from __future__ import annotations

import logging
import uuid
from collections import Counter

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import DataSentinelError
from app.models import (
    AuditLog,
    Classification,
    ColumnProfile,
    PolicyFinding,
    Review,
    ScanRun,
    SourceColumn,
)
from app.schemas.classification import (
    ClassificationCategory,
    ClassificationResponse,
    ClassificationSummaryResponse,
    SensitivityLevel,
)
from app.services.pii_detector import (
    CONFIDENCE_DISCLAIMER,
    DetectionInput,
    confidence_band,
    detect_column,
)
from app.services.sensitivity_classifier import assign_sensitivity
from app.services.source_registry import get_source

logger = logging.getLogger(__name__)
_SYSTEM_ACTOR = "system"


def _has_review_history(db: Session, classification_id: str) -> bool:
    """Return True if any PolicyFinding referencing this classification has reviews."""
    found = db.scalar(
        select(Review.review_id)
        .join(PolicyFinding, Review.finding_id == PolicyFinding.finding_id)
        .where(PolicyFinding.classification_id == classification_id)
        .limit(1)
    )
    return found is not None


def _is_active_classification(record: Classification) -> bool:
    evidence = record.evidence if isinstance(record.evidence, dict) else {}
    return bool(evidence.get("is_active", True))


def _to_classification_response(
    record: Classification,
    column: SourceColumn,
) -> ClassificationResponse:
    evidence = dict(record.evidence) if isinstance(record.evidence, dict) else {}
    reasons_raw = evidence.get("reasons")
    reasons = [str(item) for item in reasons_raw] if isinstance(reasons_raw, list) else []

    return ClassificationResponse(
        classification_id=record.classification_id,
        source_id=column.source_id,
        scan_id=record.scan_id,
        column_id=record.column_id,
        column_name=column.column_name,
        detected_type=ClassificationCategory(record.detected_type),
        sensitivity_level=SensitivityLevel(record.sensitivity_level),
        confidence=round(float(record.confidence), 2),
        confidence_band=str(evidence.get("confidence_band", confidence_band(record.confidence))),
        is_uncertain=bool(record.is_uncertain),
        requires_review=bool(record.requires_review),
        is_active=_is_active_classification(record),
        rule_id=str(evidence.get("rule_id", "UNKNOWN_RULE")),
        detection_method=str(evidence.get("detection_method", "deterministic_rules")),
        rationale=record.rationale,
        reasons=reasons,
        evidence=evidence,
        created_at=record.created_at,
        updated_at=record.updated_at,
    )


def _build_summary(
    *,
    source_id: str,
    scan_id: str,
    items: list[ClassificationResponse],
) -> ClassificationSummaryResponse:
    category_counts = Counter(item.detected_type.value for item in items)
    sensitivity_counts = Counter(item.sensitivity_level.value for item in items)
    unknown_count = sum(
        1 for item in items if item.detected_type == ClassificationCategory.UNKNOWN
    )
    review_count = sum(1 for item in items if item.requires_review)
    classified_count = len(items) - unknown_count

    return ClassificationSummaryResponse(
        source_id=source_id,
        scan_id=scan_id,
        total_columns_evaluated=len(items),
        classified_columns=classified_count,
        unknown_columns=unknown_count,
        review_required_columns=review_count,
        counts_by_category=dict(sorted(category_counts.items())),
        counts_by_sensitivity=dict(sorted(sensitivity_counts.items())),
        confidence_note=CONFIDENCE_DISCLAIMER,
        classifications=items,
    )


def classify_source(
    db: Session,
    source_id: str,
) -> ClassificationSummaryResponse:
    """Classify all profiled columns from the latest COMPLETED scan of a source.

    Reads only persisted metadata and safe aggregate ``ColumnProfile`` statistics;
    never accesses raw CSV files or stores raw sample values.
    """
    source = get_source(db, source_id)
    latest_scan = db.scalar(
        select(ScanRun)
        .where(ScanRun.source_id == source.source_id, ScanRun.status == "COMPLETED")
        .order_by(ScanRun.scan_version.desc())
        .limit(1)
    )
    if latest_scan is None:
        raise DataSentinelError(
            f"Source '{source_id}' has no completed scan available for classification.",
            status_code=409,
            error_code="scan_required_for_classification",
        )

    profile_rows = db.execute(
        select(ColumnProfile, SourceColumn)
        .join(SourceColumn, ColumnProfile.column_id == SourceColumn.column_id)
        .where(ColumnProfile.scan_id == latest_scan.scan_id)
        .order_by(SourceColumn.ordinal_position.asc())
    ).all()
    if not profile_rows:
        raise DataSentinelError(
            f"Source '{source_id}' has no persisted column profiles for its latest scan.",
            status_code=409,
            error_code="profiles_required_for_classification",
        )

    try:
        # Load existing classifications for this source to reconcile safely.
        existing_rows = db.execute(
            select(Classification, SourceColumn)
            .join(SourceColumn, Classification.column_id == SourceColumn.column_id)
            .where(SourceColumn.source_id == source.source_id)
        ).all()

        existing_by_scan_col: dict[tuple[str, str], Classification] = {}
        active_by_col: dict[str, list[Classification]] = {}
        for cls_row, col_row in existing_rows:
            existing_by_scan_col[(cls_row.scan_id, col_row.column_id)] = cls_row
            if _is_active_classification(cls_row):
                active_by_col.setdefault(col_row.column_id, []).append(cls_row)

        current_col_ids = {col.column_id for _, col in profile_rows}
        persisted_items: list[tuple[Classification, SourceColumn]] = []

        for profile, column in profile_rows:
            payload = profile.format_distribution if isinstance(profile.format_distribution, dict) else {}
            non_null_count = int(payload.get("non_null_count", profile.total_rows - profile.null_count))
            duplicate_count = int(
                payload.get("duplicate_count", max(non_null_count - profile.distinct_count, 0))
            )
            categories = (
                {str(k): int(v) for k, v in payload["categories"].items()}
                if isinstance(payload.get("categories"), dict)
                else {}
            )
            length_stats = (
                payload["length_stats"]
                if isinstance(payload.get("length_stats"), dict)
                else {"min": None, "max": None}
            )
            inferred_type = str(
                payload.get("inferred_type", column.inferred_data_type or "unknown")
            )

            detection = detect_column(
                DetectionInput(
                    source_id=source.source_id,
                    source_name=source.source_name,
                    source_description=source.description,
                    business_purpose=source.business_purpose,
                    column_name=column.column_name,
                    data_type=profile.data_type,
                    inferred_data_type=inferred_type,
                    total_rows=profile.total_rows,
                    null_count=profile.null_count,
                    non_null_count=non_null_count,
                    distinct_count=profile.distinct_count,
                    duplicate_count=duplicate_count,
                    format_categories=categories,
                    length_stats=length_stats,
                )
            )
            sensitivity = assign_sensitivity(detection)
            band = confidence_band(detection.confidence)
            combined_rationale = " ".join(detection.reasons + [sensitivity.rationale])

            evidence_doc = {
                "is_active": True,
                "rule_id": detection.rule_id,
                "detection_method": detection.detection_method,
                "confidence_band": band,
                "reasons": list(detection.reasons),
                "sensitivity_rationale": sensitivity.rationale,
                "signals": detection.signals,
                "source_context": {
                    "source_id": source.source_id,
                    "source_name": source.source_name,
                    "access_level": source.access_level,
                    "has_owner": source.owner is not None,
                },
            }

            same_scan_existing = existing_by_scan_col.get((latest_scan.scan_id, column.column_id))
            if same_scan_existing is not None:
                # Re-running classification on the same scan updates in place (no duplicates).
                same_scan_existing.detected_type = detection.detected_type.value
                same_scan_existing.sensitivity_level = sensitivity.level.value
                same_scan_existing.confidence = detection.confidence
                same_scan_existing.is_uncertain = detection.is_uncertain
                same_scan_existing.requires_review = detection.requires_review
                same_scan_existing.evidence = evidence_doc
                same_scan_existing.rationale = combined_rationale
                persisted_items.append((same_scan_existing, column))
                continue

            other_active = active_by_col.get(column.column_id, [])
            unreviewed_reusable: Classification | None = None
            superseded_id: str | None = None
            for prev in other_active:
                if _has_review_history(db, prev.classification_id):
                    # Preserve reviewed historical classification untouched, marked inactive.
                    prev_ev = dict(prev.evidence) if isinstance(prev.evidence, dict) else {}
                    prev_ev["is_active"] = False
                    prev_ev["superseded_by_scan_id"] = latest_scan.scan_id
                    prev.evidence = prev_ev
                    superseded_id = prev.classification_id
                elif unreviewed_reusable is None:
                    unreviewed_reusable = prev
                else:
                    prev_ev = dict(prev.evidence) if isinstance(prev.evidence, dict) else {}
                    prev_ev["is_active"] = False
                    prev_ev["superseded_by_scan_id"] = latest_scan.scan_id
                    prev.evidence = prev_ev

            if superseded_id is not None:
                evidence_doc["supersedes_classification_id"] = superseded_id

            if unreviewed_reusable is not None and superseded_id is None:
                # Reconcile prior unreviewed classification to latest scan without duplicating rows.
                unreviewed_reusable.scan_id = latest_scan.scan_id
                unreviewed_reusable.detected_type = detection.detected_type.value
                unreviewed_reusable.sensitivity_level = sensitivity.level.value
                unreviewed_reusable.confidence = detection.confidence
                unreviewed_reusable.is_uncertain = detection.is_uncertain
                unreviewed_reusable.requires_review = detection.requires_review
                unreviewed_reusable.evidence = evidence_doc
                unreviewed_reusable.rationale = combined_rationale
                persisted_items.append((unreviewed_reusable, column))
            else:
                new_record = Classification(
                    classification_id=f"CLS-{uuid.uuid4().hex[:12].upper()}",
                    scan_id=latest_scan.scan_id,
                    column_id=column.column_id,
                    detected_type=detection.detected_type.value,
                    sensitivity_level=sensitivity.level.value,
                    confidence=detection.confidence,
                    is_uncertain=detection.is_uncertain,
                    requires_review=detection.requires_review,
                    evidence=evidence_doc,
                    rationale=combined_rationale,
                )
                db.add(new_record)
                persisted_items.append((new_record, column))

        # Deactivate stale active classifications for columns removed/renamed in latest scan.
        for col_id, active_rows in active_by_col.items():
            if col_id not in current_col_ids:
                for stale in active_rows:
                    stale_ev = dict(stale.evidence) if isinstance(stale.evidence, dict) else {}
                    stale_ev["is_active"] = False
                    stale_ev["stale_reason"] = "COLUMN_NOT_IN_LATEST_SCAN"
                    stale.evidence = stale_ev

        db.flush()
        response_items = [
            _to_classification_response(record, column)
            for record, column in persisted_items
        ]
        summary = _build_summary(
            source_id=source.source_id,
            scan_id=latest_scan.scan_id,
            items=response_items,
        )

        db.add(
            AuditLog(
                event_id=f"AUD-{uuid.uuid4().hex[:12].upper()}",
                source_id=source.source_id,
                finding_id=None,
                actor=_SYSTEM_ACTOR,
                action="CLASSIFICATION_COMPLETED",
                entity_type="scan_run",
                entity_id=latest_scan.scan_id,
                previous_status=latest_scan.status,
                new_status=latest_scan.status,
                details={
                    "total_columns_evaluated": summary.total_columns_evaluated,
                    "classified_columns": summary.classified_columns,
                    "unknown_columns": summary.unknown_columns,
                    "review_required_columns": summary.review_required_columns,
                    "counts_by_category": summary.counts_by_category,
                    "counts_by_sensitivity": summary.counts_by_sensitivity,
                },
            )
        )
        db.commit()
        logger.info(
            "Classified %d columns for source %s (scan %s; %d review required).",
            summary.total_columns_evaluated,
            source.source_id,
            latest_scan.scan_id,
            summary.review_required_columns,
        )
        return summary

    except DataSentinelError:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Unexpected error during classification of source %s.", source_id)
        raise DataSentinelError(
            "Classification failed due to an unexpected internal error.",
            status_code=500,
            error_code="classification_error",
        ) from exc


def list_source_classifications(
    db: Session,
    source_id: str,
    *,
    include_inactive: bool = False,
) -> ClassificationSummaryResponse:
    """Return persisted classifications for a registered data source."""
    get_source(db, source_id)
    rows = db.execute(
        select(Classification, SourceColumn)
        .join(SourceColumn, Classification.column_id == SourceColumn.column_id)
        .where(SourceColumn.source_id == source_id)
        .order_by(SourceColumn.ordinal_position.asc())
    ).all()

    items: list[ClassificationResponse] = []
    latest_scan_id = ""
    for record, column in rows:
        if not include_inactive and not _is_active_classification(record):
            continue
        items.append(_to_classification_response(record, column))
        latest_scan_id = record.scan_id

    if not latest_scan_id:
        latest_scan = db.scalar(
            select(ScanRun)
            .where(ScanRun.source_id == source_id, ScanRun.status == "COMPLETED")
            .order_by(ScanRun.scan_version.desc())
            .limit(1)
        )
        latest_scan_id = latest_scan.scan_id if latest_scan else ""

    return _build_summary(
        source_id=source_id,
        scan_id=latest_scan_id,
        items=items,
    )


def list_all_classifications(
    db: Session,
    *,
    include_inactive: bool = False,
) -> list[ClassificationResponse]:
    """List persisted classifications across all registered data sources."""
    rows = db.execute(
        select(Classification, SourceColumn)
        .join(SourceColumn, Classification.column_id == SourceColumn.column_id)
        .order_by(SourceColumn.source_id.asc(), SourceColumn.ordinal_position.asc())
    ).all()

    items: list[ClassificationResponse] = []
    for record, column in rows:
        if not include_inactive and not _is_active_classification(record):
            continue
        items.append(_to_classification_response(record, column))
    return items


def get_classification(db: Session, classification_id: str) -> ClassificationResponse:
    """Retrieve a single persisted classification by ID or raise 404."""
    row = db.execute(
        select(Classification, SourceColumn)
        .join(SourceColumn, Classification.column_id == SourceColumn.column_id)
        .where(Classification.classification_id == classification_id)
    ).first()
    if row is None:
        raise DataSentinelError(
            f"Classification '{classification_id}' was not found.",
            status_code=404,
            error_code="classification_not_found",
        )
    record, column = row
    return _to_classification_response(record, column)
