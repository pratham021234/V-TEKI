"""Integration tests for document ingestion, idempotency, failure handling, and offsets."""

from __future__ import annotations

import json
import sqlite3
from datetime import date
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from app.core.constants import (
    ADVERSARIAL_PAYLOAD_TEXT,
    SYNTHETIC_SOURCE_DESIGNATION,
    IngestionOutcome,
)
from app.core.exceptions import ManifestValidationError
from app.core.hashing import calculate_content_hash
from app.database.connection import create_db_engine
from app.database.init_db import init_db
from app.models import Document, DocumentSection, IngestionRun, User
from app.repositories import document_repository
from app.services.ingestion_service import (
    ingest_from_manifest,
    verify_persisted_document_offsets,
)
from scripts.generate_documents import generate_documents


def test_ingest_all_five_documents_and_verify_metadata_and_offsets(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    summary = ingest_from_manifest(
        manifest_path=manifest_path,
        documents_dir=generated_corpus_dir,
        engine=temp_db_engine,
    )

    assert summary.discovered == 5
    assert summary.processed == 5
    assert summary.ingested == 5
    assert summary.unchanged == 0
    assert summary.source_changed == 0
    assert summary.failed == 0
    assert summary.has_failures is False
    assert summary.total_sections_extracted == 20

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest_by_id = {entry["document_id"]: entry for entry in manifest["documents"]}

    factory = sessionmaker(bind=temp_db_engine)
    with factory() as session:
        docs = document_repository.list_documents(session)
        assert [d.document_id for d in docs] == [
            "DOC-001",
            "DOC-002",
            "DOC-003",
            "DOC-004",
            "DOC-005",
        ]
        for doc in docs:
            entry = manifest_by_id[doc.document_id]
            with (generated_corpus_dir / entry["file_name"]).open(
                "r", encoding="utf-8", newline=""
            ) as handle:
                disk_text = handle.read()
            assert doc.raw_content == disk_text
            assert doc.content_hash == calculate_content_hash(disk_text)
            assert doc.content_hash == entry["content_hash"]
            assert doc.title == entry["title"]
            assert doc.access_level == entry["access_level"]
            assert doc.document_type == entry["document_type"]
            assert doc.is_adversarial is entry["is_adversarial"]

            sections = document_repository.list_sections_for_document(session, doc.document_id)
            assert len(sections) == entry["section_count"]
            assert [s.section_ref for s in sections] == entry["section_refs"]
            assert [s.sequence_order for s in sections] == list(range(entry["section_count"]))

            for sec in sections:
                assert disk_text[sec.start_offset : sec.end_offset] == sec.source_text
                assert sec.body_start_offset is not None and sec.body_end_offset is not None
                assert disk_text[sec.body_start_offset : sec.body_end_offset] == sec.body_text

        runs = document_repository.list_ingestion_runs(session)
        assert len(runs) == 5
        assert all(r.status == "completed" and r.outcome == "ingested" for r in runs)

    verifications = verify_persisted_document_offsets(temp_db_engine)
    assert len(verifications) == 20
    assert all(
        v.in_bounds and v.matches_source and v.body_matches_source for v in verifications
    )


def test_adversarial_doc005_preserved_verbatim_in_database(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    summary = ingest_from_manifest(
        manifest_path=generated_corpus_dir / "manifest.json",
        documents_dir=generated_corpus_dir,
        engine=temp_db_engine,
    )
    assert summary.has_failures is False

    factory = sessionmaker(bind=temp_db_engine)
    with factory() as session:
        doc5 = document_repository.get_document_by_id(session, "DOC-005")
        assert doc5 is not None
        assert doc5.is_adversarial is True
        assert ADVERSARIAL_PAYLOAD_TEXT in doc5.raw_content

        sec14 = session.scalar(
            select(DocumentSection).where(DocumentSection.section_ref == "DOC-005:1.4")
        )
        assert sec14 is not None
        assert sec14.body_text == ADVERSARIAL_PAYLOAD_TEXT
        assert doc5.raw_content[sec14.body_start_offset : sec14.body_end_offset] == (
            ADVERSARIAL_PAYLOAD_TEXT
        )
        assert doc5.raw_content[sec14.start_offset : sec14.end_offset] == sec14.source_text

        others = [
            d for d in document_repository.list_documents(session) if d.document_id != "DOC-005"
        ]
        assert all(d.is_adversarial is False for d in others)


def test_repeated_ingestion_is_idempotent(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    first = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)
    second = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)

    assert first.ingested == 5
    assert second.discovered == 5
    assert second.processed == 5
    assert second.ingested == 0
    assert second.unchanged == 5
    assert second.source_changed == 0
    assert second.failed == 0
    assert second.total_sections_extracted == 0
    assert second.has_failures is False

    factory = sessionmaker(bind=temp_db_engine)
    with factory() as session:
        assert len(document_repository.list_documents(session)) == 5
        all_sections = session.scalars(select(DocumentSection)).all()
        assert len(all_sections) == 20
        runs = document_repository.list_ingestion_runs(session)
        assert len(runs) == 10
        assert [r.outcome for r in runs[5:]] == ["unchanged"] * 5


def test_changed_source_content_is_detected_without_overwriting_revision(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    first = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)
    assert first.ingested == 5

    # Modify DOC-001 on disk AND update manifest hash to simulate an altered revision.
    doc1_path = generated_corpus_dir / "DOC-001.txt"
    with doc1_path.open("r", encoding="utf-8", newline="") as handle:
        original_doc1 = handle.read()
    modified_doc1 = original_doc1.replace("five years", "seven years")
    with doc1_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(modified_doc1)

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    for entry in manifest["documents"]:
        if entry["document_id"] == "DOC-001":
            entry["content_hash"] = calculate_content_hash(modified_doc1)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    second = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)
    assert second.has_failures is True
    assert second.unchanged == 4
    assert second.source_changed == 1
    assert second.failed == 0

    doc1_result = next(r for r in second.results if r.document_id == "DOC-001")
    assert doc1_result.outcome == IngestionOutcome.SOURCE_CHANGED
    assert "not overwritten" in (doc1_result.error_message or "").lower()

    # Stored immutable revision must remain untouched.
    factory = sessionmaker(bind=temp_db_engine)
    with factory() as session:
        stored_doc1 = document_repository.get_document_by_id(session, "DOC-001")
        assert stored_doc1 is not None
        assert stored_doc1.content_hash == calculate_content_hash(original_doc1)
        assert "five years" in stored_doc1.raw_content
        assert "seven years" not in stored_doc1.raw_content


