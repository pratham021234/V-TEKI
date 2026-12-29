"""Stage 7 unit tests for payload mapping, recovery edge cases, and audit completeness."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import ApprovalDecision, ExecutionStatus, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.approval import Approval
from app.models.execution import ToolExecution
from app.models.request import Request
from app.schemas.integration import SimulatedFailureMode
from app.services.approval_router import evaluate_and_route_request
from app.services.approval_service import decide_request
from app.services.audit_service import AuditAction, list_audit_events_for_request
from app.services.execution_service import (
    ExecutionError,
    build_integration_payload,
    build_logical_execution_key,
    execute_request,
    get_execution_by_id,
    get_execution_for_request_api,
    retry_execution,
)
from app.services.intake import submit_request
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def payload_db(tmp_path: Path):
    db_file = tmp_path / "stage7_payloads.db"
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


def _approve(db: Session, emp: str, text: str):
    sub = submit_request(db, employee_id=emp, request_text=text)
    rid = sub.request.request_id
    process_request(db, rid)
    routed = evaluate_and_route_request(db, rid)
    appr = routed.policy_decision["assigned_approver_id"]
    dec = decide_request(db, rid, actor_employee_id=appr, decision=ApprovalDecision.APPROVED)
    return rid, appr, dec.request


def test_logical_execution_key_is_stable_and_scoped():
    k1 = build_logical_execution_key("REQ-2026-00001", "create_payment_instruction")
    k2 = build_logical_execution_key("REQ-2026-00001", "create_payment_instruction")
    k3 = build_logical_execution_key("REQ-2026-00002", "create_payment_instruction")
    assert k1 == k2
    assert k1 != k3
    assert k1 == "EXEC:REQ-2026-00001:create_payment_instruction"


def test_payload_builder_rejects_incomplete_invoice_without_amount(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, req = _approve(db, "EMP-001", "Pay supplier PT Jaya invoice IDR 5,000,000 INV-2026-910.")
        from app.services.request_processor import get_request_extraction
        from app.models.employee import Employee

        ext = get_request_extraction(db, req.id)
        ext.amount = None
        requester = db.get(Employee, req.employee_id)
        with pytest.raises(ExecutionError) as exc:
            build_integration_payload(request=req, requester=requester, extraction=ext)
        assert exc.value.error_code == "incomplete_extraction_data"


def test_payload_builder_rejects_missing_invoice_number(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        _, _, req = _approve(db, "EMP-001", "Pay supplier PT Jaya invoice IDR 5,000,000 INV-2026-911.")
        from app.services.request_processor import get_request_extraction
        from app.models.employee import Employee

        ext = get_request_extraction(db, req.id)
        ext.invoice_number = None
        requester = db.get(Employee, req.employee_id)
        with pytest.raises(ExecutionError) as exc:
            build_integration_payload(request=req, requester=requester, extraction=ext)
        assert exc.value.error_code == "incomplete_extraction_data"


def test_payload_builder_rejects_missing_access_level(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        _, _, req = _approve(db, "EMP-001", "Grant CRM access.")
        from app.services.request_processor import get_request_extraction
        from app.models.employee import Employee

        ext = get_request_extraction(db, req.id)
        requester = db.get(Employee, req.employee_id)
        with pytest.raises(ExecutionError) as exc:
            build_integration_payload(request=req, requester=requester, extraction=ext)
        assert exc.value.error_code == "incomplete_extraction_data"


def test_payload_builder_rejects_missing_leave_end_date(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        _, _, req = _approve(db, "EMP-002", "Request 2 days of annual leave from 2027-01-05 to 2027-01-06.")
        from app.services.request_processor import get_request_extraction
        from app.models.employee import Employee

        ext = get_request_extraction(db, req.id)
        ext.leave_end_date = None
        requester = db.get(Employee, req.employee_id)
        with pytest.raises(ExecutionError) as exc:
            build_integration_payload(request=req, requester=requester, extraction=ext)
        assert exc.value.error_code == "incomplete_extraction_data"


def test_payload_builder_rejects_missing_equipment_quantity(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        _, _, req = _approve(db, "EMP-003", "Request a laptop with 32 GB RAM.")
        from app.services.request_processor import get_request_extraction
        from app.models.employee import Employee

        ext = get_request_extraction(db, req.id)
        data = dict(ext.extracted_data or {})
        data["quantity"] = None
        ext.extracted_data = data
        requester = db.get(Employee, req.employee_id)
        with pytest.raises(ExecutionError) as exc:
            build_integration_payload(request=req, requester=requester, extraction=ext)
        assert exc.value.error_code == "incomplete_extraction_data"


def test_payload_builder_rejects_unknown_category(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        _, _, req = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        from app.services.request_processor import get_request_extraction
        from app.models.employee import Employee

        ext = get_request_extraction(db, req.id)
        req.category = "payroll"
        requester = db.get(Employee, req.employee_id)
        with pytest.raises(ExecutionError) as exc:
            build_integration_payload(request=req, requester=requester, extraction=ext)
        assert exc.value.error_code == "unsupported_category"


def test_retry_failure_emits_retry_failed_audit_and_keeps_failed_state(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, req = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        execute_request(db, rid, actor_employee_id=appr, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
        r2 = retry_execution(db, rid, actor_employee_id=appr, failure_mode=SimulatedFailureMode.EXTERNAL_REJECTION)
        assert r2.request.status == WorkflowState.FAILED.value
        assert r2.execution.status == ExecutionStatus.FAILED.value
        assert r2.execution.external_reference is None
        assert r2.execution.result["latest_error_code"] == "SIMULATED_EXTERNAL_REJECTION"
        assert len(r2.execution.result["attempts"]) == 2
        actions = [a.action for a in list_audit_events_for_request(db, req.id)]
        assert AuditAction.EXECUTION_RETRY_FAILED.value in actions


def test_retry_blocked_when_request_never_executed_or_rejected(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, _ = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        with pytest.raises(ExecutionError) as exc:
            retry_execution(db, rid, actor_employee_id=appr)
        assert exc.value.status_code == 409


def test_retry_blocked_when_recovery_required(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, req = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        out = execute_request(db, rid, actor_employee_id=appr, failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)
        meta = dict(out.execution.result or {})
        meta["recovery_required"] = True
        out.execution.result = meta
        db.commit()
        with pytest.raises(ExecutionError) as exc:
            retry_execution(db, rid, actor_employee_id=appr)
        assert exc.value.error_code == "execution_recovery_required"


def test_execution_read_scoped_to_requester_and_assigned_approver(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, _ = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        out = execute_request(db, rid, actor_employee_id=appr)
        assert get_execution_by_id(db, out.execution.id, actor_employee_id="EMP-001").execution.id == out.execution.id
        assert get_execution_for_request_api(db, rid, actor_employee_id=appr).execution.id == out.execution.id
        with pytest.raises(ExecutionError) as exc1:
            get_execution_by_id(db, out.execution.id, actor_employee_id="EMP-004")
        assert exc1.value.status_code == 403
        with pytest.raises(ExecutionError) as exc2:
            get_execution_for_request_api(db, rid, actor_employee_id="EMP-010")
        assert exc2.value.status_code == 403


def test_missing_execution_returns_404(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, _ = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        with pytest.raises(ExecutionError) as exc1:
            get_execution_for_request_api(db, rid, actor_employee_id=appr)
        assert exc1.value.status_code == 404
        with pytest.raises(ExecutionError) as exc2:
            get_execution_by_id(db, "00000000-0000-0000-0000-000000000000", actor_employee_id=appr)
        assert exc2.value.status_code == 404


def test_execute_and_retry_do_not_create_duplicate_approvals(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, req = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        execute_request(db, rid, actor_employee_id=appr, failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)
        retry_execution(db, rid, actor_employee_id=appr)
        assert db.scalar(select(func.count(Approval.id)).where(Approval.request_id == req.id)) == 1


def test_unapproved_retry_by_requester_is_audited_as_denied(payload_db):
    _, SessionMaker = payload_db
    with SessionMaker() as db:
        rid, appr, req = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        execute_request(db, rid, actor_employee_id=appr, failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)
        with pytest.raises(ExecutionError) as exc:
            retry_execution(db, rid, actor_employee_id="EMP-001")
        assert exc.value.status_code == 403
        actions = [a.action for a in list_audit_events_for_request(db, req.id)]
        assert AuditAction.EXECUTION_AUTHORIZATION_DENIED.value in actions


def test_approval_with_missing_policy_version_cannot_execute(payload_db):
    from sqlalchemy.exc import IntegrityError

    _, SessionMaker = payload_db
    with SessionMaker() as db:
        _, _, req = _approve(db, "EMP-001", "Give me read-only access to Salesforce.")
        app = db.scalar(select(Approval).where(Approval.request_id == req.id))
        app.approval_policy_version = "   "
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()
