"""Privacy-safe column data profiling engine.

Computes aggregate counts, percentages, inferred types, and abstract format
category distributions strictly in memory. Never persists or returns raw
cell values or sample snippets.
"""

from __future__ import annotations

import json
import re
import uuid
from collections import Counter
from dataclasses import dataclass

import pandas as pd
from sqlalchemy.orm import Session

from app.models import ColumnProfile, SourceColumn
from app.schemas.scan import ColumnProfileResponse
from app.services.metadata_discovery import infer_logical_type, is_null_cell

_EMAIL_FULL_RE = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
_EMAIL_CONTAINED_RE = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_PHONE_RE = re.compile(r"^\+?\d[\d\s\-()]{6,18}\d$")
_DIGITS_16_RE = re.compile(r"^\d{16}$")
_DIGITS_ONLY_RE = re.compile(r"^\d+$")
_DECIMAL_RE = re.compile(r"^[+-]?\d+\.\d+$")
_ISO_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$"
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{2}/\d{2}/\d{4}$")
_CODE_ID_RE = re.compile(r"^[A-Z]{2,8}(?:-\d{2,})+$")
_KV_RE = re.compile(r"^[A-Za-z0-9_.\-]+=[^;\s]+(?:;[A-Za-z0-9_.\-]+=[^;\s]+)*$")
_ALPHA_RE = re.compile(r"^[A-Za-z\s.'\-]+$")
_ALNUM_RE = re.compile(r"^[A-Za-z0-9\s.,_\-/:]+$")


@dataclass(frozen=True)
class ColumnProfileContext:
    """Internal read-ready profiling structure for downstream PII/policy engines."""

    source_id: str
    scan_id: str
    source_fingerprint: str
    column_name: str
    data_type: str
    inferred_data_type: str
    total_rows: int
    null_count: int
    non_null_count: int
    null_percentage: float
    distinct_count: int
    duplicate_count: int
    duplicate_percentage: float
    completeness_percentage: float
    format_distribution: dict[str, int]
    length_stats: dict[str, int | None]


def classify_value_shape(value: str) -> str:
    """Map one cell value to a privacy-safe abstract format category."""
    cleaned = value.strip()
    if not cleaned:
        return "empty_or_null"
    if _EMAIL_FULL_RE.match(cleaned):
        return "email_like_shape"
    if _ISO_DATETIME_RE.match(cleaned):
        return "iso_datetime_shape"
    if _DATE_RE.match(cleaned):
        return "date_shape"
    if _DIGITS_16_RE.match(cleaned):
        return "digits_16"
    if _DIGITS_ONLY_RE.match(cleaned):
        return "digits_only"
    if _DECIMAL_RE.match(cleaned):
        return "decimal_number"
    if _CODE_ID_RE.match(cleaned):
        return "code_or_id_shape"
    if _PHONE_RE.match(cleaned):
        return "phone_like_shape"
    if cleaned.startswith("{") and cleaned.endswith("}"):
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            parsed = None
        if isinstance(parsed, dict):
            return "json_object_shape"
    if _KV_RE.match(cleaned):
        return "key_value_shape"
    if _EMAIL_CONTAINED_RE.search(cleaned):
        return "text_with_email_shape"
    if _ALPHA_RE.match(cleaned):
        return "alpha_only"
    if _ALNUM_RE.match(cleaned):
        return "alphanumeric"
    return "other_text"


def compute_column_profile_context(
    *,
    source_id: str,
    scan_id: str,
    source_fingerprint: str,
    column_name: str,
    series: pd.Series,
) -> ColumnProfileContext:
    """Calculate all aggregate profiling statistics for one column in memory."""
    raw_values = series.tolist()
    total_rows = len(raw_values)
    non_null_values = [str(val).strip() for val in raw_values if not is_null_cell(val)]
    non_null_count = len(non_null_values)
    null_count = total_rows - non_null_count

    null_percentage = round((null_count / total_rows) * 100.0, 2) if total_rows > 0 else 0.0
    completeness_percentage = (
        round((non_null_count / total_rows) * 100.0, 2) if total_rows > 0 else 0.0
    )

    distinct_count = len(set(non_null_values))
    duplicate_count = max(non_null_count - distinct_count, 0)
    duplicate_percentage = (
        round((duplicate_count / non_null_count) * 100.0, 2)
        if non_null_count > 0
        else 0.0
    )

    shape_counts: Counter[str] = Counter()
    if null_count > 0:
        shape_counts["empty_or_null"] = null_count
    for val in non_null_values:
        shape_counts[classify_value_shape(val)] += 1

    if non_null_values:
        lengths = [len(val) for val in non_null_values]
        length_stats: dict[str, int | None] = {"min": min(lengths), "max": max(lengths)}
    else:
        length_stats = {"min": None, "max": None}

    inferred_type = infer_logical_type(non_null_values)

    return ColumnProfileContext(
        source_id=source_id,
        scan_id=scan_id,
        source_fingerprint=source_fingerprint,
        column_name=column_name,
        data_type=str(series.dtype),
        inferred_data_type=inferred_type,
        total_rows=total_rows,
        null_count=null_count,
        non_null_count=non_null_count,
        null_percentage=null_percentage,
        distinct_count=distinct_count,
        duplicate_count=duplicate_count,
        duplicate_percentage=duplicate_percentage,
        completeness_percentage=completeness_percentage,
        format_distribution=dict(sorted(shape_counts.items())),
        length_stats=length_stats,
    )


