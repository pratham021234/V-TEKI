"""Stage 1 verification tests: schema, constraints, security, seeding, and health."""

from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.core.config import get_settings, load_approval_policy
from app.core.security import (
    InactiveEmployeeError,
    MissingIdentityError,
    SelfApprovalError,
    UnauthorizedRoleError,
    UnknownEmployeeError,
    authorize_approver,
    ensure_not_self_approval,
    get_current_employee_dev,
    has_required_role,
    require_active_employee,
    require_role,
    resolve_employee,
)
from app.core.states import (
    APPROVER_ROLES,
    EMPLOYEE_ROLES,
    EXECUTION_STATUSES,
    WORKFLOW_STATES,
    ApprovalDecision,
    ApproverRole,
    EmployeeRole,
    ExecutionStatus,
    RequestCategory,
    WorkflowState,
    validate_state_transition,
)
from app.database.connection import create_database_engine
from app.database.init_db import EXPECTED_TABLES, init_database
from app.models import (
    Approval,
    AuditLog,
    Employee,
    IdempotencyRecord,
    Request,
    RequestExtraction,
    ToolExecution,
)
from scripts.seed_employees import SYNTHETIC_EMPLOYEES, seed_employees


@pytest.fixture()
def temp_db(tmp_path: Path):
    """Provide an isolated persistent SQLite test DB with FK enforcement enabled."""
    db_file = tmp_path / "test_workflowguard.db"
    test_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(test_engine)
    TestingSession = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    try:
        yield test_engine, TestingSession
    finally:
        test_engine.dispose()


def _create_sample_request(db: Session, employee: Employee, suffix: str = "001") -> Request:
    req = Request(
        request_id=f"REQ-{suffix}",
        employee_id=employee.id,
        original_text=f"Please pay supplier invoice INV-2026-{suffix} IDR 5,000,000.",
        category=RequestCategory.INVOICE.value,
        status=WorkflowState.SUBMITTED.value,
        idempotency_key=f"idem-{suffix}",
        content_hash=f"{suffix:0<64}"[:64],
        required_approver_role=ApproverRole.MANAGER.value,
    )
    db.add(req)
    db.commit()
    return req


def test_init_database_creates_all_seven_tables_and_is_repeatable(temp_db):
    test_engine, _ = temp_db
    init_database(test_engine)  # Second call must be safe and idempotent.
    inspector = inspect(test_engine)
    tables = set(inspector.get_table_names())
    assert set(EXPECTED_TABLES).issubset(tables)
    assert len(EXPECTED_TABLES) == 7

    with test_engine.connect() as conn:
        fk_enabled = conn.execute(text("PRAGMA foreign_keys;")).scalar_one()
    assert fk_enabled == 1


def test_foreign_key_constraints_exist_on_expected_tables(temp_db):
    test_engine, _ = temp_db
    inspector = inspect(test_engine)

    expected_fks = {
        "employees": {("manager_id", "employees")},
        "requests": {("employee_id", "employees")},
        "request_extractions": {("request_id", "requests")},
        "approvals": {("request_id", "requests"), ("approver_employee_id", "employees")},
        "tool_executions": {("request_id", "requests")},
        "audit_logs": {("request_id", "requests")},
        "idempotency_records": {("request_id", "requests")},
    }

    for table_name, required_pairs in expected_fks.items():
        actual_pairs = {
            (fk["constrained_columns"][0], fk["referred_table"])
            for fk in inspector.get_foreign_keys(table_name)
        }
        assert required_pairs.issubset(actual_pairs), (
            f"Missing expected FK(s) on {table_name}: {required_pairs - actual_pairs}"
        )


def test_seed_employees_is_idempotent_and_links_valid_managers(temp_db):
    _, SessionMaker = temp_db
    with SessionMaker() as db:
        first = seed_employees(db)
        assert first["inserted"] == len(SYNTHETIC_EMPLOYEES)
        assert first["inserted"] >= 8
        assert first["existing"] == 0
        assert first["total"] == len(SYNTHETIC_EMPLOYEES)

        second = seed_employees(db)
        assert second["inserted"] == 0
        assert second["existing"] == len(SYNTHETIC_EMPLOYEES)
        assert second["manager_links_updated"] == 0
        assert second["total"] == len(SYNTHETIC_EMPLOYEES)

        employees = db.scalars(select(Employee)).all()
        by_id = {emp.id: emp for emp in employees}
        roles = [emp.role for emp in employees]
        assert roles.count(EmployeeRole.STAFF.value) >= 2
        assert roles.count(EmployeeRole.MANAGER.value) >= 2
        assert roles.count(EmployeeRole.FINANCE_APPROVER.value) >= 1
        assert roles.count(EmployeeRole.IT_ADMIN.value) >= 1

        for emp in employees:
            if emp.manager_id is not None:
                assert emp.manager_id in by_id
                assert emp.manager_id != emp.id


