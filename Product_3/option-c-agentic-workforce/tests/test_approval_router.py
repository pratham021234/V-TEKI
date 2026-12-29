"""Stage 4 tests for deterministic approver routing, eligibility, self-approval, and persistence."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import ApprovalDecision, EmployeeRole, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.approval import Approval
from app.models.audit import AuditLog
from app.models.employee import Employee
from app.models.request import Request
from app.services.approval_router import (
    InvalidRoutingStateError,
    evaluate_and_route_request,
    select_eligible_approver,
)
from app.services.audit_service import AuditAction, list_audit_events_for_request
from app.services.intake import submit_request
from app.services.policy_engine import PolicyDecisionStatus
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def router_db(tmp_path: Path):
    db_file = tmp_path / "stage4_router.db"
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


def _submit_and_classify(db: Session, employee_id: str, text: str) -> str:
    intake = submit_request(db, employee_id=employee_id, request_text=text)
    process_request(db, intake.request.request_id)
    return intake.request.request_id


def test_manager_inactive_and_missing_manager_handled_safely(router_db):
    _, _, SessionMaker = router_db
    with SessionMaker() as db:
        # Employee with NO manager assigned.
        orphan = Employee(
            employee_id="EMP-NOMGR",
            full_name="No Manager Staff",
            email="nomgr@workflowguard.example",
            role=EmployeeRole.STAFF.value,
            department="Operations",
            manager_id=None,
            is_active=True,
        )
        # Inactive manager + direct report.
        dead_mgr = Employee(
            employee_id="EMP-MGR-OFF",
            full_name="Inactive Manager",
            email="mgroff@workflowguard.example",
            role=EmployeeRole.MANAGER.value,
            department="Operations",
            manager_id=None,
            is_active=False,
        )
        db.add_all([orphan, dead_mgr])
        db.flush()
        report_to_inactive = Employee(
            employee_id="EMP-REPORT",
            full_name="Report Staff",
            email="report@workflowguard.example",
            role=EmployeeRole.STAFF.value,
            department="Operations",
            manager_id=dead_mgr.id,
            is_active=True,
        )
        db.add(report_to_inactive)
        db.commit()

        # Missing direct manager -> blocked safely, no Approval row, NEEDS_INFO.
        rid1 = _submit_and_classify(db, "EMP-NOMGR", "Request a laptop with 32 GB RAM.")
        res1 = evaluate_and_route_request(db, rid1)
        assert res1.request.status == WorkflowState.NEEDS_INFO.value
        assert res1.approval is None
        assert res1.policy_decision["decision"] == PolicyDecisionStatus.NO_ELIGIBLE_APPROVER.value
        assert res1.policy_decision["assigned_approver_id"] is None

        # Inactive manager -> blocked safely.
        rid2 = _submit_and_classify(db, "EMP-REPORT", "Pay supplier invoice IDR 5,000,000 INV-2026-501.")
        res2 = evaluate_and_route_request(db, rid2)
        assert res2.request.status == WorkflowState.NEEDS_INFO.value
        assert res2.approval is None
        assert res2.policy_decision["decision"] == PolicyDecisionStatus.NO_ELIGIBLE_APPROVER.value
        actions = [a.action for a in list_audit_events_for_request(db, res2.request.id)]
        assert AuditAction.APPROVER_ROUTING_FAILED.value in actions


def test_self_approval_forbidden_for_manager_finance_and_it_admin(router_db):
    _, _, SessionMaker = router_db
    with SessionMaker() as db:
        # Finance Approver EMP-007 submits > 10M invoice -> MUST route to EMP-008, never self!
        rid_fin = _submit_and_classify(db, "EMP-007", "Pay supplier invoice IDR 15,000,000 INV-2026-601.")
        res_fin = evaluate_and_route_request(db, rid_fin)
        assert res_fin.request.status == WorkflowState.PENDING_APPROVAL.value
        assert res_fin.policy_decision["assigned_approver_id"] == "EMP-008"
        assert res_fin.policy_decision["assigned_approver_id"] != "EMP-007"

        # IT Admin EMP-009 submits access request -> MUST route to EMP-010, never self!
        rid_it = _submit_and_classify(db, "EMP-009", "Grant read-only access to Salesforce.")
        res_it = evaluate_and_route_request(db, rid_it)
        assert res_it.request.status == WorkflowState.PENDING_APPROVAL.value
        assert res_it.policy_decision["assigned_approver_id"] == "EMP-010"
        assert res_it.policy_decision["assigned_approver_id"] != "EMP-009"

        # Manager EMP-005 submitting a manager-tier request cannot be assigned to self.
        emp5 = db.scalar(select(Employee).where(Employee.employee_id == "EMP-005"))
        sel_mgr = select_eligible_approver(db, requester=emp5, required_role="manager")
        assert sel_mgr.assigned is False
        assert sel_mgr.approver is None


def test_inactive_pool_approvers_and_no_eligible_approver(router_db):
    _, _, SessionMaker = router_db
    with SessionMaker() as db:
        # Deactivate one finance approver (EMP-007) -> must select EMP-008.
        emp7 = db.scalar(select(Employee).where(Employee.employee_id == "EMP-007"))
        emp7.is_active = False
        db.commit()

        rid1 = _submit_and_classify(db, "EMP-001", "Pay supplier invoice IDR 12.500.000 INV-2026-701.")
        res1 = evaluate_and_route_request(db, rid1)
        assert res1.request.status == WorkflowState.PENDING_APPROVAL.value
        assert res1.policy_decision["assigned_approver_id"] == "EMP-008"

        # Deactivate remaining finance approver (EMP-008) -> NO_ELIGIBLE_APPROVER (never manager fallback!).
        emp8 = db.scalar(select(Employee).where(Employee.employee_id == "EMP-008"))
        emp8.is_active = False
        db.commit()

        rid2 = _submit_and_classify(db, "EMP-001", "Pay supplier invoice IDR 12.500.000 INV-2026-702.")
        res2 = evaluate_and_route_request(db, rid2)
        assert res2.request.status == WorkflowState.NEEDS_INFO.value
        assert res2.approval is None
        assert res2.policy_decision["decision"] == PolicyDecisionStatus.NO_ELIGIBLE_APPROVER.value
        assert res2.policy_decision["required_approver_role"] == "finance_approver"

        # Deactivate both IT Admins -> NO_ELIGIBLE_APPROVER.
        for code in ("EMP-009", "EMP-010"):
            emp = db.scalar(select(Employee).where(Employee.employee_id == code))
            emp.is_active = False
        db.commit()

        rid3 = _submit_and_classify(db, "EMP-001", "Grant CRM access.")
        res3 = evaluate_and_route_request(db, rid3)
        assert res3.request.status == WorkflowState.NEEDS_INFO.value
        assert res3.approval is None
        assert res3.policy_decision["decision"] == PolicyDecisionStatus.NO_ELIGIBLE_APPROVER.value


def test_least_pending_load_balances_finance_and_it_admin_deterministically(router_db):
    _, _, SessionMaker = router_db
    with SessionMaker() as db:
        # Finance: 0/0 -> EMP-007 (tie-breaker employee_id ASC), next -> EMP-008 (load 0 vs 1), next -> EMP-007.
        r1 = evaluate_and_route_request(db, _submit_and_classify(db, "EMP-001", "Pay invoice IDR 15,000,000 INV-2026-801."))
        r2 = evaluate_and_route_request(db, _submit_and_classify(db, "EMP-001", "Pay invoice IDR 15,000,000 INV-2026-802."))
        r3 = evaluate_and_route_request(db, _submit_and_classify(db, "EMP-001", "Pay invoice IDR 15,000,000 INV-2026-803."))
        assert r1.policy_decision["assigned_approver_id"] == "EMP-007"
        assert r2.policy_decision["assigned_approver_id"] == "EMP-008"
        assert r3.policy_decision["assigned_approver_id"] == "EMP-007"

        # IT Admin: EMP-009 -> EMP-010 -> EMP-009.
        it1 = evaluate_and_route_request(db, _submit_and_classify(db, "EMP-001", "Grant Salesforce read-only access."))
        it2 = evaluate_and_route_request(db, _submit_and_classify(db, "EMP-001", "Grant CRM access."))
        it3 = evaluate_and_route_request(db, _submit_and_classify(db, "EMP-001", "Grant production database access."))
        assert it1.policy_decision["assigned_approver_id"] == "EMP-009"
        assert it2.policy_decision["assigned_approver_id"] == "EMP-010"
        assert it3.policy_decision["assigned_approver_id"] == "EMP-009"


def test_idempotency_protected_states_audit_and_restart_persistence(router_db):
    db_file, _, SessionMaker = router_db
    with SessionMaker() as db:
        rid = _submit_and_classify(db, "EMP-001", "Pay supplier invoice IDR 8,500,000 INV-2026-901.")
        first = evaluate_and_route_request(db, rid)
        assert first.request.status == WorkflowState.PENDING_APPROVAL.value
        assert first.approval is not None
        assert first.approval.decision == ApprovalDecision.PENDING.value
        assert first.approval.approved_at is None
        assert first.approval.approval_policy_version == "1.0.0"

        audit_count_after_first = db.scalar(select(func.count(AuditLog.id)))

        # Repeated evaluation is idempotent: no duplicate Approval rows, no extra audit events.
        repeat = evaluate_and_route_request(db, rid)
        assert repeat.already_routed is True
        assert repeat.approval.id == first.approval.id
        assert db.scalar(select(func.count(Approval.id))) == 1
        assert db.scalar(select(func.count(AuditLog.id))) == audit_count_after_first

        # Verify expected audit sequence contains no approval decision claims.
        actions = [a.action for a in list_audit_events_for_request(db, first.request.id)]
        assert AuditAction.POLICY_EVALUATION_STARTED.value in actions
        assert AuditAction.POLICY_RULE_MATCHED.value in actions
        assert AuditAction.APPROVER_ROUTING_STARTED.value in actions
        assert AuditAction.APPROVER_ASSIGNED.value in actions
        assert AuditAction.POLICY_EVALUATION_COMPLETED.value in actions
        assert "APPROVED" not in actions

        # Simulate a completed/approved request -> cannot overwrite via evaluate_and_route_request.
        req_obj = db.get(Request, first.request.id)
        req_obj.status = WorkflowState.APPROVED.value
        db.commit()
        with pytest.raises(InvalidRoutingStateError):
            evaluate_and_route_request(db, rid, reevaluate=True)

    # Fresh engine simulating restart -> pending Approval row and policy decision persist.
    restart_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    RestartSession = sessionmaker(bind=restart_engine, class_=Session)
    try:
        with RestartSession() as db:
            approval = db.scalar(select(Approval))
            assert approval is not None
            assert approval.decision == ApprovalDecision.PENDING.value
            assert approval.approval_policy_version == "1.0.0"
            assert approval.approved_at is None
    finally:
        restart_engine.dispose()
