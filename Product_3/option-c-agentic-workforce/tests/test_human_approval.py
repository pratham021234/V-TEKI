"""Stage 5 tests for human approval, rejection, concurrency, audit, and persistence."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import ApprovalDecision, WorkflowState
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.approval import Approval
from app.models.request import Request
from app.services.approval_router import evaluate_and_route_request
from app.services.approval_service import ApprovalError, decide_request
from app.services.audit_service import AuditAction, list_audit_events_for_request
from app.services.intake import submit_request
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def stage5_db(tmp_path: Path):
    db_file = tmp_path / "stage5_human.db"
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


def _route_request(db: Session, employee_id: str, text: str):
    intake = submit_request(db, employee_id=employee_id, request_text=text)
    process_request(db, intake.request.request_id)
    routed = evaluate_and_route_request(db, intake.request.request_id)
    assert routed.request.status == WorkflowState.PENDING_APPROVAL.value
    return routed


def test_assigned_approvers_can_approve_all_four_categories(stage5_db):
    _, _, SessionMaker = stage5_db
    with SessionMaker() as db:
        cases = [
            ("EMP-001", "Pay supplier invoice IDR 8,500,000 INV-2026-501.", "EMP-005"),
            ("EMP-001", "Pay supplier invoice IDR 15,000,000 INV-2026-502.", "EMP-007"),
            ("EMP-001", "Grant read-only access to Salesforce.", "EMP-009"),
            ("EMP-002", "Request 2 days annual leave from 2027-01-05 to 2027-01-06.", "EMP-006"),
            ("EMP-003", "Request a laptop with 32 GB RAM.", "EMP-005"),
        ]
        for requester, text, expected_approver in cases:
            routed = _route_request(db, requester, text)
            assert routed.policy_decision["assigned_approver_id"] == expected_approver
            decided = decide_request(
                db,
                routed.request.request_id,
                actor_employee_id=expected_approver,
                decision=ApprovalDecision.APPROVED,
                comment="Verified and approved.",
            )
            assert decided.request.status == WorkflowState.APPROVED.value
            assert decided.approval.decision == ApprovalDecision.APPROVED.value
            assert decided.approval.comment == "Verified and approved."
            assert decided.approval.approved_at is not None

            actions = [a.action for a in list_audit_events_for_request(db, decided.request.id)]
            assert AuditAction.HUMAN_APPROVAL_STARTED.value in actions
            assert AuditAction.REQUEST_APPROVED.value in actions


def test_assigned_manager_rejection_persists_reason_and_null_approved_at(stage5_db):
    _, _, SessionMaker = stage5_db
    with SessionMaker() as db:
        routed = _route_request(db, "EMP-001", "Pay supplier invoice IDR 4,000,000 INV-2026-503.")
        rejected = decide_request(
            db,
            routed.request.request_id,
            actor_employee_id="EMP-005",
            decision=ApprovalDecision.REJECTED,
            comment="Missing vendor invoice attachment.",
        )
        assert rejected.request.status == WorkflowState.REJECTED.value
        assert rejected.approval.decision == ApprovalDecision.REJECTED.value
        assert rejected.approval.comment == "Missing vendor invoice attachment."
        assert rejected.approval.approved_at is None
        assert rejected.decided_at is not None

        actions = [a.action for a in list_audit_events_for_request(db, rejected.request.id)]
        assert AuditAction.REQUEST_REJECTED.value in actions
        assert AuditAction.REQUEST_APPROVED.value not in actions


def test_concurrent_conflicting_decisions_cannot_both_succeed(stage5_db):
    _, _, SessionMaker = stage5_db
    with SessionMaker() as db:
        routed = _route_request(db, "EMP-001", "Pay supplier invoice IDR 6,000,000 INV-2026-504.")
        rid = routed.request.request_id
        assigned = routed.policy_decision["assigned_approver_id"]

    def _worker(decision: ApprovalDecision) -> str:
        with SessionMaker() as session:
            try:
                decide_request(
                    session,
                    rid,
                    actor_employee_id=assigned,
                    decision=decision,
                    comment=f"Concurrent {decision.value} attempt.",
                )
                return f"OK:{decision.value}"
            except ApprovalError as exc:
                return f"ERR:{exc.status_code}:{exc.error_code}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(_worker, [ApprovalDecision.APPROVED, ApprovalDecision.REJECTED])
        )

    ok_results = [r for r in results if r.startswith("OK:")]
    err_results = [r for r in results if r.startswith("ERR:409:")]
    assert len(ok_results) == 1, f"Expected exactly 1 winner, got {results}"
    assert len(err_results) == 1, f"Expected exactly 1 conflict, got {results}"

    with SessionMaker() as db:
        req = db.scalar(select(Request).where(Request.request_id == rid))
        app = db.scalar(select(Approval).where(Approval.request_id == req.id))
        if ok_results[0] == "OK:approved":
            assert req.status == WorkflowState.APPROVED.value
            assert app.decision == ApprovalDecision.APPROVED.value
        else:
            assert req.status == WorkflowState.REJECTED.value
            assert app.decision == ApprovalDecision.REJECTED.value
            assert app.approved_at is None


def test_decision_survives_application_restart(stage5_db):
    db_file, _, SessionMaker = stage5_db
    with SessionMaker() as db:
        routed = _route_request(db, "EMP-001", "Pay supplier invoice IDR 5,500,000 INV-2026-505.")
        decide_request(
            db,
            routed.request.request_id,
            actor_employee_id="EMP-005",
            decision=ApprovalDecision.APPROVED,
            comment="Persisted approval check.",
        )

    restart_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    RestartSession = sessionmaker(bind=restart_engine, class_=Session)
    try:
        with RestartSession() as db:
            req = db.scalar(select(Request).where(Request.request_id == routed.request.request_id))
            app = db.scalar(select(Approval).where(Approval.request_id == req.id))
            assert req.status == WorkflowState.APPROVED.value
            assert app.decision == ApprovalDecision.APPROVED.value
            assert app.comment == "Persisted approval check."
            assert app.approved_at is not None
    finally:
        restart_engine.dispose()
