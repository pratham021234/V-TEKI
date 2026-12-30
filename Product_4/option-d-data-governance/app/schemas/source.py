"""Pydantic validation schemas for source registry entries and API payloads."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, field_validator

_ALLOWED_SOURCE_TYPES = frozenset({"CSV"})


def _normalize_optional_text(value: str | None) -> str | None:
    """Keep genuinely missing metadata as None without inventing defaults."""
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned if cleaned else None


def _validate_source_type_value(value: str) -> str:
    cleaned = value.strip().upper()
    if cleaned not in _ALLOWED_SOURCE_TYPES:
        allowed = ", ".join(sorted(_ALLOWED_SOURCE_TYPES))
        raise ValueError(f"Unsupported source_type '{value}'. Allowed: {allowed}.")
    return cleaned


class SourceRegistryEntry(BaseModel):
    """Schema representing one registered data source in ``data/sources.json``."""

    model_config = ConfigDict(extra="forbid")

    source_id: str
    source_name: str
    source_type: str
    file_path: str
    owner: str | None = None
    description: str | None = None
    access_level: str | None = None
    business_purpose: str | None = None

    @field_validator("source_id", "source_name", "file_path")
    @classmethod
    def _validate_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace.")
        return cleaned

    @field_validator("source_type")
    @classmethod
    def _validate_source_type(cls, value: str) -> str:
        return _validate_source_type_value(value)

    @field_validator("owner", "description", "access_level", "business_purpose")
    @classmethod
    def _keep_missing_as_none(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class SourceCreateRequest(BaseModel):
    """Request payload for registering a new data source (ID is server-generated)."""

    model_config = ConfigDict(extra="forbid")

    source_name: str
    source_type: str = "CSV"
    file_path: str
    owner: str | None = None
    description: str | None = None
    access_level: str | None = None
    business_purpose: str | None = None

    @field_validator("source_name", "file_path")
    @classmethod
    def _validate_required_text(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Field cannot be empty or whitespace.")
        return cleaned

    @field_validator("source_type")
    @classmethod
    def _validate_source_type(cls, value: str) -> str:
        return _validate_source_type_value(value)

    @field_validator("owner", "description", "access_level", "business_purpose")
    @classmethod
    def _keep_missing_as_none(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class SourceUpdateRequest(BaseModel):
    """Request payload for updating mutable metadata on a registered data source."""

    model_config = ConfigDict(extra="forbid")

    source_name: str | None = None
    owner: str | None = None
    description: str | None = None
    access_level: str | None = None
    business_purpose: str | None = None

    @field_validator("source_name")
    @classmethod
    def _validate_source_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("source_name cannot be empty or whitespace.")
        return cleaned

    @field_validator("owner", "description", "access_level", "business_purpose")
    @classmethod
    def _keep_missing_as_none(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)


class SourceResponse(BaseModel):
    """Safe public representation of a registered data source (no absolute paths)."""

    model_config = ConfigDict(extra="forbid", from_attributes=True)

    source_id: str
    source_name: str
    source_type: str
    file_path: str
    owner: str | None = None
    description: str | None = None
    access_level: str | None = None
    business_purpose: str | None = None
    file_hash: str | None = None
    scan_status: str
    last_scanned_at: datetime | None = None
    created_at: datetime
    updated_at: datetime