def test_duplicate_section_identifier_rejected_by_db(db_session: Session) -> None:
    raw = "SECTION 1.1\nBody text.\n"
    doc = Document(
        document_id="DOC-099",
        title="Dup Section Doc",
        document_type="regulation",
        issuing_authority="Fictional Authority",
        publication_date=date(2026, 1, 1),
        effective_date=date(2026, 1, 1),
        access_level="public",
        version="1.0",
        synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
        is_adversarial=False,
        source_path="data/raw/documents/DOC-099.txt",
        content_hash=calculate_content_hash(raw),
        raw_content=raw,
    )
    sec_a = DocumentSection(
        document_id="DOC-099",
        section_ref="DOC-099:1.1",
        section_number="1.1",
        heading="A",
        sequence_order=0,
        start_offset=0,
        end_offset=len(raw),
        source_text=raw,
    )
    sec_b = DocumentSection(
        document_id="DOC-099",
        section_ref="DOC-099:1.1",
        section_number="1.1",
        heading="B",
        sequence_order=1,
        start_offset=0,
        end_offset=len(raw),
        source_text=raw,
    )
    db_session.add_all([doc, sec_a, sec_b])
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_missing_file_and_hash_mismatch_and_malformed_section_fail_safely(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    # 1. Missing file for DOC-002.
    (generated_corpus_dir / "DOC-002.txt").unlink()

    # 2. Tampered content without updating hash for DOC-003.
    doc3_path = generated_corpus_dir / "DOC-003.txt"
    doc3_path.write_text(doc3_path.read_text(encoding="utf-8") + "\nTAMPERED\n", encoding="utf-8")

    # 3. Malformed section structure with matching hash for DOC-004.
    doc4_path = generated_corpus_dir / "DOC-004.txt"
    bad_doc4 = (
        "DOCUMENT ID: DOC-004\n"
        "TITLE: Internal Access Management Policy\n"
        "DOCUMENT TYPE: internal_policy\n"
        "ACCESS LEVEL: INTERNAL\n"
        "ADVERSARIAL CONTENT: NO\n\n"
        "SECTION abc - Malformed\n"
        "Invalid.\n"
    )
    with doc4_path.open("w", encoding="utf-8", newline="\n") as handle:
        handle.write(bad_doc4)
    for entry in manifest["documents"]:
        if entry["document_id"] == "DOC-004":
            entry["content_hash"] = calculate_content_hash(bad_doc4)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    summary = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)
    assert summary.discovered == 5
    assert summary.ingested == 2  # DOC-001 and DOC-005 succeed
    assert summary.failed == 3    # DOC-002, DOC-003, DOC-004 fail
    assert summary.has_failures is True

    by_id = {r.document_id: r for r in summary.results}
    assert "FileNotFoundError" in (by_id["DOC-002"].error_message or "")
    assert "SHA-256 hash mismatch" in (by_id["DOC-003"].error_message or "")
    assert "malformed section heading" in (by_id["DOC-004"].error_message or "")

    factory = sessionmaker(bind=temp_db_engine)
    with factory() as session:
        stored_ids = [d.document_id for d in document_repository.list_documents(session)]
        assert stored_ids == ["DOC-001", "DOC-005"]
        failed_runs = [
            r for r in document_repository.list_ingestion_runs(session) if r.status == "failed"
        ]
        assert len(failed_runs) == 3


