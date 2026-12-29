"""Stage 7 tests for execution eligibility, all 4 categories, failures, retries, and recovery."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import ApprovalDecision, ExecutionStatus, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.approval import Approval
from app.models.employee import Employee
from app.models.execution import ToolExecution
from app.models.request import Request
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
def exec_db(tmp_path: Path):
    db_file = tmp_path / "stage7_exec.db"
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
    assert routed.request.status == WorkflowState.PENDING_APPROVAL.value
    approver_id = routed.policy_decision["assigned_approver_id"]
    decided = decide_request(
        db,
        rid,
        actor_employee_id=approver_id,
        decision=ApprovalDecision.APPROVED,
        comment="Approved for execution test.",
    )
    return rid, approver_id, decided.request.id


# --- Success across all 4 categories ---

@pytest.mark.parametrize(
    ("emp", "text", "expected_integration", "expected_prefix"),
    [
        (
            "EMP-001",
            "Pay supplier PT Nusantara invoice IDR 8,500,000 INV-2026-701.",
            "mock_erp_finance",
            "SIM-ERP-",
        ),
        (
            "EMP-001",
            "Give me read-only access to Salesforce.",
            "mock_iam_access",
            "SIM-IAM-",
        ),
        (
            "EMP-002",
            "Request 2 days of annual leave from 2027-01-05 to 2027-01-06.",
            "mock_hr_leave",
            "SIM-HR-",
        ),
        (
            "EMP-003",
            "Request a laptop with 32 GB RAM for my software development work.",
            "mock_procurement_assets",
            "SIM-PROC-",
        ),
    ],
)
def test_approved_requests_execute_all_four_categories(
    exec_db,
    emp: str,
    text: str,
    expected_integration: str,
    expected_prefix: str,
):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(db, emp, text)
        outcome = execute_request(db, rid, actor_employee_id=approver_id)
        assert outcome.request.status == WorkflowState.COMPLETED.value
        assert outcome.execution.status == ExecutionStatus.SUCCEEDED.value
        assert outcome.execution.attempt_number == 1
        assert outcome.execution.external_reference.startswith(expected_prefix)
        assert outcome.execution.result["integration_name"] == expected_integration
        assert outcome.execution.result["simulated"] is True
        assert len(outcome.execution.result["attempts"]) == 1

        actions = [a.action for a in list_audit_events_for_request(db, req_db_id)]
        assert AuditAction.EXECUTION_REQUESTED.value in actions
        assert AuditAction.EXECUTION_STARTED.value in actions
        assert AuditAction.EXECUTION_SUCCEEDED.value in actions


# --- Eligibility & authorization ---

@pytest.mark.parametrize(
    "state",
    [
        WorkflowState.SUBMITTED,
        WorkflowState.VALIDATING,
        WorkflowState.NEEDS_INFO,
        WorkflowState.PENDING_APPROVAL,
        WorkflowState.REJECTED,
    ],
)
def test_ineligible_request_states_cannot_execute(exec_db, state: WorkflowState):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        sub = submit_request(db, employee_id="EMP-001", request_text="Give me read-only access to Salesforce.")
        rid = sub.request.request_id
        if state == WorkflowState.VALIDATING:
            process_request(db, rid)
        elif state == WorkflowState.NEEDS_INFO:
            req = db.get(Request, sub.request.id)
            req.status = WorkflowState.NEEDS_INFO.value
            db.commit()
        elif state == WorkflowState.PENDING_APPROVAL:
            process_request(db, rid)
            evaluate_and_route_request(db, rid)
        elif state == WorkflowState.REJECTED:
            process_request(db, rid)
            routed = evaluate_and_route_request(db, rid)
            decide_request(
                db,
                rid,
                actor_employee_id=routed.policy_decision["assigned_approver_id"],
                decision=ApprovalDecision.REJECTED,
                comment="Rejected request.",
            )

        with pytest.raises(ExecutionError) as exc:
            execute_request(db, rid, actor_employee_id="EMP-009")
        assert exc.value.status_code == 409
        assert db.scalar(select(func.count(ToolExecution.id))) == 0


def test_missing_approval_record_and_pending_approval_record_blocked(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        sub = submit_request(db, employee_id="EMP-001", request_text="Give me read-only access to Salesforce.")
        process_request(db, sub.request.request_id)
        req = db.get(Request, sub.request.id)
        req.status = WorkflowState.APPROVED.value  # Forged state with no Approval row!
        db.commit()
        with pytest.raises(ExecutionError) as exc1:
            execute_request(db, sub.request.request_id, actor_employee_id="EMP-009")
        assert exc1.value.error_code == "missing_approval"

        # Routed request with decision='pending' even if status were tampered to APPROVED.
        sub2 = submit_request(db, employee_id="EMP-001", request_text="Give me read-only access to Salesforce.")
        process_request(db, sub2.request.request_id)
        evaluate_and_route_request(db, sub2.request.request_id)
        req2 = db.get(Request, sub2.request.id)
        req2.status = WorkflowState.APPROVED.value
        db.commit()
        with pytest.raises(ExecutionError) as exc2:
            execute_request(db, sub2.request.request_id, actor_employee_id="EMP-009")
        assert exc2.value.error_code == "approval_not_granted"


def test_inactive_approver_and_missing_extraction_field_blocked(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        appr = db.scalar(select(Employee).where(Employee.employee_id == approver_id))
        appr.is_active = False
        db.commit()
        with pytest.raises(Exception):
            execute_request(db, rid, actor_employee_id=approver_id)
        assert db.scalar(select(func.count(ToolExecution.id))) == 0

        # Invoice without supplier_name fails payload validation cleanly before adapter call.
        rid_inv, inv_appr, _ = _create_approved(
            db, "EMP-001", "Pay invoice IDR 5,000,000 INV-2026-799."
        )
        with pytest.raises(ExecutionError) as exc_inv:
            execute_request(db, rid_inv, actor_employee_id=inv_appr)
        assert exc_inv.value.error_code == "incomplete_extraction_data"
        assert exc_inv.value.status_code == 422


def test_self_approval_record_tampered_into_db_blocked_at_execution(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, _, req_db_id = _create_approved(db, "EMP-001", "Give me read-only access to Salesforce.")
        req = db.get(Request, req_db_id)
        app = db.scalar(select(Approval).where(Approval.request_id == req_db_id))
        app.approver_employee_id = req.employee_id  # Tamper to simulate self-approval!
        db.commit()
        with pytest.raises(ExecutionError) as exc:
            execute_request(db, rid, actor_employee_id="EMP-001")
        assert exc.value.error_code == "self_approval_forbidden"
        assert db.scalar(select(func.count(ToolExecution.id))) == 0


def test_missing_approved_at_or_policy_version_blocked(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        app = db.scalar(select(Approval).where(Approval.request_id == req_db_id))
        app.approved_at = None
        db.commit()
        with pytest.raises(ExecutionError) as exc:
            execute_request(db, rid, actor_employee_id=approver_id)
        assert exc.value.error_code == "missing_approval_timestamp"


def test_unsupported_category_blocked_at_execution(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        req = db.get(Request, req_db_id)
        req.category = "unknown"
        db.commit()
        with pytest.raises(ExecutionError) as exc:
            execute_request(db, rid, actor_employee_id=approver_id)
        assert exc.value.error_code == "UNSUPPORTED_CATEGORY"


# --- Failure modes & bounded retry ---

@pytest.mark.parametrize(
    ("mode", "expected_code"),
    [
        (SimulatedFailureMode.CONNECTION_FAILURE, "SIMULATED_CONNECTION_FAILURE"),
        (SimulatedFailureMode.SERVICE_UNAVAILABLE, "SIMULATED_SERVICE_UNAVAILABLE"),
        (SimulatedFailureMode.EXTERNAL_REJECTION, "SIMULATED_EXTERNAL_REJECTION"),
    ],
)
def test_all_three_failure_modes_persist_failed_state_without_reference(
    exec_db,
    mode: SimulatedFailureMode,
    expected_code: str,
):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        outcome = execute_request(
            db, rid, actor_employee_id=approver_id, failure_mode=mode
        )
        assert outcome.request.status == WorkflowState.FAILED.value
        assert outcome.execution.status == ExecutionStatus.FAILED.value
        assert outcome.execution.external_reference is None
        assert outcome.execution.result["latest_error_code"] == expected_code
        assert outcome.execution.attempt_number == 1
        actions = [a.action for a in list_audit_events_for_request(db, req_db_id)]
        assert AuditAction.EXECUTION_FAILED.value in actions


def test_retry_after_failure_succeeds_retains_history_and_does_not_alter_approval(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Pay supplier PT Nusantara invoice IDR 8,500,000 INV-2026-711."
        )
        orig_approval_count = db.scalar(select(func.count(Approval.id)))
        orig_approval = db.scalar(select(Approval).where(Approval.request_id == req_db_id))
        orig_approved_at = orig_approval.approved_at

        fail1 = execute_request(
            db,
            rid,
            actor_employee_id=approver_id,
            failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE,
        )
        assert fail1.execution.status == ExecutionStatus.FAILED.value
        orig_key = fail1.execution.execution_key

        ok2 = retry_execution(
            db,
            rid,
            actor_employee_id=approver_id,
            reason="Transient ERP outage resolved.",
        )
        assert ok2.request.status == WorkflowState.COMPLETED.value
        assert ok2.execution.status == ExecutionStatus.SUCCEEDED.value
        assert ok2.execution.execution_key == orig_key
        assert ok2.execution.attempt_number == 2
        assert ok2.execution.external_reference.startswith("SIM-ERP-")

        attempts = ok2.execution.result["attempts"]
        assert len(attempts) == 2
        assert attempts[0]["status"] == "FAILED"
        assert attempts[0]["error_code"] == "SIMULATED_SERVICE_UNAVAILABLE"
        assert attempts[0]["external_reference"] is None
        assert attempts[1]["status"] == "SUCCEEDED"
        assert attempts[1]["external_reference"] == ok2.execution.external_reference

        # Approval untouched!
        assert db.scalar(select(func.count(Approval.id))) == orig_approval_count
        db.expire_all()
        assert db.get(Approval, orig_approval.id).approved_at == orig_approved_at

        actions = [a.action for a in list_audit_events_for_request(db, req_db_id)]
        assert AuditAction.EXECUTION_RETRY_REQUESTED.value in actions
        assert AuditAction.EXECUTION_RETRY_STARTED.value in actions
        assert AuditAction.EXECUTION_RETRY_SUCCEEDED.value in actions


def test_max_retry_attempts_enforced_and_completed_cannot_retry(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        execute_request(db, rid, actor_employee_id=approver_id, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
        r2 = retry_execution(db, rid, actor_employee_id=approver_id, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
        assert r2.execution.attempt_number == 2
        r3 = retry_execution(db, rid, actor_employee_id=approver_id, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
        assert r3.execution.attempt_number == 3
        assert r3.execution.status == ExecutionStatus.FAILED.value
        assert len(r3.execution.result["attempts"]) == 3

        with pytest.raises(ExecutionError) as exc:
            retry_execution(db, rid, actor_employee_id=approver_id)
        assert exc.value.error_code == "max_retries_exceeded"
        assert exc.value.status_code == 409

        # Completed request cannot be retried.
        rid_ok, ok_appr, _ = _create_approved(db, "EMP-002", "Request 2 days annual leave from 2027-01-05 to 2027-01-06.")
        execute_request(db, rid_ok, actor_employee_id=ok_appr)
        with pytest.raises(ExecutionError) as exc_done:
            retry_execution(db, rid_ok, actor_employee_id=ok_appr)
        assert exc_done.value.status_code == 409


def test_stale_running_execution_triggers_recovery_required_not_blind_reexecution(exec_db):
    _, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, req_db_id = _create_approved(
            db, "EMP-001", "Give me read-only access to Salesforce."
        )
        # Simulate process crash mid-execution: request=EXECUTING, execution=RUNNING with old started_at.
        req = db.get(Request, req_db_id)
        req.status = WorkflowState.EXECUTING.value
        stale_exec = ToolExecution(
            request_id=req_db_id,
            execution_key=f"EXEC:{rid}:provision_system_role",
            action_type="provision_system_role",
            status=ExecutionStatus.RUNNING.value,
            attempt_number=1,
            started_at=datetime.now(timezone.utc) - timedelta(minutes=15),
            result={"integration_name": "mock_iam_access", "operation": "provision_system_role", "attempts": []},
        )
        db.add(stale_exec)
        db.commit()

        with pytest.raises(ExecutionError) as exc:
            execute_request(db, rid, actor_employee_id=approver_id, stale_timeout_seconds=60)
        assert exc.value.error_code == "execution_recovery_required"
        assert exc.value.status_code == 409

        db.expire_all()
        reloaded = db.get(ToolExecution, stale_exec.id)
        assert reloaded.result["recovery_required"] is True
        assert reloaded.attempt_number == 1  # NOT blindly retried!
        actions = [a.action for a in list_audit_events_for_request(db, req_db_id)]
        assert AuditAction.EXECUTION_RECOVERY_REQUIRED.value in actions


def test_completed_execution_persists_across_restart(exec_db):
    db_file, _, SessionMaker = exec_db
    with SessionMaker() as db:
        rid, approver_id, _ = _create_approved(
            db, "EMP-003", "Request a laptop with 32 GB RAM for my software development work."
        )
        res = execute_request(db, rid, actor_employee_id=approver_id)
        expected_ref = res.execution.external_reference

    restart_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    RestartSession = sessionmaker(bind=restart_engine, class_=Session)
    try:
        with RestartSession() as db:
            req = db.scalar(select(Request).where(Request.request_id == rid))
            ex = db.scalar(select(ToolExecution).where(ToolExecution.request_id == req.id))
            assert req.status == WorkflowState.COMPLETED.value
            assert ex.status == ExecutionStatus.SUCCEEDED.value
            assert ex.external_reference == expected_ref
    finally:
        restart_engine.dispose()
