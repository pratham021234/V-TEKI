"""Ingestion request/response schemas."""

from typing import Any, Optional

from pydantic import BaseModel, Field


class IngestionRunRequest(BaseModel):
    source_dir: Optional[str] = Field(
        default=None,
        description="Optional override directory; defaults to configured RAW_DATA_DIR.",
    )
    dataset_name: Optional[str] = Field(
        default=None,
        description="Optional single dataset to ingest (customers, devices, login_events, transactions, reviewed_outcomes). Omit for full ordered ingestion.",
    )


class IngestionRunSummary(BaseModel):
    run_id: str
    status: str
    triggered_by: str
    source_dir: str
    started_at: str
    completed_at: Optional[str] = None
    summary: dict[str, Any] = Field(default_factory=dict)
    error_message: Optional[str] = None


class QuarantineItem(BaseModel):
    id: int
    source_file: str
    source_row: Optional[int] = None
    record_type: str
    raw_payload: dict[str, Any]
    reason_code: str
    reason_description: Optional[str] = None
    quarantined_at: str
    ingestion_run_id: str
