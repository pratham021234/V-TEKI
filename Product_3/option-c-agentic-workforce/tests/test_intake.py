"""Stage 2 tests for request intake validation, persistence, idempotency, and audit."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import EmployeeRole, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.audit import AuditLog
from app.models.employee import Employee
from app.models.idempotency import IdempotencyRecord
from app.models.request import Request
from app.services.audit_service import AuditAction
from app.services.intake import (
    IdempotencyConflictError,
    IntakeError,
    compute_content_hash,
    submit_request,
)
from scripts.seed_employees import seed_employees


@pytest.fixture()
def stage2_db(tmp_path: Path):
    db_file = tmp_path / "stage2_intake.db"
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
        inactive = Employee(
            employee_id="EMP-INACTIVE",
            full_name="Inactive User",
            email="inactive.user@workflowguard.example",
            role=EmployeeRole.STAFF.value,
            department="Operations",
            is_active=False,
        )
        db.add(inactive)
        db.commit()
    try:
        yield test_engine, TestingSession
    finally:
        test_engine.dispose()


@pytest.mark.parametrize(
    "text",
    [
        "Please pay supplier invoice Rp 4,750,000. Invoice number INV-2026-104.",
        "Grant CRM access for my sales pipeline reporting.",
        "I want annual leave from January 5 to January 7, 2027.",
        "Please order a replacement laptop with 32 GB RAM.",
    ],
)
def test_submit_valid_requests_persist_verbatim_and_audit(stage2_db, text: str):
    _, SessionMaker = stage2_db
    with SessionMaker() as db:
        result = submit_request(db, employee_id="EMP-001", request_text=text)
        assert not result.is_duplicate
        assert result.request.request_id.startswith("REQ-")
        assert result.request.status == WorkflowState.SUBMITTED.value
        assert result.request.original_text == text
        assert result.request.content_hash == compute_content_hash("EMP-001", text)

        audits = db.scalars(
            select(AuditLog).where(AuditLog.request_id == result.request.id)
        ).all()
        assert len(audits) == 1
        assert audits[0].action == AuditAction.REQUEST_SUBMITTED.value
        assert audits[0].actor_id == "EMP-001"
        assert audits[0].new_status == WorkflowState.SUBMITTED.value


def test_submit_unknown_and_inactive_employee_rejected(stage2_db):
    _, SessionMaker = stage2_db
    with SessionMaker() as db:
        with pytest.raises(IntakeError) as exc_unknown:
            submit_request(db, employee_id="EMP-999", request_text="Request a laptop.")
        assert exc_unknown.value.status_code == 404

        with pytest.raises(IntakeError) as exc_inactive:
            submit_request(db, employee_id="EMP-INACTIVE", request_text="Request a laptop.")
        assert exc_inactive.value.status_code == 403


def test_submit_empty_or_whitespace_text_rejected(stage2_db):
    _, SessionMaker = stage2_db
    with SessionMaker() as db:
        for bad_text in ("", "   \n\t  "):
            with pytest.raises(IntakeError) as exc:
                submit_request(db, employee_id="EMP-001", request_text=bad_text)
            assert exc.value.status_code == 422


def test_submit_idempotent_replay_and_conflict(stage2_db):
    _, SessionMaker = stage2_db
    with SessionMaker() as db:
        text = "Pay supplier invoice IDR 12.500.000, invoice INV-2026-101."
        first = submit_request(
            db,
            employee_id="EMP-001",
            request_text=text,
            idempotency_key="key-inv-101",
        )
        assert not first.is_duplicate

        second = submit_request(
            db,
            employee_id="EMP-001",
            request_text=text,
            idempotency_key="key-inv-101",
        )
        assert second.is_duplicate
        assert second.request.id == first.request.id

        # No duplicate request, idempotency record, or REQUEST_SUBMITTED audit rows.
        assert db.scalar(select(func.count(Request.id))) == 1
        assert db.scalar(select(func.count(IdempotencyRecord.id))) == 1
        assert db.scalar(select(func.count(AuditLog.id))) == 1

        # Reusing same idempotency key with different content raises 409 conflict & audits it.
        with pytest.raises(IdempotencyConflictError) as conflict_exc:
            submit_request(
                db,
                employee_id="EMP-001",
                request_text="Different request text altogether.",
                idempotency_key="key-inv-101",
            )
        assert conflict_exc.value.status_code == 409

        conflict_audits = db.scalars(
            select(AuditLog).where(
                AuditLog.action == AuditAction.DUPLICATE_SUBMISSION_DETECTED.value
            )
        ).all()
        assert len(conflict_audits) == 1
        assert conflict_audits[0].details.get("conflict") is True


def test_header_and_body_employee_mismatch_rejected(stage2_db):
    _, SessionMaker = stage2_db
    with SessionMaker() as db:
        with pytest.raises(IntakeError) as exc:
            submit_request(
                db,
                employee_id="EMP-001",
                header_employee_id="EMP-005",
                request_text="Request CRM access.",
            )
        assert exc.value.status_code == 403