def test_database_rejects_invalid_workflow_status_and_invalid_role(temp_db):
    _, SessionMaker = temp_db
    with SessionMaker() as db:
        bad_emp = Employee(
            employee_id="EMP-BAD",
            full_name="Invalid Role User",
            email="bad.role@workflowguard.example",
            role="super_ceo",
            department="Unknown",
        )
        db.add(bad_emp)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        seed_employees(db)
        staff = resolve_employee(db, "EMP-001")
        bad_req = Request(
            request_id="REQ-BAD",
            employee_id=staff.id,
            original_text="Pay invoice",
            status="AUTO_APPROVED_BY_AI",
            idempotency_key="idem-bad-status",
            content_hash="a" * 64,
        )
        db.add(bad_req)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_database_enforces_foreign_keys_and_unique_constraints(temp_db):
    _, SessionMaker = temp_db
    with SessionMaker() as db:
        orphan_req = Request(
            request_id="REQ-ORPHAN",
            employee_id="00000000-0000-0000-0000-000000000000",
            original_text="Orphan request",
            status=WorkflowState.SUBMITTED.value,
            idempotency_key="idem-orphan",
            content_hash="b" * 64,
        )
        db.add(orphan_req)
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        seed_employees(db)
        staff = resolve_employee(db, "EMP-001")
        req = _create_sample_request(db, staff, "101")

        # Duplicate idempotency_key on idempotency_records must fail at DB layer.
        db.add(
            IdempotencyRecord(
                idempotency_key="dup-key-1",
                request_id=req.id,
                content_hash="c" * 64,
                response_data={"request_id": req.request_id},
            )
        )
        db.commit()
        db.add(
            IdempotencyRecord(
                idempotency_key="dup-key-1",
                request_id=req.id,
                content_hash="c" * 64,
                response_data={"request_id": req.request_id},
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()

        # Duplicate execution_key on tool_executions must fail at DB layer.
        db.add(
            ToolExecution(
                request_id=req.id,
                execution_key="REQ-101:erp_payment",
                action_type="erp_payment",
                status=ExecutionStatus.PENDING.value,
                attempt_number=1,
            )
        )
        db.commit()
        db.add(
            ToolExecution(
                request_id=req.id,
                execution_key="REQ-101:erp_payment",
                action_type="erp_payment",
                status=ExecutionStatus.PENDING.value,
                attempt_number=2,
            )
        )
        with pytest.raises(IntegrityError):
            db.commit()
        db.rollback()


def test_models_persist_all_domains_and_protect_audit_and_original_text(temp_db):
    _, SessionMaker = temp_db
    with SessionMaker() as db:
        seed_employees(db)
        staff = resolve_employee(db, "EMP-001")
        manager = resolve_employee(db, "EMP-005")
        req = _create_sample_request(db, staff, "202")

        extraction = RequestExtraction(
            request_id=req.id,
            category=RequestCategory.INVOICE.value,
            amount=Decimal("5000000.00"),
            currency="IDR",
            invoice_number="INV-2026-202",
            leave_start_date=date(2026, 12, 29),
            leave_end_date=date(2026, 12, 31),
            leave_duration=3,
            confidence=0.95,
            requires_review=False,
            missing_fields=[],
            extracted_data={"raw_amount": "IDR 5,000,000"},
        )
        approval = Approval(
            request_id=req.id,
            approver_employee_id=manager.id,
            required_role=ApproverRole.MANAGER.value,
            decision=ApprovalDecision.APPROVED.value,
            comment="Synthetic test record.",
            approval_policy_version="1.0.0",
            approved_at=datetime.now(timezone.utc),
        )
        audit = AuditLog(
            event_id="AUD-TEST-001",
            request_id=req.id,
            actor_id=manager.employee_id,
            action="APPROVED",
            previous_status=WorkflowState.PENDING_APPROVAL.value,
            new_status=WorkflowState.APPROVED.value,
            details={"note": "append-only test"},
        )
        db.add_all([extraction, approval, audit])
        db.commit()

        # Original text cannot be mutated after persistence.
        req.original_text = "Tampered request text."
        with pytest.raises(ValueError, match="permanently preserved"):
            db.flush()
        db.rollback()

        # AuditLog cannot be updated or deleted via ORM.
        persisted_audit = db.scalar(select(AuditLog).where(AuditLog.event_id == "AUD-TEST-001"))
        assert persisted_audit is not None
        persisted_audit.action = "TAMPERED"
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()

        persisted_audit = db.scalar(select(AuditLog).where(AuditLog.event_id == "AUD-TEST-001"))
        db.delete(persisted_audit)
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()


def test_workflow_states_and_policy_yaml_configuration():
    assert set(WORKFLOW_STATES) == {
        "SUBMITTED",
        "VALIDATING",
        "NEEDS_INFO",
        "PENDING_APPROVAL",
        "REJECTED",
        "APPROVED",
        "EXECUTING",
        "COMPLETED",
        "FAILED",
        "CANCELLED",
    }
    assert set(EXECUTION_STATUSES) == {"PENDING", "RUNNING", "SUCCEEDED", "FAILED"}
    assert set(EMPLOYEE_ROLES) == {"staff", "manager", "finance_approver", "it_admin"}
    assert ApproverRole.MANUAL_REVIEW.value in APPROVER_ROLES

    assert validate_state_transition(WorkflowState.SUBMITTED, WorkflowState.VALIDATING)
    assert not validate_state_transition(WorkflowState.SUBMITTED, WorkflowState.COMPLETED)
    assert not validate_state_transition(WorkflowState.SUBMITTED, "ARBITRARY_STATE")

    policy = load_approval_policy()
    assert policy["policy_version"] == "1.0.0"
    assert policy["rules"]["invoice"]["manager_approval"]["max_amount"] == 10000000
    assert policy["rules"]["invoice"]["manager_approval"]["inclusive"] is True
    assert policy["rules"]["invoice"]["finance_approval"]["above_amount"] == 10000000
    assert policy["rules"]["system_access"]["approver_role"] == "it_admin"
    assert policy["rules"]["leave"]["approver_role"] == "manager"
    assert policy["rules"]["equipment"]["approver_role"] == "manager"
    assert policy["security"]["self_approval_allowed"] is False
    assert policy["security"]["consequential_actions_require_approval"] is True
    assert policy["security"]["request_text_can_override_policy"] is False
    assert policy["security"]["incomplete_or_ambiguous_requires_review"] is True


def test_security_helpers_enforce_identity_active_role_and_no_self_approval(temp_db):
    _, SessionMaker = temp_db
    with SessionMaker() as db:
        seed_employees(db)
        staff = resolve_employee(db, "EMP-001")
        manager = resolve_employee(db, "EMP-005")
        finance = resolve_employee(db, "EMP-007")
        it_admin = resolve_employee(db, "EMP-009")

        # Mark one staff account inactive for testing.
        inactive = Employee(
            employee_id="EMP-INACTIVE",
            full_name="Inactive Tester",
            email="inactive.tester@workflowguard.example",
            role=EmployeeRole.MANAGER.value,
            department="Operations",
            is_active=False,
        )
        db.add(inactive)
        db.commit()

        with pytest.raises(MissingIdentityError):
            require_active_employee(db, "   ")
        with pytest.raises(UnknownEmployeeError):
            require_active_employee(db, "EMP-999")
        with pytest.raises(InactiveEmployeeError):
            require_active_employee(db, "EMP-INACTIVE")

        assert not has_required_role(staff, ApproverRole.MANAGER)
        assert not has_required_role(inactive, ApproverRole.MANAGER)
        assert not has_required_role(finance, ApproverRole.MANUAL_REVIEW)
        assert has_required_role(manager, ApproverRole.MANAGER)
        assert has_required_role(finance, ApproverRole.FINANCE_APPROVER)
        assert has_required_role(it_admin, ApproverRole.IT_ADMIN)

        with pytest.raises(UnauthorizedRoleError):
            require_role(staff, ApproverRole.FINANCE_APPROVER)

        with pytest.raises(SelfApprovalError):
            ensure_not_self_approval(manager, manager)

        # Manager trying to approve own request is rejected.
        with pytest.raises(SelfApprovalError):
            authorize_approver(db, manager.employee_id, manager, ApproverRole.MANAGER)

        # Authorized distinct manager succeeds.
        resolved = authorize_approver(db, manager.employee_id, staff, ApproverRole.MANAGER)
        assert resolved.employee_id == "EMP-005"

        # Dev identity dependency resolves from DB strictly by employee ID header.
        resolved_dep = get_current_employee_dev(x_employee_id="EMP-007", db=db)
        assert resolved_dep.role == EmployeeRole.FINANCE_APPROVER.value


def test_health_endpoint_ok_and_degraded_distinguishes_app_and_db(monkeypatch):
    with TestClient(main_module.app) as client:
        ok_response = client.get("/health")
        assert ok_response.status_code == 200
        body = ok_response.json()
        assert body["application"] == get_settings().app_name
        assert body["application_status"] == "up"
        assert body["status"] == "ok"
        assert body["database"]["connected"] is True
        assert body["database"]["dialect"] == "sqlite"
        assert body["database"]["tables_count"] >= 7

        def _failing_check(_engine=None):
            return False, "Simulated database outage", None

        monkeypatch.setattr(main_module, "check_database_connection", _failing_check)
        degraded_response = client.get("/health")
        assert degraded_response.status_code == 503
        degraded_body = degraded_response.json()
        assert degraded_body["application_status"] == "up"
        assert degraded_body["status"] == "degraded"
        assert degraded_body["database"]["connected"] is False
        assert degraded_body["database"]["error"] == "Simulated database outage"
