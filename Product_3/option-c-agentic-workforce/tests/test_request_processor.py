"""Stage 2 tests for the coordinated request processor pipeline and rollback safety."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import app.services.request_processor as processor_module
from app.core.states import WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.audit import AuditLog
from app.models.extraction import RequestExtraction
from app.models.request import Request
from app.services.audit_service import AuditAction, list_audit_events_for_request
from app.services.intake import submit_request
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def processor_db(tmp_path: Path):
    db_file = tmp_path / "stage2_processor.db"
    test_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(test_engine)
    TestingSession = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    with TestingSession() as db:
        seed_employees(db)
    try:
        yield test_engine, TestingSession
    finally:
        test_engine.dispose()


def test_complete_request_stays_validating_never_pending_approval(processor_db):
    _, SessionMaker = processor_db
    with SessionMaker() as db:
        intake = submit_request(
            db,
            employee_id="EMP-001",
            request_text="Pay supplier invoice IDR 12.500.000, invoice INV-2026-101.",
        )
        result = process_request(db, intake.request.request_id)
        assert result.request.status == WorkflowState.VALIDATING.value
        assert result.request.category == "invoice"
        assert result.extraction.amount == Decimal("12500000.00")
        assert result.extraction.currency == "IDR"
        assert result.extraction.extracted_data["amount_text"] == "IDR 12.500.000"
        assert (
            result.extraction.extracted_data["monetary_normalization"]["status"]
            == "NORMALIZED"
        )
        assert result.extraction.requires_review is False

        actions = [a.action for a in list_audit_events_for_request(db, intake.request.id)]
        assert actions == [
            AuditAction.REQUEST_SUBMITTED.value,
            AuditAction.REQUEST_CLASSIFICATION_STARTED.value,
            AuditAction.REQUEST_CLASSIFIED.value,
            AuditAction.MONETARY_NORMALIZATION_STARTED.value,
            AuditAction.MONETARY_NORMALIZATION_COMPLETED.value,
            AuditAction.REQUEST_EXTRACTION_COMPLETED.value,
        ]


def test_incomplete_unknown_and_ambiguous_move_to_needs_info(processor_db):
    _, SessionMaker = processor_db
    with SessionMaker() as db:
        texts = [
            "Pay invoice immediately.",
            "Hello, just checking in.",
            "Order a laptop and also grant production database access.",
        ]
        for text in texts:
            intake = submit_request(db, employee_id="EMP-001", request_text=text)
            res = process_request(db, intake.request.request_id)
            assert res.request.status == WorkflowState.NEEDS_INFO.value
            assert res.extraction.requires_review is True
            actions = [a.action for a in list_audit_events_for_request(db, intake.request.id)]
            assert AuditAction.REQUEST_NEEDS_INFORMATION.value in actions


def test_repeat_and_reclassify_do_not_create_duplicate_extractions(processor_db):
    _, SessionMaker = processor_db
    with SessionMaker() as db:
        intake = submit_request(
            db,
            employee_id="EMP-001",
            request_text="Give me read-only access to Salesforce.",
        )
        first = process_request(db, intake.request.request_id)
        assert not first.already_processed
        assert not first.reclassified

        # Repeat without reclassify -> idempotent no-op.
        repeat = process_request(db, intake.request.request_id, reclassify=False)
        assert repeat.already_processed is True
        assert db.scalar(select(func.count(RequestExtraction.id))) == 1
        count_before_reclassify = db.scalar(select(func.count(AuditLog.id)))

        # Explicit reclassify -> still 1 extraction row, prior snapshot audited.
        reclassified = process_request(
            db,
            intake.request.request_id,
            reclassify=True,
            actor_id="EMP-009",
        )
        assert reclassified.reclassified is True
        assert db.scalar(select(func.count(RequestExtraction.id))) == 1
        assert db.scalar(select(func.count(AuditLog.id))) > count_before_reclassify

        reclass_events = db.scalars(
            select(AuditLog).where(
                AuditLog.request_id == intake.request.id,
                AuditLog.action == AuditAction.REQUEST_RECLASSIFIED.value,
            )
        ).all()
        assert len(reclass_events) == 1
        assert reclass_events[0].actor_id == "EMP-009"
        assert reclass_events[0].details["previous_extraction"]["system_name"] == "Salesforce"


def test_transaction_rolls_back_on_extraction_failure(processor_db, monkeypatch):
    _, SessionMaker = processor_db
    with SessionMaker() as db:
        intake = submit_request(
            db,
            employee_id="EMP-001",
            request_text="Pay supplier invoice Rp 4,750,000 INV-2026-888.",
        )

        def _boom(*_args, **_kwargs):
            raise RuntimeError("Simulated extraction crash")

        monkeypatch.setattr(processor_module, "extract_request_data", _boom)
        with pytest.raises(RuntimeError, match="Simulated extraction crash"):
            process_request(db, intake.request.request_id)

        db.expire_all()
        reloaded = db.get(Request, intake.request.id)
        assert reloaded is not None
        assert reloaded.status == WorkflowState.SUBMITTED.value
        assert reloaded.category is None
        assert db.scalar(select(func.count(RequestExtraction.id))) == 0

        fail_events = db.scalars(
            select(AuditLog).where(
                AuditLog.request_id == intake.request.id,
                AuditLog.action == AuditAction.REQUEST_CLASSIFICATION_FAILED.value,
            )
        ).all()
        assert len(fail_events) == 1
