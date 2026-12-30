"""Metadata discovery engine for validated CSV data sources.

Reads CSV files strictly in memory, validates structure/encoding, computes
metadata-only column summaries, and upserts ``SourceColumn`` records without
persisting raw sample values.
"""

from __future__ import annotations

import csv
import io
import re
import uuid
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import DataSentinelError
from app.core.security import resolve_safe_data_path
from app.models import SourceColumn

_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?\d+\.\d+$")
_BOOL_VALUES = frozenset({"true", "false", "yes", "no"})
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{2}/\d{2}/\d{4}$")
_DATETIME_RE = re.compile(
    r"^\d{4}-\d{2}-\d{2}[T\s]\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$"
)


class DiscoveryError(DataSentinelError):
    """Raised when a CSV file cannot be safely parsed for metadata discovery."""

    def __init__(
        self,
        message: str,
        *,
        error_category: str,
        status_code: int = 422,
    ) -> None:
        super().__init__(
            message,
            status_code=status_code,
            error_code=error_category.lower(),
        )
        self.error_category = error_category


@dataclass(frozen=True)
class ColumnMetadataSummary:
    """Safe metadata-only discovery result for one column."""

    column_name: str
    ordinal_position: int
    pandas_dtype: str
    inferred_logical_type: str
    total_rows: int
    null_count: int
    non_null_count: int
    distinct_count: int
    duplicate_count: int
    completeness_percentage: float


@dataclass(frozen=True)
class DiscoveryResult:
    """In-memory discovery output containing metadata and the loaded DataFrame."""

    row_count: int
    column_count: int
    columns: list[ColumnMetadataSummary]
    dataframe: pd.DataFrame


def is_null_cell(value: object) -> bool:
    """Return True when a cell value is missing, None, or whitespace-only."""
    if value is None:
        return True
    if isinstance(value, str):
        return value.strip() == ""
    return bool(pd.isna(value))


def infer_logical_type(values: list[str]) -> str:
    """Infer a coarse logical data type from non-null cell strings in memory."""
    if not values:
        return "empty"

    total = len(values)
    counts = {
        "boolean": 0,
        "integer": 0,
        "decimal": 0,
        "datetime": 0,
        "date": 0,
        "json": 0,
    }

    for raw in values:
        cleaned = raw.strip()
        lowered = cleaned.lower()
        if lowered in _BOOL_VALUES:
            counts["boolean"] += 1
        elif _DATETIME_RE.match(cleaned):
            counts["datetime"] += 1
        elif _DATE_RE.match(cleaned):
            counts["date"] += 1
        elif _INT_RE.match(cleaned):
            counts["integer"] += 1
        elif _FLOAT_RE.match(cleaned):
            counts["decimal"] += 1
        elif cleaned.startswith("{") and cleaned.endswith("}"):
            counts["json"] += 1

    # Numeric columns mixing integer and decimal strings are logical decimals.
    if counts["integer"] == total:
        return "integer"
    if (counts["integer"] + counts["decimal"]) == total and counts["decimal"] > 0:
        return "decimal"
    for logical_type in ("boolean", "datetime", "date", "json"):
        if counts[logical_type] == total:
            return logical_type

    if any(count > 0 for count in counts.values()):
        non_empty_dominant = max(counts.values()) / total
        if non_empty_dominant >= 0.8:
            best = max(counts, key=lambda key: counts[key])
            return best
        return "mixed"

    return "string"