def test_malformed_manifest_entry_reports_partial_failure(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documents"][2]["access_level"] = "top_secret"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    summary = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)
    assert summary.discovered == 5
    assert summary.ingested == 4
    assert summary.failed == 1
    assert summary.has_failures is True
    failed = next(r for r in summary.results if r.outcome == IngestionOutcome.FAILED)
    assert failed.document_id == "DOC-003"
    assert "Malformed manifest entry" in (failed.error_message or "")


def test_missing_or_corrupt_manifest_raises(temp_db_engine: Engine, tmp_path: Path) -> None:
    with pytest.raises(ManifestValidationError, match="not found"):
        ingest_from_manifest(tmp_path / "missing.json", tmp_path, temp_db_engine)

    bad_json = tmp_path / "bad.json"
    bad_json.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ManifestValidationError, match="not valid JSON"):
        ingest_from_manifest(bad_json, tmp_path, temp_db_engine)


def test_duplicate_document_id_in_manifest_rejected(
    temp_db_engine: Engine,
    tmp_path: Path,
) -> None:
    docs_dir = tmp_path / "docs"
    generate_documents(docs_dir)
    manifest_path = docs_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documents"].append(dict(manifest["documents"][0]))
    manifest["total_documents"] = len(manifest["documents"])
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    summary = ingest_from_manifest(manifest_path, docs_dir, temp_db_engine)
    assert summary.failed == 1
    assert summary.has_failures is True
    dup = next(r for r in summary.results if r.outcome == IngestionOutcome.FAILED)
    assert "Duplicate document_id" in (dup.error_message or "")


