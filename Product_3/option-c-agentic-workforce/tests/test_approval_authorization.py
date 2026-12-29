"""Stage 5 tests for strict assigned-approver authorization and state guards."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.security import InactiveEmployeeError, UnknownEmployeeError
from app.core.states import ApprovalDecision, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.approval import Approval
from app.models.employee import Employee
from app.models.request import Request
from app.services.approval_router import evaluate_and_route_request
from app.services.approval_service import ApprovalError, decide_request
from app.services.audit_service import AuditAction, list_audit_events_for_request
from app.services.intake import submit_request
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def auth_db(tmp_path: Path):
    db_file = tmp_path / "stage5_auth.db"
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


def _route(db: Session, emp: str, text: str):
    intake = submit_request(db, employee_id=emp, request_text=text)
    process_request(db, intake.request.request_id)
    return evaluate_and_route_request(db, intake.request.request_id)


def test_unassigned_manager_finance_and_it_admin_cannot_decide(auth_db):
    _, SessionMaker = auth_db
    with SessionMaker() as db:
        # Manager EMP-005 assigned -> EMP-006 (also manager) CANNOT approve or reject.
        mgr_req = _route(db, "EMP-001", "Pay supplier invoice IDR 7,000,000 INV-2026-601.")
        assert mgr_req.policy_decision["assigned_approver_id"] == "EMP-005"

        with pytest.raises(ApprovalError) as exc1:
            decide_request(db, mgr_req.request.request_id, actor_employee_id="EMP-006", decision=ApprovalDecision.APPROVED)
        assert exc1.value.status_code == 403
        with pytest.raises(ApprovalError) as exc2:
            decide_request(db, mgr_req.request.request_id, actor_employee_id="EMP-006", decision=ApprovalDecision.REJECTED, comment="Not mine")
        assert exc2.value.status_code == 403

        # Finance EMP-007 assigned -> EMP-008 CANNOT decide.
        fin_req = _route(db, "EMP-001", "Pay supplier invoice IDR 12,500,000 INV-2026-602.")
        assert fin_req.policy_decision["assigned_approver_id"] == "EMP-007"
        with pytest.raises(ApprovalError) as exc3:
            decide_request(db, fin_req.request.request_id, actor_employee_id="EMP-008", decision=ApprovalDecision.APPROVED)
        assert exc3.value.status_code == 403

        # IT Admin EMP-009 assigned -> EMP-010 CANNOT decide.
        it_req = _route(db, "EMP-001", "Grant read-only access to Salesforce.")
        assert it_req.policy_decision["assigned_approver_id"] == "EMP-009"
        with pytest.raises(ApprovalError) as exc4:
            decide_request(db, it_req.request.request_id, actor_employee_id="EMP-010", decision=ApprovalDecision.APPROVED)
        assert exc4.value.status_code == 403

        # All three remain untouched in PENDING_APPROVAL with denial audits.
        for routed in (mgr_req, fin_req, it_req):
            db.expire_all()
            req = db.get(Request, routed.request.id)
            app = db.get(Approval, routed.approval.id)
            assert req.status == WorkflowState.PENDING_APPROVAL.value
            assert app.decision == ApprovalDecision.PENDING.value
            actions = [a.action for a in list_audit_events_for_request(db, req.id)]
            assert AuditAction.HUMAN_APPROVAL_DENIED.value in actions


def test_requester_cannot_self_approve_or_self_reject(auth_db):
    _, SessionMaker = auth_db
    with SessionMaker() as db:
        routed = _route(db, "EMP-001", "Pay supplier invoice IDR 5,000,000 INV-2026-603.")
        with pytest.raises(ApprovalError) as e_app:
            decide_request(db, routed.request.request_id, actor_employee_id="EMP-001", decision=ApprovalDecision.APPROVED)
        assert e_app.value.status_code == 403
        assert e_app.value.error_code == "self_approval_forbidden"

        with pytest.raises(ApprovalError) as e_rej:
            decide_request(db, routed.request.request_id, actor_employee_id="EMP-001", decision=ApprovalDecision.REJECTED, comment="Self reject")
        assert e_rej.value.status_code == 403
        assert e_rej.value.error_code == "self_approval_forbidden"


def test_inactive_and_unknown_employee_cannot_decide(auth_db):
    _, SessionMaker = auth_db
    with SessionMaker() as db:
        routed = _route(db, "EMP-001", "Pay supplier invoice IDR 5,000,000 INV-2026-604.")
        with pytest.raises(UnknownEmployeeError):
            decide_request(db, routed.request.request_id, actor_employee_id="EMP-999", decision=ApprovalDecision.APPROVED)

        emp5 = db.scalar(select(Employee).where(Employee.employee_id == "EMP-005"))
        emp5.is_active = False
        db.commit()
        with pytest.raises(InactiveEmployeeError):
            decide_request(db, routed.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.APPROVED)


def test_invalid_states_and_repeated_opposite_decisions_blocked(auth_db):
    _, SessionMaker = auth_db
    with SessionMaker() as db:
        # SUBMITTED request cannot be decided.
        sub = submit_request(db, employee_id="EMP-001", request_text="Pay invoice IDR 5,000,000 INV-2026-605.")
        with pytest.raises(ApprovalError) as e_sub:
            decide_request(db, sub.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.APPROVED)
        assert e_sub.value.status_code == 409

        # NEEDS_INFO request cannot be approved or rejected.
        ni = submit_request(db, employee_id="EMP-001", request_text="Pay invoice immediately.")
        process_request(db, ni.request.request_id)
        with pytest.raises(ApprovalError) as e_ni_a:
            decide_request(db, ni.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.APPROVED)
        assert e_ni_a.value.status_code == 409
        with pytest.raises(ApprovalError) as e_ni_r:
            decide_request(db, ni.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.REJECTED, comment="Rejecting needs info")
        assert e_ni_r.value.status_code == 409

        # Approve -> repeat approve and opposite reject both return 409, original data untouched.
        routed = _route(db, "EMP-001", "Pay supplier invoice IDR 5,000,000 INV-2026-606.")
        ok = decide_request(db, routed.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.APPROVED, comment="Original OK")
        orig_ts = ok.approval.approved_at

        with pytest.raises(ApprovalError) as e_rep:
            decide_request(db, routed.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.APPROVED, comment="Second try")
        assert e_rep.value.status_code == 409

        with pytest.raises(ApprovalError) as e_opp:
            decide_request(db, routed.request.request_id, actor_employee_id="EMP-005", decision=ApprovalDecision.REJECTED, comment="Try reverse")
        assert e_opp.value.status_code == 409

        db.expire_all()
        app = db.get(Approval, ok.approval.id)
        assert app.decision == ApprovalDecision.APPROVED.value
        assert app.comment == "Original OK"
        assert app.approved_at == orig_ts