def load_and_validate_csv(
    file_path: str | Path,
    *,
    allowed_dir: Path | None = None,
) -> pd.DataFrame:
    """Safely read and structurally validate a CSV file strictly in memory."""
    resolved = resolve_safe_data_path(
        file_path,
        allowed_dir=allowed_dir,
        must_exist=True,
    )

    try:
        raw_bytes = resolved.read_bytes()
    except OSError as exc:
        raise DiscoveryError(
            "Unable to read dataset file.",
            error_category="FILE_READ_ERROR",
            status_code=500,
        ) from exc

    if not raw_bytes or not raw_bytes.strip():
        raise DiscoveryError(
            "Dataset file is empty.",
            error_category="EMPTY_FILE",
            status_code=422,
        )

    try:
        decoded_text = raw_bytes.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise DiscoveryError(
            "Dataset file is not valid UTF-8 encoded text.",
            error_category="ENCODING_ERROR",
            status_code=422,
        ) from exc

    if "\x00" in decoded_text:
        raise DiscoveryError(
            "Dataset file contains binary or null bytes.",
            error_category="MALFORMED_CSV",
            status_code=422,
        )

    try:
        reader = csv.reader(io.StringIO(decoded_text, newline=""), strict=True)
        rows = list(reader)
    except csv.Error as exc:
        raise DiscoveryError(
            "Dataset file is malformed and could not be parsed as CSV.",
            error_category="MALFORMED_CSV",
            status_code=422,
        ) from exc

    if not rows:
        raise DiscoveryError(
            "Dataset file contains no header row.",
            error_category="EMPTY_FILE",
            status_code=422,
        )

    header = [col.strip() for col in rows[0]]
    if not header or all(col == "" for col in header):
        raise DiscoveryError(
            "Dataset file contains no valid column headers.",
            error_category="NO_COLUMNS",
            status_code=422,
        )

    if any(col == "" for col in header):
        raise DiscoveryError(
            "Dataset file contains one or more empty column header names.",
            error_category="MALFORMED_CSV",
            status_code=422,
        )

    seen_headers: set[str] = set()
    duplicates: list[str] = []
    for col in header:
        if col in seen_headers and col not in duplicates:
            duplicates.append(col)
        seen_headers.add(col)
    if duplicates:
        raise DiscoveryError(
            "Dataset file contains duplicate column header names.",
            error_category="DUPLICATE_COLUMNS",
            status_code=422,
        )

    expected_width = len(header)
    for row in rows[1:]:
        if len(row) != expected_width:
            raise DiscoveryError(
                "Dataset file contains malformed rows with inconsistent column counts.",
                error_category="MALFORMED_CSV",
                status_code=422,
            )

    try:
        dataframe = pd.read_csv(
            io.StringIO(decoded_text, newline=""),
            dtype=str,
            keep_default_na=False,
        )
    except (pd.errors.ParserError, pd.errors.EmptyDataError, ValueError) as exc:
        raise DiscoveryError(
            "Dataset file could not be loaded as a structured CSV table.",
            error_category="MALFORMED_CSV",
            status_code=422,
        ) from exc

    dataframe.columns = header
    return dataframe


def discover_metadata_from_dataframe(dataframe: pd.DataFrame) -> DiscoveryResult:
    """Compute safe, metadata-only column discovery summaries from a DataFrame."""
    total_rows = int(len(dataframe))
    columns: list[ColumnMetadataSummary] = []

    for ordinal, column_name in enumerate(dataframe.columns):
        series = dataframe[column_name]
        non_null_values = [
            str(val).strip() for val in series.tolist() if not is_null_cell(val)
        ]
        non_null_count = len(non_null_values)
        null_count = total_rows - non_null_count
        distinct_count = len(set(non_null_values))
        duplicate_count = max(non_null_count - distinct_count, 0)
        completeness = (
            round((non_null_count / total_rows) * 100.0, 2) if total_rows > 0 else 0.0
        )

        columns.append(
            ColumnMetadataSummary(
                column_name=str(column_name),
                ordinal_position=ordinal,
                pandas_dtype=str(series.dtype),
                inferred_logical_type=infer_logical_type(non_null_values),
                total_rows=total_rows,
                null_count=null_count,
                non_null_count=non_null_count,
                distinct_count=distinct_count,
                duplicate_count=duplicate_count,
                completeness_percentage=completeness,
            )
        )

    return DiscoveryResult(
        row_count=total_rows,
        column_count=len(columns),
        columns=columns,
        dataframe=dataframe,
    )


def discover_and_persist_columns(
    db: Session,
    *,
    source_id: str,
    file_path: str | Path,
    allowed_dir: Path | None = None,
) -> tuple[DiscoveryResult, dict[str, SourceColumn]]:
    """Inspect a CSV file and upsert ``SourceColumn`` records idempotently."""
    dataframe = load_and_validate_csv(file_path, allowed_dir=allowed_dir)
    discovery = discover_metadata_from_dataframe(dataframe)

    existing_columns = {
        col.column_name: col
        for col in db.scalars(
            select(SourceColumn).where(SourceColumn.source_id == source_id)
        ).all()
    }

    column_records: dict[str, SourceColumn] = {}
    for summary in discovery.columns:
        existing = existing_columns.get(summary.column_name)
        if existing is None:
            record = SourceColumn(
                column_id=f"COL-{uuid.uuid4().hex[:12].upper()}",
                source_id=source_id,
                column_name=summary.column_name,
                ordinal_position=summary.ordinal_position,
                inferred_data_type=summary.inferred_logical_type,
            )
            db.add(record)
            column_records[summary.column_name] = record
        else:
            existing.ordinal_position = summary.ordinal_position
            existing.inferred_data_type = summary.inferred_logical_type
            column_records[summary.column_name] = existing

    db.flush()
    return discovery, column_records
