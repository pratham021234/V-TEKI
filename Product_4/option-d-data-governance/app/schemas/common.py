"""Shared API response and error schemas."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict


class ErrorResponse(BaseModel):
    """Structured error payload returned by exception handlers."""

    model_config = ConfigDict(extra="forbid")

    error: str
    detail: str
    status_code: int
    metadata: dict[str, Any] | None = None


class DatabaseHealth(BaseModel):
    """Real database connectivity and integrity probe summary."""

    model_config = ConfigDict(extra="forbid")

    connected: bool
    dialect: str
    tables_count: int | None = None
    foreign_keys_enabled: bool | None = None
    error: str | None = None


class HealthResponse(BaseModel):
    """Application health endpoint response."""

    model_config = ConfigDict(extra="forbid")

    status: str
    service: str
    version: str
    environment: str
    timestamp: str
    database: DatabaseHealth
