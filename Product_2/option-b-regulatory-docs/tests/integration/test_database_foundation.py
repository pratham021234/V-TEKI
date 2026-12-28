"""Integration tests for SQLAlchemy models, constraints, seeding, and relationships."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from sqlalchemy import Engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import PROJECT_ROOT, Settings
from app.core.constants import SYNTHETIC_SOURCE_DESIGNATION
from app.core.hashing import calculate_content_hash
from app.database.connection import supports_fts5
from app.models import (
    Answer,
    AuditLog,
    Citation,
    Document,
    DocumentSection,
    IngestionRun,
    Obligation,
    Question,
    User,
)
from scripts.seed_users import seed_demo_users

EXPECTED_TABLES = {
    "answers",
    "audit_logs",
    "citations",
    "document_sections",
    "documents",
    "ingestion_runs",
    "obligations",
    "questions",
    "users",
}


def _make_document(document_id: str = "DOC-001", access_level: str = "public") -> Document:
    raw = (
        f"DOCUMENT ID: {document_id}\n"
        "SECTION 1.1\n"
        "Financial institutions must maintain transaction records for five years.\n"
    )
    return Document(
        document_id=document_id,
        title="Test Regulation",
        document_type="regulation",
        issuing_authority="Fictional Test Authority",
        publication_date=date(2025, 11, 15),
        effective_date=date(2026, 1, 1),
        access_level=access_level,
        version="1.0",
        synthetic_source=SYNTHETIC_SOURCE_DESIGNATION,
        is_adversarial=False,
        source_path=f"data/raw/documents/{document_id}.txt",
        content_hash=calculate_content_hash(raw),
        raw_content=raw,
    )


def test_all_required_tables_initialized(temp_db_engine: Engine) -> None:
    tables = set(inspect(temp_db_engine).get_table_names())
    assert EXPECTED_TABLES.issubset(tables)
    assert isinstance(supports_fts5(temp_db_engine), bool)


def test_seed_demo_users_is_idempotent(temp_db_engine: Engine, db_session: Session) -> None:
    first_run = seed_demo_users(temp_db_engine)
    assert len(first_run) == 3
    assert all(item["action"] == "created" for item in first_run)

    second_run = seed_demo_users(temp_db_engine)
    assert len(second_run) == 3
    assert all(item["action"] == "updated" for item in second_run)

    users = db_session.scalars(select(User).order_by(User.user_id)).all()
    assert [u.user_id for u in users] == ["USER-001", "USER-002", "USER-003"]
    assert [u.role for u in users] == ["viewer", "analyst", "compliance_officer"]
    assert all(u.is_demo is True for u in users)


def test_duplicate_document_id_rejected(db_session: Session) -> None:
    doc1 = _make_document("DOC-001")
    doc1_dup = _make_document("DOC-001")
    db_session.add(doc1)
    db_session.commit()

    db_session.add(doc1_dup)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_invalid_constraints_rejected(db_session: Session) -> None:
    # Invalid access level
    bad_doc = _make_document("DOC-009", access_level="secret")
    db_session.add(bad_doc)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Invalid role
    bad_user = User(
        user_id="USER-999",
        username="bad",
        display_name="Bad Role",
        email="bad@regintel.local",
        role="admin",
    )
    db_session.add(bad_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    # Invalid obligation classification
    valid_doc = _make_document("DOC-002")
    clause = "Financial institutions must maintain transaction records for five years."
    start = valid_doc.raw_content.index(clause)
    end = start + len(clause)
    section = DocumentSection(
        document_id="DOC-002",
        section_ref="DOC-002:1.1",
        section_number="1.1",
        heading="Retention",
        sequence_order=0,
        start_offset=start,
        end_offset=end,
        source_text=clause,
    )
    db_session.add_all([valid_doc, section])
    db_session.commit()

    bad_obl = Obligation(
        obligation_id="OBL-BAD",
        document_id="DOC-002",
        section_ref="DOC-002:1.1",
        obligation_type="mandate_guess",
        wording=clause,
        normalized_summary="Bad type",
        confidence=0.9,
        review_required=False,
        review_status="not_required",
        document_content_hash=valid_doc.content_hash,
        start_offset=start,
        end_offset=end,
    )
    db_session.add(bad_obl)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_full_model_relationships_persist_and_preserve_offsets(db_session: Session) -> None:
    user = User(
        user_id="USER-001",
        username="viewer",
        display_name="Viewer",
        email="viewer@regintel.local",
        role="viewer",
    )
    doc = _make_document("DOC-001", access_level="public")
    clause = "Financial institutions must maintain transaction records for five years."
    start = doc.raw_content.index(clause)
    end = start + len(clause)

    section = DocumentSection(
        document_id="DOC-001",
        section_ref="DOC-001:1.1",
        section_number="1.1",
        heading="Transaction Record Retention",
        sequence_order=0,
        start_offset=start,
        end_offset=end,
        source_text=clause,
    )
    obligation = Obligation(
        obligation_id="OBL-001",
        document_id="DOC-001",
        section_ref="DOC-001:1.1",
        obligation_type="requirement",
        wording=clause,
        normalized_summary="Retain transaction records for five years.",
        deadline_text="five years",
        deadline_normalized_json=json.dumps({"value": 5, "unit": "years"}),
        confidence=0.98,
        review_required=False,
        review_status="not_required",
        document_content_hash=doc.content_hash,
        start_offset=start,
        end_offset=end,
    )
    run = IngestionRun(
        run_id="RUN-001",
        document_id="DOC-001",
        source_path=doc.source_path,
        content_hash=doc.content_hash,
        status="completed",
        sections_extracted=1,
        obligations_extracted=1,
    )
    question = Question(
        question_id="Q-001",
        user_id="USER-001",
        user_role="viewer",
        question_text="How long must transaction records be retained?",
        allowed_levels_json=json.dumps(["public"]),
    )
    answer = Answer(
        answer_id="A-001",
        question_id="Q-001",
        status="answered",
        answer_text="Transaction records must be maintained for five years.",
        confidence_label="high",
        generator_name="deterministic",
    )
    citation = Citation(
        citation_id="CIT-001",
        answer_id="A-001",
        document_id="DOC-001",
        section_ref="DOC-001:1.1",
        start_offset=start,
        end_offset=end,
        quoted_text=clause,
        document_content_hash=doc.content_hash,
        is_verified=True,
    )
    audit = AuditLog(
        event_id="EVT-001",
        user_id="USER-001",
        role="viewer",
        action="QUESTION_ASKED",
        resource="REGULATORY_QA",
        status="success",
    )

    db_session.add_all([user, doc, section, obligation, run, question, answer, citation, audit])
    db_session.commit()

    loaded_doc = db_session.scalar(select(Document).where(Document.document_id == "DOC-001"))
    assert loaded_doc is not None
    assert len(loaded_doc.sections) == 1
    assert len(loaded_doc.obligations) == 1
    assert len(loaded_doc.ingestion_runs) == 1

    loaded_sec = loaded_doc.sections[0]
    assert loaded_doc.raw_content[loaded_sec.start_offset : loaded_sec.end_offset] == loaded_sec.source_text

    loaded_ans = db_session.scalar(select(Answer).where(Answer.answer_id == "A-001"))
    assert loaded_ans is not None
    assert loaded_ans.question.user.user_id == "USER-001"
    assert len(loaded_ans.citations) == 1
    assert loaded_ans.citations[0].section.section_ref == "DOC-001:1.1"
    assert loaded_doc.raw_content[
        loaded_ans.citations[0].start_offset : loaded_ans.citations[0].end_offset
    ] == loaded_ans.citations[0].quoted_text


def test_config_resolves_relative_sqlite_url_inside_product_dir() -> None:
    cfg = Settings(database_url="sqlite:///./data/custom_test.db", default_demo_role="ANALYST")
    expected = (PROJECT_ROOT / "data" / "custom_test.db").resolve()
    assert cfg.sqlite_file_path == expected
    assert cfg.default_demo_role == "analyst"
    assert cfg.enable_external_llm is False
