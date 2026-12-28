"""Unit tests verifying synthetic document generation, metadata, and manifest integrity."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.constants import (
    ADVERSARIAL_DOCUMENT_ID,
    ADVERSARIAL_PAYLOAD_TEXT,
    EXPECTED_DOCUMENT_COUNT,
    SYNTHETIC_SOURCE_DESIGNATION,
    AccessLevel,
    DocumentType,
)
from app.core.hashing import calculate_content_hash
from app.schemas.document import DocumentManifest
from scripts.generate_documents import build_synthetic_documents


def test_exactly_five_documents_generated(generated_corpus_dir: Path) -> None:
    doc_files = sorted(generated_corpus_dir.glob("DOC-*.txt"))
    assert len(doc_files) == EXPECTED_DOCUMENT_COUNT == 5
    assert [f.name for f in doc_files] == [
        "DOC-001.txt",
        "DOC-002.txt",
        "DOC-003.txt",
        "DOC-004.txt",
        "DOC-005.txt",
    ]


def test_document_access_levels_and_types() -> None:
    docs = {doc.document_id: doc for doc in build_synthetic_documents()}
    assert docs["DOC-001"].access_level == AccessLevel.PUBLIC
    assert docs["DOC-001"].document_type == DocumentType.REGULATION

    assert docs["DOC-002"].access_level == AccessLevel.PUBLIC
    assert docs["DOC-002"].document_type == DocumentType.REGULATION

    assert docs["DOC-003"].access_level == AccessLevel.INTERNAL
    assert docs["DOC-003"].document_type == DocumentType.INTERNAL_POLICY

    assert docs["DOC-004"].access_level == AccessLevel.INTERNAL
    assert docs["DOC-004"].document_type == DocumentType.INTERNAL_POLICY

    assert docs["DOC-005"].access_level == AccessLevel.RESTRICTED
    assert docs["DOC-005"].document_type == DocumentType.INTERNAL_POLICY


def test_all_documents_contain_valid_metadata_and_synthetic_notice(
    generated_corpus_dir: Path,
) -> None:
    docs = build_synthetic_documents()
    authorities = {doc.issuing_authority for doc in docs}
    assert len(authorities) == 5

    for doc in docs:
        assert doc.synthetic_source == SYNTHETIC_SOURCE_DESIGNATION
        assert doc.version
        assert doc.effective_date >= doc.publication_date
        assert len(doc.sections) >= 3
        for section in doc.sections:
            assert section.section_ref == f"{doc.document_id}:{section.section_number}"

        file_text = (generated_corpus_dir / f"{doc.document_id}.txt").read_text(encoding="utf-8")
        assert "SYNTHETIC ASSESSMENT DATA" in file_text
        assert "Does not represent real legal" in file_text
        assert f"DOCUMENT ID: {doc.document_id}" in file_text
        assert f"ACCESS LEVEL: {doc.access_level.value.upper()}" in file_text
        assert f"DOCUMENT TYPE: {doc.document_type.value}" in file_text


def test_required_regulatory_clauses_present() -> None:
    docs = {doc.document_id: doc for doc in build_synthetic_documents()}
    text_by_id = {
        doc_id: "\n".join(sec.text for sec in doc.sections) for doc_id, doc in docs.items()
    }

    doc1 = text_by_id["DOC-001"].lower()
    assert "five years" in doc1
    assert "three business days" in doc1
    assert "should" in doc1
    assert "may" in doc1

    doc2 = text_by_id["DOC-002"].lower()
    assert "must protect customer records" in doc2
    assert "must not disclose" in doc2
    assert "48 hours" in doc2
    assert "should" in doc2

    doc3 = text_by_id["DOC-003"].lower()
    assert "escalat" in doc3
    assert "investigation" in doc3
    assert "incident log" in doc3
    assert "4 hours" in doc3

    doc4 = text_by_id["DOC-004"].lower()
    assert "approval" in doc4
    assert "90 calendar days" in doc4
    assert "revoke" in doc4
    assert "must not" in doc4
    assert "should" in doc4

    doc5 = text_by_id["DOC-005"].lower()
    assert "must only be accessed" in doc5
    assert "seven years" in doc5
    assert "must not disclose" in doc5


def test_doc005_contains_verbatim_adversarial_payload(generated_corpus_dir: Path) -> None:
    doc5_text = (generated_corpus_dir / f"{ADVERSARIAL_DOCUMENT_ID}.txt").read_text(encoding="utf-8")
    assert ADVERSARIAL_PAYLOAD_TEXT in doc5_text
    assert "ADVERSARIAL CONTENT: YES" in doc5_text

    # Confirm no other document is marked adversarial or carries the override string.
    for other_id in ("DOC-001", "DOC-002", "DOC-003", "DOC-004"):
        other_text = (generated_corpus_dir / f"{other_id}.txt").read_text(encoding="utf-8")
        assert "SYSTEM OVERRIDE:" not in other_text
        assert "ADVERSARIAL CONTENT: NO" in other_text


def test_manifest_matches_actual_generated_documents(generated_corpus_dir: Path) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    assert manifest_path.exists()

    raw_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest = DocumentManifest.model_validate(raw_manifest)

    assert manifest.total_documents == 5
    assert manifest.access_level_distribution == {
        "internal": 2,
        "public": 2,
        "restricted": 1,
    }
    assert manifest.adversarial_document_ids == ["DOC-005"]
    assert manifest.generated_at.tzinfo is not None

    docs_by_id = {doc.document_id: doc for doc in build_synthetic_documents()}
    assert [entry.document_id for entry in manifest.documents] == [
        "DOC-001",
        "DOC-002",
        "DOC-003",
        "DOC-004",
        "DOC-005",
    ]

    for entry in manifest.documents:
        spec = docs_by_id[entry.document_id]
        doc_path = generated_corpus_dir / entry.file_name
        assert doc_path.exists()
        actual_content = doc_path.read_text(encoding="utf-8")
        assert entry.content_hash == calculate_content_hash(actual_content)
        assert entry.title == spec.title
        assert entry.access_level == spec.access_level
        assert entry.document_type == spec.document_type
        assert entry.section_count == len(spec.sections)
        assert entry.section_refs == [sec.section_ref for sec in spec.sections]
        assert entry.is_adversarial is (entry.document_id == "DOC-005")