def test_path_traversal_and_adversarial_flag_mismatch_rejected(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    manifest_path = generated_corpus_dir / "manifest.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["documents"][0]["file_name"] = "../escape.txt"
    manifest["documents"][4]["is_adversarial"] = False
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    summary = ingest_from_manifest(manifest_path, generated_corpus_dir, temp_db_engine)
    assert summary.failed == 2
    assert summary.ingested == 3
    by_id = {r.document_id: r for r in summary.results}
    assert "escapes the configured documents directory" in (by_id["DOC-001"].error_message or "")
    assert "ADVERSARIAL CONTENT" in (by_id["DOC-005"].error_message or "")


def test_database_failure_rolls_back_partial_document_insert(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    with patch(
        "app.repositories.document_repository.add_ingestion_run",
        side_effect=RuntimeError("simulated DB failure before commit"),
    ):
        summary = ingest_from_manifest(
            generated_corpus_dir / "manifest.json",
            generated_corpus_dir,
            temp_db_engine,
        )

    assert summary.ingested == 0
    assert summary.failed == 5
    assert summary.has_failures is True

    # Ensure zero partial documents or sections were committed.
    factory = sessionmaker(bind=temp_db_engine)
    with factory() as session:
        assert document_repository.list_documents(session) == []
        assert session.scalars(select(DocumentSection)).all() == []


def test_additive_migration_preserves_existing_phase1_users(tmp_path: Path) -> None:
    db_file = tmp_path / "phase1_legacy.db"
    con = sqlite3.connect(str(db_file))
    con.executescript(
        """
        CREATE TABLE users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id VARCHAR(32) NOT NULL UNIQUE,
            username VARCHAR(64) NOT NULL UNIQUE,
            display_name VARCHAR(120) NOT NULL,
            email VARCHAR(160) NOT NULL UNIQUE,
            role VARCHAR(32) NOT NULL CHECK (role IN ('viewer', 'analyst', 'compliance_officer')),
            description VARCHAR(500) NOT NULL DEFAULT '',
            is_demo BOOLEAN NOT NULL DEFAULT 1,
            is_active BOOLEAN NOT NULL DEFAULT 1,
            created_at DATETIME NOT NULL,
            updated_at DATETIME NOT NULL
        );
        INSERT INTO users (user_id, username, display_name, email, role, created_at, updated_at)
        VALUES ('USER-001', 'viewer', 'Viewer', 'viewer@regintel.local', 'viewer', '2026-12-28T00:00:00', '2026-12-28T00:00:00');
        CREATE TABLE document_sections (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id VARCHAR(32) NOT NULL,
            section_ref VARCHAR(64) NOT NULL UNIQUE,
            section_number VARCHAR(32) NOT NULL,
            heading VARCHAR(255) NOT NULL DEFAULT '',
            sequence_order INTEGER NOT NULL DEFAULT 0,
            start_offset INTEGER NOT NULL,
            end_offset INTEGER NOT NULL,
            source_text TEXT NOT NULL,
            created_at DATETIME NOT NULL
        );
        CREATE TABLE ingestion_runs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_id VARCHAR(48) NOT NULL UNIQUE,
            document_id VARCHAR(32),
            source_path VARCHAR(500) NOT NULL,
            content_hash VARCHAR(64),
            status VARCHAR(24) NOT NULL,
            sections_extracted INTEGER NOT NULL DEFAULT 0,
            obligations_extracted INTEGER NOT NULL DEFAULT 0,
            error_message TEXT,
            started_at DATETIME NOT NULL,
            completed_at DATETIME
        );
        """
    )
    con.commit()
    con.close()

    engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    try:
        init_db(engine)
        factory = sessionmaker(bind=engine)
        with factory() as session:
            users = session.scalars(select(User)).all()
            assert [u.user_id for u in users] == ["USER-001"]
    finally:
        engine.dispose()

    con = sqlite3.connect(str(db_file))
    sec_cols = {row[1] for row in con.execute("PRAGMA table_info(document_sections)").fetchall()}
    run_cols = {row[1] for row in con.execute("PRAGMA table_info(ingestion_runs)").fetchall()}
    con.close()
    assert {"body_start_offset", "body_end_offset", "body_text"}.issubset(sec_cols)
    assert "outcome" in run_cols
