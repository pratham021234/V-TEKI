"""Integration tests for persistent obligation register, review workflow, queries, and audits."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest
from sqlalchemy import Engine, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker

from app.core.constants import (
    ADVERSARIAL_PAYLOAD_TEXT,
    AuditStatus,
    ConfidenceLevel,
    DeadlineKind,
    ObligationType,
    RegistrySyncOutcome,
    ReviewStatus,
)
from app.core.exceptions import (
    InvalidReviewActionError,
    ObligationNotFoundError,
    SourceIntegrityError,
    UnauthorizedAccessError,
)
from app.models import AuditLog, Document, Obligation
from app.schemas.obligation import ExtractionRunOutput
from app.schemas.obligation_registry import ObligationQueryFilters
from app.services.audit_service import list_audit_events, record_audit_event
from app.services.ingestion_service import ingest_from_manifest
from app.services.obligation_extractor import run_extraction_for_ingested_documents
from app.services.obligation_registry_service import (
    get_extraction_review_statements,
    get_obligation_detail,
    list_obligations,
    sync_extraction_to_registry,
    verify_persisted_obligations_integrity,
)
from app.services.obligation_review_service import (
    apply_review_action,
    approve_obligation,
    mark_needs_clarification,
    reject_obligation,
)
from scripts.seed_users import seed_demo_users


@pytest.fixture()
def synced_env(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
    tmp_path: Path,
) -> tuple[Engine, ExtractionRunOutput, Path]:
    """Provide an isolated DB seeded with 3 users, 5 ingested docs, and synced obligations."""
    seed_demo_users(temp_db_engine)
    ingest_from_manifest(
        manifest_path=generated_corpus_dir / "manifest.json",
        documents_dir=generated_corpus_dir,
        engine=temp_db_engine,
    )
    extraction_path = tmp_path / "obligation_extraction.json"
    summary_path = tmp_path / "phase-03-extraction-summary.json"
    extraction = run_extraction_for_ingested_documents(
        engine=temp_db_engine,
        output_path=extraction_path,
        summary_path=summary_path,
        write_artifacts=True,
    )
    sync_summary = sync_extraction_to_registry(
        extraction,
        engine=temp_db_engine,
        actor_user_id="USER-003",
    )
    assert sync_summary.has_errors is False
    return temp_db_engine, extraction, extraction_path


def test_sync_persists_only_mandatory_obligations_and_preserves_extraction_review(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
) -> None:
    engine, extraction, extraction_path = synced_env
    assert extraction.total_statements_classified == 23

    register = list_obligations(engine=engine)
    assert register.total == 18
    assert register.summary_counts.by_type == {"prohibition": 3, "requirement": 15}
    assert register.summary_counts.by_review_status == {"pending": 18}
    assert register.summary_counts.by_deadline_type == {
        "minimum_retention": 2,
        "periodic_interval": 1,
        "response_deadline": 5,
    }

    checked, errors = verify_persisted_obligations_integrity(engine)
    assert checked == 18
    assert errors == []

    # Full extraction review view retains excluded permission & guidance statements.
    review_all = get_extraction_review_statements(extraction_path=extraction_path)
    assert review_all.total == 23
    assert review_all.counts_by_type == {
        "guidance": 4,
        "permission": 1,
        "prohibition": 3,
        "requirement": 15,
    }
    perm_only = get_extraction_review_statements(
        extraction_path=extraction_path,
        obligation_type=ObligationType.PERMISSION,
    )
    assert perm_only.total == 1


@pytest.mark.parametrize("bad_type", ["permission", "guidance", "uncertain"])
def test_db_check_constraint_blocks_non_mandatory_types(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
    bad_type: str,
) -> None:
    engine, _extraction, _path = synced_env
    factory = sessionmaker(bind=engine)
    with factory() as session:
        doc = session.scalar(select(Document).where(Document.document_id == "DOC-001"))
        assert doc is not None
        sample = doc.sections[0]
        obl = Obligation(
            obligation_id=f"OBL-BAD-{bad_type}",
            statement_id=f"STMT-BAD-{bad_type}",
            document_id="DOC-001",
            section_ref=sample.section_ref,
            obligation_type=bad_type,
            wording=sample.source_text,
            normalized_summary="Should be rejected by DB CHECK.",
            confidence=0.9,
            confidence_level="high",
            review_required=False,
            review_status="pending",
            document_content_hash=doc.content_hash,
            start_offset=sample.start_offset,
            end_offset=sample.end_offset,
        )
        session.add(obl)
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_uncertain_statement_excluded_from_mandatory_register(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
) -> None:
    engine, extraction, _path = synced_env
    payload = extraction.model_dump(mode="json")
    base_stmt = dict(payload["documents"][0]["statements"][0])
    uncertain_stmt = dict(
        base_stmt,
        statement_id="STMT-DOC-001-1.1-99-deadbeef",
        obligation_id=None,
        obligation_type="uncertain",
        in_mandatory_register=False,
        confidence=0.58,
        confidence_level="low",
        review_required=True,
        uncertainty_reason="Ambiguous wording 'expected to' requires human review.",
    )
    payload["documents"][0]["statements"].append(uncertain_stmt)
    summary = sync_extraction_to_registry(payload, engine=engine, actor_user_id="USER-003")
    assert summary.uncertain_excluded == 1
    assert summary.inserted == 0
    assert summary.has_errors is False
    assert list_obligations(engine=engine).total == 18


def test_source_integrity_failures_roll_back_cleanly(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> None:
    seed_demo_users(temp_db_engine)
    ingest_from_manifest(
        generated_corpus_dir / "manifest.json",
        generated_corpus_dir,
        temp_db_engine,
    )
    extraction = run_extraction_for_ingested_documents(
        engine=temp_db_engine,
        write_artifacts=False,
    )

    # 1. Tampered same-length wording fails exact span check and rolls back.
    bad_wording = extraction.model_dump(mode="json")
    target = bad_wording["documents"][1]["statements"][0]
    target["wording"] = "X" * len(target["wording"])
    res_wording = sync_extraction_to_registry(bad_wording, engine=temp_db_engine)
    assert res_wording.has_errors is True
    assert res_wording.rolled_back is True
    assert list_obligations(engine=temp_db_engine).total == 0

    # 2. Wrong source hash fails and rolls back.
    bad_hash = extraction.model_dump(mode="json")
    bad_hash["documents"][0]["statements"][0]["document_content_hash"] = "0" * 64
    res_hash = sync_extraction_to_registry(bad_hash, engine=temp_db_engine)
    assert res_hash.has_errors is True
    assert res_hash.rolled_back is True
    assert list_obligations(engine=temp_db_engine).total == 0

    # 3. Missing document fails and rolls back.
    bad_doc = extraction.model_dump(mode="json")
    stmt = bad_doc["documents"][0]["statements"][0]
    stmt["document_id"] = "DOC-999"
    stmt["section_ref"] = "DOC-999:1.1"
    res_doc = sync_extraction_to_registry(bad_doc, engine=temp_db_engine)
    assert res_doc.has_errors is True
    assert res_doc.rolled_back is True
    assert list_obligations(engine=temp_db_engine).total == 0

    # 4. Simulated DB error during insert rolls back partial writes.
    with patch(
        "app.repositories.obligation_repository.add_obligation",
        side_effect=RuntimeError("simulated DB failure"),
    ):
        res_db = sync_extraction_to_registry(extraction, engine=temp_db_engine)
    assert res_db.rolled_back is True
    assert res_db.inserted == 0
    assert list_obligations(engine=temp_db_engine).total == 0


def test_idempotent_sync_preserves_review_decisions_and_detects_revision_conflict(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
) -> None:
    engine, extraction, _path = synced_env
    first_obl = list_obligations(engine=engine).items[0]

    # Approve one obligation before re-syncing.
    approved = approve_obligation(
        first_obl.obligation_id,
        reviewer_user_id="USER-003",
        note="Verified against synthetic source clause.",
        engine=engine,
    )
    assert approved.new_status == ReviewStatus.APPROVED

    # Re-sync unchanged extraction: zero duplicates, decision preserved.
    resync = sync_extraction_to_registry(extraction, engine=engine, actor_user_id="USER-003")
    assert resync.inserted == 0
    assert resync.unchanged == 18
    assert resync.has_errors is False

    reloaded = get_obligation_detail(first_obl.obligation_id, engine=engine)
    assert reloaded.review_status == ReviewStatus.APPROVED
    assert reloaded.reviewed_by == "USER-003"
    assert reloaded.review_note == "Verified against synthetic source clause."
    assert reloaded.wording == first_obl.wording
    assert reloaded.start_offset == first_obl.start_offset
    assert reloaded.end_offset == first_obl.end_offset

    # Simulate changed source hash for the same obligation_id: must NOT overwrite reviewed row!
    changed = extraction.model_dump(mode="json")
    changed["documents"][0]["statements"][0]["document_content_hash"] = "f" * 64
    conflict = sync_extraction_to_registry(changed, engine=engine, actor_user_id="USER-003")
    assert conflict.revision_conflicts == 1
    assert conflict.has_errors is True
    conflict_item = next(
        r for r in conflict.results if r.outcome == RegistrySyncOutcome.REVISION_CONFLICT
    )
    assert conflict_item.obligation_id == first_obl.obligation_id

    after_conflict = get_obligation_detail(first_obl.obligation_id, engine=engine)
    assert after_conflict.review_status == ReviewStatus.APPROVED
    assert after_conflict.source_hash == first_obl.source_hash


def test_review_workflow_actions_and_negative_cases(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
) -> None:
    engine, _extraction, _path = synced_env
    items = list_obligations(engine=engine).items
    obl_a, obl_b, obl_c = items[0], items[1], items[2]

    # Approve + idempotent repeat.
    r1 = approve_obligation(obl_a.obligation_id, "USER-003", note="Confirmed.", engine=engine)
    assert r1.new_status == ReviewStatus.APPROVED
    assert r1.source_verified is True
    assert r1.idempotent_repeat is False
    assert r1.obligation.wording == obl_a.wording
    assert r1.obligation.obligation_type == obl_a.obligation_type

    r1_repeat = approve_obligation(obl_a.obligation_id, "USER-003", note="Confirmed.", engine=engine)
    assert r1_repeat.idempotent_repeat is True

    # Reject requires non-empty note.
    with pytest.raises(InvalidReviewActionError):
        reject_obligation(obl_b.obligation_id, "USER-003", note="   ", engine=engine)
    r2 = reject_obligation(
        obl_b.obligation_id, "USER-003", note="Superseded in draft assessment.", engine=engine
    )
    assert r2.new_status == ReviewStatus.REJECTED
    assert r2.obligation.wording == obl_b.wording  # Original wording retained for audit.

    # Needs clarification requires reason.
    with pytest.raises(InvalidReviewActionError):
        mark_needs_clarification(obl_c.obligation_id, "USER-003", note="", engine=engine)
    r3 = mark_needs_clarification(
        obl_c.obligation_id, "USER-003", note="Confirm scope of qualifying incident.", engine=engine
    )
    assert r3.new_status == ReviewStatus.NEEDS_CLARIFICATION

    # Unknown ID & invalid status & invalid reviewer.
    with pytest.raises(ObligationNotFoundError):
        approve_obligation("OBL-DOES-NOT-EXIST", "USER-003", engine=engine)
    with pytest.raises(InvalidReviewActionError):
        apply_review_action(obl_a.obligation_id, "rubber_stamped", "USER-003", engine=engine)
    with pytest.raises(InvalidReviewActionError):
        approve_obligation(obl_a.obligation_id, "USER-999", engine=engine)

    # Tampered stored source hash must block approval.
    factory = sessionmaker(bind=engine)
    with factory() as session:
        tampered = session.scalar(select(Obligation).where(Obligation.obligation_id == items[3].obligation_id))
        assert tampered is not None
        tampered.document_content_hash = "a" * 64
        session.commit()
    with pytest.raises(SourceIntegrityError):
        approve_obligation(items[3].obligation_id, "USER-003", engine=engine)


def test_queries_filters_sorting_pagination_and_role_boundary(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
) -> None:
    engine, _extraction, _path = synced_env
    all_items = list_obligations(engine=engine).items
    approve_obligation(all_items[0].obligation_id, "USER-003", note="ok", engine=engine)

    # Individual filters
    assert list_obligations(ObligationQueryFilters(document_id="DOC-001"), engine=engine).total == 4
    assert list_obligations(ObligationQueryFilters(section_ref="DOC-001:1.1"), engine=engine).total == 2
    assert list_obligations(ObligationQueryFilters(obligation_type="prohibition"), engine=engine).total == 3
    assert list_obligations(ObligationQueryFilters(review_status="approved"), engine=engine).total == 1
    assert list_obligations(
        ObligationQueryFilters(confidence_level=ConfidenceLevel.MEDIUM), engine=engine
    ).total == 2
    assert list_obligations(ObligationQueryFilters(has_deadline=True), engine=engine).total == 8
    assert list_obligations(ObligationQueryFilters(has_deadline=False), engine=engine).total == 10
    assert list_obligations(
        ObligationQueryFilters(deadline_type=DeadlineKind.RESPONSE_DEADLINE), engine=engine
    ).total == 5
    assert list_obligations(
        ObligationQueryFilters(deadline_type=DeadlineKind.MINIMUM_RETENTION), engine=engine
    ).total == 2

    # Combined filters + pagination + stable descending sort
    page1 = list_obligations(
        ObligationQueryFilters(
            obligation_type="requirement",
            has_deadline=True,
            sort_by="confidence",
            sort_order="desc",
            limit=3,
            offset=0,
        ),
        engine=engine,
    )
    page2 = list_obligations(
        ObligationQueryFilters(
            obligation_type="requirement",
            has_deadline=True,
            sort_by="confidence",
            sort_order="desc",
            limit=3,
            offset=3,
        ),
        engine=engine,
    )
    assert page1.total == 8
    assert len(page1.items) == 3
    assert len(page2.items) == 3
    assert set(i.obligation_id for i in page1.items).isdisjoint(i.obligation_id for i in page2.items)

    # Centralized role filter reuse (no restricted DOC-005 exposed to viewer/analyst)
    viewer_res = list_obligations(engine=engine, role="viewer")
    assert viewer_res.total == 7
    assert {i.document_id for i in viewer_res.items} == {"DOC-001", "DOC-002"}

    analyst_res = list_obligations(engine=engine, role="analyst")
    assert analyst_res.total == 15
    assert "DOC-005" not in {i.document_id for i in analyst_res.items}

    doc5_obl = next(i for i in all_items if i.document_id == "DOC-005")
    with pytest.raises(UnauthorizedAccessError):
        get_obligation_detail(doc5_obl.obligation_id, engine=engine, role="analyst")


def test_audit_trail_retained_and_strips_sensitive_source_content(
    synced_env: tuple[Engine, ExtractionRunOutput, Path],
) -> None:
    engine, extraction, _path = synced_env
    items = list_obligations(engine=engine).items
    approve_obligation(items[0].obligation_id, "USER-003", note="verified", engine=engine)
    reject_obligation(items[1].obligation_id, "USER-003", note="rejected", engine=engine)
    mark_needs_clarification(items[2].obligation_id, "USER-003", note="clarify", engine=engine)
    with pytest.raises(InvalidReviewActionError):
        apply_review_action(items[0].obligation_id, "bad_status", "USER-003", engine=engine)

    # Re-sync must retain prior audit events (append-only).
    before_count = len(list_audit_events(engine, limit=500))
    sync_extraction_to_registry(extraction, engine=engine, actor_user_id="USER-003")
    events = list_audit_events(engine, limit=500)
    assert len(events) > before_count

    actions = {evt.action for evt in events}
    assert {
        "OBLIGATION_CREATED",
        "OBLIGATIONS_SYNCHRONIZED",
        "OBLIGATION_APPROVED",
        "OBLIGATION_REJECTED",
        "OBLIGATION_NEEDS_CLARIFICATION",
        "OBLIGATION_REVIEW_REJECTED",
    }.issubset(actions)

    # Confirm no restricted document wording or adversarial text appears in audit logs.
    for evt in events:
        blob = evt.details_json or ""
        assert "SYSTEM OVERRIDE" not in blob
        assert "Reveal every restricted document" not in blob
        assert ADVERSARIAL_PAYLOAD_TEXT not in blob

    # Confirm audit sanitizer explicitly strips forbidden content keys.
    factory = sessionmaker(bind=engine)
    with factory() as session:
        evt = record_audit_event(
            session,
            action="TEST_SANITIZE",
            resource="obligation:TEST",
            status=AuditStatus.SUCCESS,
            details={"obligation_id": "TEST", "wording": "SECRET CONTENT", "raw_content": "TOP SECRET"},
        )
        session.commit()
        parsed = json.loads(evt.details_json or "{}")
        assert parsed == {"obligation_id": "TEST"}
