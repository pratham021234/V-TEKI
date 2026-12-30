"""Pydantic schemas for metadata discovery, column profiling, and scan history."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class ColumnProfileResponse(BaseModel):
    """Privacy-safe aggregate profiling result for one discovered column."""

    model_config = ConfigDict(extra="forbid")

    profile_id: str
    scan_id: str
    column_id: str
    column_name: str
    ordinal_position: int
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


class SourceProfileResponse(BaseModel):
    """Latest completed profiling summary and per-column statistics for a source."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    scan_id: str
    scan_version: int
    file_hash: str | None = None
    row_count: int
    column_count: int
    scanned_at: datetime | None = None
    columns: list[ColumnProfileResponse]


class ScanResponse(BaseModel):
    """Safe scan execution summary and historical record."""

    model_config = ConfigDict(extra="forbid")

    scan_id: str
    source_id: str
    scan_version: int
    status: str
    file_hash: str | None = None
    rows_processed: int | None = None
    columns_discovered: int | None = None
    error_category: str | None = None
    started_at: datetime
    completed_at: datetime | None = None
