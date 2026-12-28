"""Pydantic schemas validating synthetic document metadata and manifests."""

from __future__ import annotations

from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.constants import (
    SYNTHETIC_SOURCE_DESIGNATION,
    AccessLevel,
    DocumentType,
)


class DocumentSectionSpec(BaseModel):
    """Structured specification of a numbered section within a document."""

    model_config = ConfigDict(extra="forbid")

    section_ref: str = Field(min_length=1, max_length=64)
    section_number: str = Field(min_length=1, max_length=32)
    heading: str = Field(min_length=1, max_length=255)
    text: str = Field(min_length=1)


class DocumentMetadata(BaseModel):
    """Complete validated metadata and sections for a source document."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(pattern=r"^DOC-\d{3}$")
    title: str = Field(min_length=1, max_length=255)
    document_type: DocumentType
    issuing_authority: str = Field(min_length=1, max_length=255)
    publication_date: date
    effective_date: date
    access_level: AccessLevel
    version: str = Field(min_length=1, max_length=32)
    synthetic_source: str = Field(default=SYNTHETIC_SOURCE_DESIGNATION)
    is_adversarial: bool = Field(default=False)
    sections: list[DocumentSectionSpec] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_dates_and_section_refs(self) -> DocumentMetadata:
        if self.effective_date < self.publication_date:
            raise ValueError(
                f"{self.document_id}: effective_date ({self.effective_date}) "
                f"cannot precede publication_date ({self.publication_date})."
            )
        seen_refs: set[str] = set()
        seen_numbers: set[str] = set()
        expected_prefix = f"{self.document_id}:"
        for sec in self.sections:
            if not sec.section_ref.startswith(expected_prefix):
                raise ValueError(
                    f"Section ref '{sec.section_ref}' must start with '{expected_prefix}'."
                )
            if sec.section_ref != f"{expected_prefix}{sec.section_number}":
                raise ValueError(
                    f"Section ref '{sec.section_ref}' does not match section number '{sec.section_number}'."
                )
            if sec.section_ref in seen_refs:
                raise ValueError(f"Duplicate section_ref '{sec.section_ref}' in {self.document_id}.")
            if sec.section_number in seen_numbers:
                raise ValueError(
                    f"Duplicate section_number '{sec.section_number}' in {self.document_id}."
                )
            seen_refs.add(sec.section_ref)
            seen_numbers.add(sec.section_number)
        return self


class DocumentManifestEntry(BaseModel):
    """Per-document entry recorded in data/raw/documents/manifest.json."""

    model_config = ConfigDict(extra="forbid")

    document_id: str = Field(pattern=r"^DOC-\d{3}$")
    file_name: str = Field(min_length=1)
    title: str = Field(min_length=1)
    document_type: DocumentType
    issuing_authority: str = Field(min_length=1)
    publication_date: date
    effective_date: date
    access_level: AccessLevel
    version: str = Field(min_length=1)
    synthetic_source: str = Field(min_length=1)
    section_count: int = Field(ge=1)
    section_refs: list[str] = Field(min_length=1)
    content_hash: str = Field(pattern=r"^[a-f0-9]{64}$")
    is_adversarial: bool


class DocumentManifest(BaseModel):
    """Top-level manifest describing the generated synthetic document corpus."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = Field(default="1.0")
    generated_at: datetime
    synthetic_source: str = Field(default=SYNTHETIC_SOURCE_DESIGNATION)
    synthetic_notice: str = Field(min_length=1)
    total_documents: int = Field(ge=1)
    access_level_distribution: dict[str, int]
    adversarial_document_ids: list[str]
    documents: list[DocumentManifestEntry] = Field(min_length=1)
