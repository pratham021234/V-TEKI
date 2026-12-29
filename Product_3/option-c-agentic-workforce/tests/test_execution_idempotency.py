"""Stage 7 tests for durable idempotency, cross-request key isolation, and concurrency."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import ApprovalDecision, ExecutionStatus, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.execution import ToolExecution
from app.models.idempotency import IdempotencyRecord
from app.schemas.integration import SimulatedFailureMode
from app.services.approval_router import evaluate_and_route_request
from app.services.approval_service import decide_request
from app.services.audit_service import AuditAction, list_audit_events_for_request
from app.services.execution_service import (
    ExecutionError,
    execute_request,
    retry_execution,
)
from app.services.intake import submit_request
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def idem_db(tmp_path: Path):
    db_file = tmp_path / "stage7_idem.db"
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
        yield db_file, test_engine, TestingSession
    finally:
        test_engine.dispose()


def _create_approved(db: Session, emp: str, text: str) -> tuple[str, str, str]:
    sub = submit_request(db, employee_id=emp, request_text=text)
    rid = sub.request.request_id
    process_request(db, rid)
    routed = evaluate_and_route_request(db, rid)
    approver_id = routed.policy_decision["assigned_approver_id"]
    decided = decide_request(
        db, rid, actor_employee_id=approver_id, decision=ApprovalDecision.APPROVED
    )
    return rid, approver_id, decided.request.id


def test_duplicate_execute_after_success_returns_existing_without_new_operation(idem_db):
    _, _, SessionMaker = idem_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        first = execute_request(db, rid, actor_employee_id=approver_id)
        second = execute_request(db, rid, actor_employee_id=approver_id)

        assert first.duplicate_suppressed is False
        assert second.duplicate_suppressed is True
        assert second.execution.id == first.execution.id
        assert second.execution.external_reference == first.execution.external_reference
        assert second.execution.attempt_number == 1
        assert db.scalar(select(func.count(ToolExecution.id))) == 1

        actions = [a.action for a in list_audit_events_for_request(db, req_db_id)]
        assert AuditAction.EXECUTION_DUPLICATE_SUPPRESSED.value in actions


def test_duplicate_execute_after_failure_does_not_create_uncontrolled_attempt(idem_db):
    _, _, SessionMaker = idem_db
    with SessionMaker() as db:
        rid, approver_id, _ = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        first = execute_request(
            db, rid, actor_employee_id=approver_id, failure_mode=SimulatedFailureMode.EXTERNAL_REJECTION
        )
        second = execute_request(db, rid, actor_employee_id=approver_id)
        assert first.execution.status == ExecutionStatus.FAILED.value
        assert second.duplicate_suppressed is True
        assert second.execution.attempt_number == 1
        assert second.execution.status == ExecutionStatus.FAILED.value


def test_cross_request_idempotency_key_reuse_rejected(idem_db):
    _, _, SessionMaker = idem_db
    with SessionMaker() as db:
        rid1, appr1, _ = _create_approved(db, "EMP-001", "Give me read-only access to Salesforce.")
        rid2, appr2, _ = _create_approved(db, "EMP-001", "Give me read-only access to Salesforce.")

        shared_key = "shared-exec-key-001"
        res1 = execute_request(db, rid1, actor_employee_id=appr1, idempotency_key=shared_key)
        assert res1.request.status == WorkflowState.COMPLETED.value

        with pytest.raises(ExecutionError) as exc:
            execute_request(db, rid2, actor_employee_id=appr2, idempotency_key=shared_key)
        assert exc.value.status_code == 409
        assert exc.value.error_code == "cross_request_idempotency_conflict"


def test_idempotency_survives_restart(idem_db):
    db_file, _, SessionMaker = idem_db
    with SessionMaker() as db:
        rid, approver_id, _ = _create_approved(
            db, "EMP-002", "Request 2 days annual leave from 2027-01-05 to 2027-01-06."
        )
        first = execute_request(db, rid, actor_employee_id=approver_id)
        orig_key = first.execution.execution_key
        orig_ref = first.execution.external_reference

    restart_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    RestartSession = sessionmaker(bind=restart_engine, class_=Session)
    try:
        with RestartSession() as db:
            again = execute_request(db, rid, actor_employee_id=approver_id)
            assert again.duplicate_suppressed is True
            assert again.execution.execution_key == orig_key
            assert again.execution.external_reference == orig_ref
            assert db.scalar(select(func.count(ToolExecution.id))) == 1
    finally:
        restart_engine.dispose()


def test_concurrent_duplicate_execute_creates_one_logical_operation(idem_db):
    _, _, SessionMaker = idem_db
    with SessionMaker() as db:
        rid, approver_id, _ = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )

    def _run(_idx: int):
        with SessionMaker() as session:
            try:
                out = execute_request(session, rid, actor_employee_id=approver_id)
                return ("OK", out.execution.id, out.duplicate_suppressed, out.execution.external_reference)
            except ExecutionError as exc:
                return ("ERR", exc.status_code, exc.error_code, None)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_run, [1, 2]))

    with SessionMaker() as db:
        assert db.scalar(select(func.count(ToolExecution.id))) == 1
        ex = db.scalar(select(ToolExecution))
        assert ex.status == ExecutionStatus.SUCCEEDED.value
        assert ex.attempt_number == 1
        assert len(ex.result["attempts"]) == 1

    ok_refs = {r[3] for r in results if r[0] == "OK" and r[3] is not None}
    assert len(ok_refs) == 1


def test_concurrent_retry_does_not_duplicate_attempt(idem_db):
    _, _, SessionMaker = idem_db
    with SessionMaker() as db:
        rid, approver_id, _ = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        execute_request(db, rid, actor_employee_id=approver_id, failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)

    def _retry(_idx: int):
        with SessionMaker() as session:
            try:
                out = retry_execution(session, rid, actor_employee_id=approver_id)
                return ("OK", out.execution.attempt_number)
            except ExecutionError as exc:
                return ("ERR", exc.status_code, exc.error_code)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_retry, [1, 2]))

    winners = [r for r in results if r[0] == "OK"]
    conflicts = [r for r in results if r[0] == "ERR" and r[1] == 409]
    assert len(winners) == 1, f"Expected 1 retry winner, got {results}"
    assert len(conflicts) == 1, f"Expected 1 conflict, got {results}"

    with SessionMaker() as db:
        ex = db.scalar(select(ToolExecution))
        assert ex.status == ExecutionStatus.SUCCEEDED.value
        assert ex.attempt_number == 2
        assert len(ex.result["attempts"]) == 2