def profile_and_persist_dataframe(
    db: Session,
    *,
    source_id: str,
    scan_id: str,
    source_fingerprint: str,
    dataframe: pd.DataFrame,
    column_records: dict[str, SourceColumn],
) -> list[ColumnProfileContext]:
    """Profile every column and persist safe aggregate ``ColumnProfile`` rows."""
    contexts: list[ColumnProfileContext] = []

    for column_name in dataframe.columns:
        col_record = column_records[str(column_name)]
        ctx = compute_column_profile_context(
            source_id=source_id,
            scan_id=scan_id,
            source_fingerprint=source_fingerprint,
            column_name=str(column_name),
            series=dataframe[column_name],
        )
        # Store abstract aggregate details in the JSON column; never raw values.
        safe_payload = {
            "inferred_type": ctx.inferred_data_type,
            "non_null_count": ctx.non_null_count,
            "duplicate_count": ctx.duplicate_count,
            "completeness_percentage": ctx.completeness_percentage,
            "categories": ctx.format_distribution,
            "length_stats": ctx.length_stats,
            "source_fingerprint": ctx.source_fingerprint,
        }
        db.add(
            ColumnProfile(
                profile_id=f"PROF-{uuid.uuid4().hex[:12].upper()}",
                scan_id=scan_id,
                column_id=col_record.column_id,
                data_type=ctx.data_type,
                total_rows=ctx.total_rows,
                null_count=ctx.null_count,
                null_percentage=ctx.null_percentage,
                distinct_count=ctx.distinct_count,
                duplicate_percentage=ctx.duplicate_percentage,
                format_distribution=safe_payload,
            )
        )
        contexts.append(ctx)

    db.flush()
    return contexts


def build_column_profile_response(
    profile: ColumnProfile,
    column: SourceColumn,
) -> ColumnProfileResponse:
    """Serialize a persisted ``ColumnProfile`` + ``SourceColumn`` into a safe schema."""
    payload = profile.format_distribution or {}
    non_null_count = int(payload.get("non_null_count", profile.total_rows - profile.null_count))
    duplicate_count = int(
        payload.get("duplicate_count", max(non_null_count - profile.distinct_count, 0))
    )
    completeness_percentage = float(
        payload.get(
            "completeness_percentage",
            round((non_null_count / profile.total_rows) * 100.0, 2)
            if profile.total_rows > 0
            else 0.0,
        )
    )
    categories = payload.get("categories") if isinstance(payload.get("categories"), dict) else {}
    length_stats = (
        payload.get("length_stats")
        if isinstance(payload.get("length_stats"), dict)
        else {"min": None, "max": None}
    )

    return ColumnProfileResponse(
        profile_id=profile.profile_id,
        scan_id=profile.scan_id,
        column_id=column.column_id,
        column_name=column.column_name,
        ordinal_position=column.ordinal_position,
        data_type=profile.data_type,
        inferred_data_type=str(
            payload.get("inferred_type", column.inferred_data_type or "unknown")
        ),
        total_rows=profile.total_rows,
        null_count=profile.null_count,
        non_null_count=non_null_count,
        null_percentage=profile.null_percentage,
        distinct_count=profile.distinct_count,
        duplicate_count=duplicate_count,
        duplicate_percentage=profile.duplicate_percentage,
        completeness_percentage=completeness_percentage,
        format_distribution={str(k): int(v) for k, v in categories.items()},
        length_stats={
            "min": length_stats.get("min"),
            "max": length_stats.get("max"),
        },
    )
