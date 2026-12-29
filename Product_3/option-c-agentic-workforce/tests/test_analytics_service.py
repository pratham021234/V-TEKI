"""Unit and service tests for Stage 8 operational analytics (isolated SQLite DBs)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.core.states import ApprovalDecision
from app.database.connection import create_database_engine
from app.database.init_db import init_database
from app.models.approval import Approval
from app.models.execution import ToolExecution
from app.models.request import Request
from app.schemas.integration import SimulatedFailureMode
from app.services.analytics_service import (
    AnalyticsError,
    get_approval_analytics,
    get_category_analytics,
    get_failure_analytics,
    get_integration_analytics,
    get_overview_analytics,
    get_workflow_funnel,
    resolve_time_window,
)
from app.services.approval_router import evaluate_and_route_request
from app.services.approval_service import decide_request
from app.services.audit_service import AuditAction, record_audit_event
from app.services.execution_service import execute_request, retry_execution
from app.services.intake import submit_request
from app.services.request_processor import process_request
from scripts.seed_employees import seed_employees


@pytest.fixture()
def analytics_db(tmp_path: Path):
    db_file = tmp_path / "stage8_service.db"
    engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(engine)
    SessionMaker = sessionmaker(
        bind=engine, autocommit=False, autoflush=False, expire_on_commit=False, class_=Session
    )
    with SessionMaker() as db:
        seed_employees(db)
    try:
        yield SessionMaker
    finally:
        engine.dispose()


def _submit_and_route(db: Session, emp: str, text: str) -> tuple[str, str]:
    sub = submit_request(db, employee_id=emp, request_text=text)
    rid = sub.request.request_id
    process_request(db, rid)
    routed = evaluate_and_route_request(db, rid)
    approver_id = routed.policy_decision.get("assigned_approver_id")
    assert approver_id is not None, f"Routing failed: {routed.policy_decision}"
    return rid, approver_id


def _seed_rich_dataset(db: Session) -> dict[str, str]:
    """Create deterministic data spanning all 4 categories, unknown, rejection, retry, and unresolved failure."""
    ids: dict[str, str] = {}

    # 1. Invoice -> approved -> executed & succeeded (ErpMockAdapter)
    r_inv, app_inv = _submit_and_route(
        db, "EMP-001", "Pay supplier PT Sinar invoice IDR 8,500,000 INV-2026-101."
    )
    decide_request(db, r_inv, actor_employee_id=app_inv, decision=ApprovalDecision.APPROVED, comment="Confidential finance note #1")
    execute_request(db, r_inv, actor_employee_id=app_inv)
    ids["invoice_completed"] = r_inv

    # 2. System access -> approved -> failed once -> retried & succeeded (IamMockAdapter)
    r_iam, app_iam = _submit_and_route(
        db, "EMP-001", "Give me read-only access to Salesforce CRM."
    )
    decide_request(db, r_iam, actor_employee_id=app_iam, decision=ApprovalDecision.APPROVED, comment="OK IAM")
    execute_request(db, r_iam, actor_employee_id=app_iam, failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE)
    retry_execution(db, r_iam, actor_employee_id=app_iam, reason="Service back online")
    ids["iam_recovered"] = r_iam

    # 3. Leave -> approved -> failed 3 times (exhausted retry limit, unresolved) (HrMockAdapter)
    r_lv, app_lv = _submit_and_route(
        db, "EMP-002", "Request annual leave from 2026-12-10 to 2026-12-12 (3 days)."
    )
    decide_request(db, r_lv, actor_employee_id=app_lv, decision=ApprovalDecision.APPROVED, comment="Enjoy your leave")
    execute_request(db, r_lv, actor_employee_id=app_lv, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
    retry_execution(db, r_lv, actor_employee_id=app_lv, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE)
    retry_execution(db, r_lv, actor_employee_id=app_lv, failure_mode=SimulatedFailureMode.EXTERNAL_REJECTION)
    ids["leave_exhausted"] = r_lv

    # 4. Equipment -> approved -> executed & succeeded (ProcurementMockAdapter)
    r_eq, app_eq = _submit_and_route(
        db, "EMP-001", "Request a replacement laptop with 16 GB RAM for engineering work."
    )
    decide_request(db, r_eq, actor_employee_id=app_eq, decision=ApprovalDecision.APPROVED, comment="Secret procurement note")
    execute_request(db, r_eq, actor_employee_id=app_eq)
    ids["equipment_completed"] = r_eq

    # 5. Invoice -> rejected
    r_rej, app_rej = _submit_and_route(
        db, "EMP-001", "Pay supplier CV Maju invoice IDR 15,000,000 INV-2026-202."
    )
    decide_request(db, r_rej, actor_employee_id=app_rej, decision=ApprovalDecision.REJECTED, comment="Missing tax invoice DO-NOT-LEAK")
    ids["invoice_rejected"] = r_rej

    # 6. Leave -> left PENDING_APPROVAL
    r_pend, _ = _submit_and_route(
        db, "EMP-002", "Request annual leave from 2026-12-20 to 2026-12-21 (2 days)."
    )
    ids["leave_pending"] = r_pend

    # 7. Unknown category -> NEEDS_INFO (and blocked policy evaluation event)
    sub_u = submit_request(db, employee_id="EMP-001", request_text="Please help me organize the team picnic.")
    process_request(db, sub_u.request.request_id)
    record_audit_event(
        db,
        request_db_id=sub_u.request.id,
        actor_id="policy_engine",
        action=AuditAction.POLICY_EVALUATION_BLOCKED,
        previous_status="NEEDS_INFO",
        new_status="NEEDS_INFO",
        details={"reason": "unknown_category"},
    )
    db.commit()
    ids["unknown_needs_info"] = sub_u.request.request_id

    return ids


def test_resolve_time_window_presets_and_validation():
    ref = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
    w24 = resolve_time_window(period="24h", now_utc=ref)
    assert w24.from_utc == ref - timedelta(hours=24)
    assert w24.to_utc == ref
    assert w24.inclusive is True
    assert w24.timezone == "UTC"

    w7 = resolve_time_window(period="7d", now_utc=ref)
    assert w7.from_utc == ref - timedelta(days=7)

    w_all = resolve_time_window(period="all", now_utc=ref)
    assert w_all.from_utc is None and w_all.to_utc is None

    # Naive timestamps rejected.
    with pytest.raises(AnalyticsError) as exc_naive:
        resolve_time_window(from_dt=datetime(2026, 12, 1, 0, 0))
    assert exc_naive.value.status_code == 422
    assert exc_naive.value.error_code == "naive_timestamp"

    # from > to rejected.
    with pytest.raises(AnalyticsError) as exc_range:
        resolve_time_window(
            from_dt=datetime(2026, 12, 10, 0, 0, tzinfo=timezone.utc),
            to_dt=datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc),
        )
    assert exc_range.value.status_code == 422
    assert exc_range.value.error_code == "invalid_time_range"


def test_resolve_time_window_converts_non_utc_offset_and_rejects_bad_period():
    plus7 = timezone(timedelta(hours=7))
    w = resolve_time_window(
        from_dt=datetime(2026, 12, 28, 7, 0, tzinfo=plus7),
        to_dt=datetime(2026, 12, 28, 19, 0, tzinfo=plus7),
    )
    assert w.from_utc == datetime(2026, 12, 28, 0, 0, tzinfo=timezone.utc)
    assert w.to_utc == datetime(2026, 12, 28, 12, 0, tzinfo=timezone.utc)
    assert w.period == "custom"

    with pytest.raises(AnalyticsError) as exc_p:
        resolve_time_window(period="10y")
    assert exc_p.value.status_code == 422


def test_empty_database_returns_zero_counts_and_null_rates(analytics_db):
    with analytics_db() as db:
        w = resolve_time_window(period="all")
        ov = get_overview_analytics(db, window=w)
        assert ov.total_requests == 0
        assert ov.requests_in_window == 0
        assert ov.execution_success_rate is None
        assert ov.execution_failure_rate is None
        assert ov.approval_rate is None
        assert ov.average_execution_duration_ms is None

        fl = get_failure_analytics(db, window=w)
        assert fl.failed_logical_executions == 0
        assert fl.retry_recovery_rate is None

        ap = get_approval_analytics(db, window=w)
        assert ap.pending_count == 0
        assert ap.average_decision_time_seconds is None
        assert ap.oldest_pending_age_seconds is None

        integ = get_integration_analytics(db, window=w)
        assert integ.integrations == []


def test_overview_metrics_and_explicit_denominators(analytics_db):
    with analytics_db() as db:
        _seed_rich_dataset(db)
        ov = get_overview_analytics(db, window=resolve_time_window(period="all"))
        assert ov.total_requests == 7
        assert ov.requests_in_window == 7
        assert ov.pending_approval_count == 1
        assert ov.approved_count == 4
        assert ov.rejected_count == 1
        assert ov.completed_execution_count == 3
        assert ov.failed_execution_count == 1
        assert ov.currently_executing_count == 0
        # 1 + 2 + 3 + 1 = 7 attempts; retries = 0 + 1 + 2 + 0 = 3
        assert ov.total_execution_attempts == 7
        assert ov.retry_count == 3
        assert ov.execution_success_rate == 0.75
        assert ov.execution_failure_rate == 0.25
        assert ov.approval_rate == 0.8
        assert ov.needs_info_count == 1
        assert ov.policy_blocked_count == 1
        assert ov.idempotency_record_count >= 7
        assert "simulated" in ov.simulated_metrics_note.lower() or "mock" in ov.simulated_metrics_note.lower()
        assert "execution_success_rate" in ov.denominators
        assert "approval_rate" in ov.denominators


def test_overview_time_window_filters_using_controlled_timestamps(analytics_db):
    with analytics_db() as db:
        ids = _seed_rich_dataset(db)
        old_ts = datetime(2026, 1, 1, 0, 0, tzinfo=timezone.utc)
        new_ts = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)

        req_old = db.scalar(select(Request).where(Request.request_id == ids["invoice_completed"]))
        req_new = db.scalar(select(Request).where(Request.request_id == ids["leave_pending"]))
        req_old.created_at = old_ts
        req_new.created_at = new_ts
        db.commit()

        ref = datetime(2026, 12, 21, 12, 0, tzinfo=timezone.utc)
        w = resolve_time_window(period="7d", now_utc=ref)
        ov = get_overview_analytics(db, window=w)
        assert ov.total_requests == 7
        assert ov.requests_in_window < ov.total_requests
        assert ov.requests_in_window >= 1


def test_workflow_funnel_separates_current_and_historical_without_retry_inflation(analytics_db):
    with analytics_db() as db:
        _seed_rich_dataset(db)
        fn = get_workflow_funnel(db, window=resolve_time_window(period="all"))
        assert sum(fn.current_state_counts.values()) == 7
        assert fn.current_state_counts["COMPLETED"] == 3
        assert fn.current_state_counts["FAILED"] == 1
        assert fn.current_state_counts["REJECTED"] == 1
        assert fn.current_state_counts["PENDING_APPROVAL"] == 1
        assert fn.current_state_counts["NEEDS_INFO"] == 1

        # Historical counts distinct requests — retries never inflate SUBMITTED or COMPLETED.
        assert fn.historical_event_counts["SUBMITTED"] == 7
        assert fn.historical_event_counts["APPROVED"] == 4
        assert fn.historical_event_counts["REJECTED"] == 1
        assert fn.historical_event_counts["COMPLETED"] == 3
        assert fn.historical_event_counts["FAILED"] == 2  # iam_recovered + leave_exhausted
        assert len(fn.limitations) >= 2


def test_category_analytics_covers_all_four_categories_and_unknown(analytics_db):
    with analytics_db() as db:
        _seed_rich_dataset(db)
        res = get_category_analytics(db, window=resolve_time_window(period="all"))
        by_cat = {c.category: c for c in res.categories}
        assert {"invoice", "system_access", "leave", "equipment", "unknown"}.issubset(by_cat.keys())
        assert by_cat["invoice"].total_requests == 2
        assert by_cat["invoice"].approved_requests == 1
        assert by_cat["invoice"].rejected_requests == 1
        assert by_cat["invoice"].completed_executions == 1
        assert by_cat["invoice"].execution_success_rate == 1.0
        assert by_cat["invoice"].success_rate_denominator == 1

        assert by_cat["system_access"].completed_executions == 1
        assert by_cat["system_access"].retry_attempts == 1

        assert by_cat["leave"].failed_executions == 1
        assert by_cat["leave"].retry_attempts == 2
        assert by_cat["leave"].execution_success_rate == 0.0

        assert by_cat["unknown"].total_requests == 1
        assert by_cat["unknown"].execution_success_rate is None
        assert by_cat["unknown"].success_rate_denominator == 0
        assert all(c.simulated is True for c in res.categories)


def test_integration_analytics_reports_all_four_adapters_and_failure_codes(analytics_db):
    with analytics_db() as db:
        _seed_rich_dataset(db)
        res = get_integration_analytics(db, window=resolve_time_window(period="all"))
        by_name = {i.integration_name: i for i in res.integrations}
        assert len(by_name) == 4

        erp = by_name["mock_erp_finance"]
        assert erp.total_attempts == 1
        assert erp.successful_attempts == 1
        assert erp.failed_attempts == 0
        assert erp.failure_rate == 0.0
        assert erp.simulated is True
        assert erp.most_recent_attempt_at is not None

        iam = by_name["mock_iam_access"]
        assert iam.total_attempts == 2
        assert iam.successful_attempts == 1
        assert iam.failed_attempts == 1
        assert iam.failure_rate == 0.5
        assert iam.top_failure_codes == {"SIMULATED_SERVICE_UNAVAILABLE": 1}

        hr = by_name["mock_hr_leave"]
        assert hr.total_attempts == 3
        assert hr.failed_attempts == 3
        assert hr.failure_rate == 1.0
        assert hr.top_failure_codes == {
            "SIMULATED_CONNECTION_FAILURE": 2,
            "SIMULATED_EXTERNAL_REJECTION": 1,
        }
        assert "not real" in res.disclaimer.lower()


def test_integration_analytics_handles_missing_duration_safely(analytics_db):
    with analytics_db() as db:
        ids = _seed_rich_dataset(db)
        req = db.scalar(select(Request).where(Request.request_id == ids["equipment_completed"]))
        ex = db.scalar(select(ToolExecution).where(ToolExecution.request_id == req.id))
        updated = dict(ex.result)
        updated["attempts"] = [dict(updated["attempts"][0], duration_ms=None)]
        ex.result = updated
        db.commit()

        res = get_integration_analytics(db, window=resolve_time_window(period="all"))
        proc = next(i for i in res.integrations if i.integration_name == "mock_procurement_assets")
        assert proc.average_duration_ms is None


def test_failure_analytics_distinguishes_attempts_logical_recovered_unresolved_and_exhausted(analytics_db):
    with analytics_db() as db:
        ids = _seed_rich_dataset(db)
        # Flag one execution as recovery_required to test that counter cleanly.
        req = db.scalar(select(Request).where(Request.request_id == ids["leave_exhausted"]))
        ex = db.scalar(select(ToolExecution).where(ToolExecution.request_id == req.id))
        updated = dict(ex.result)
        updated["recovery_required"] = True
        ex.result = updated
        db.commit()

        fl = get_failure_analytics(db, window=resolve_time_window(period="all"))
        # 2 logical executions had failures: iam_recovered & leave_exhausted
        assert fl.failed_logical_executions == 2
        # 1 failed attempt (iam) + 3 failed attempts (leave) = 4
        assert fl.failed_attempts == 4
        assert fl.recovered_executions == 1
        assert fl.unresolved_failed_executions == 1
        assert fl.retry_count == 3
        assert fl.retry_recovery_rate == 0.5
        assert fl.exhausted_retry_count == 1
        assert fl.recovery_required_count == 1
        assert fl.failures_by_category == {"leave": 3, "system_access": 1}
        assert fl.failures_by_integration == {"mock_hr_leave": 3, "mock_iam_access": 1}


def test_approval_analytics_is_privacy_safe_and_computes_ages(analytics_db):
    with analytics_db() as db:
        ids = _seed_rich_dataset(db)
        pend_req = db.scalar(select(Request).where(Request.request_id == ids["leave_pending"]))
        pend_app = db.scalar(select(Approval).where(Approval.request_id == pend_req.id))
        pend_app.created_at = datetime(2026, 12, 28, 10, 0, 0, tzinfo=timezone.utc)
        db.commit()

        ref = datetime(2026, 12, 28, 12, 0, 0, tzinfo=timezone.utc)
        ap = get_approval_analytics(db, window=resolve_time_window(period="all"), now_utc=ref)
        assert ap.pending_count == 1
        assert ap.approved_count == 4
        assert ap.rejected_count == 1
        assert ap.throughput_count == 5
        assert ap.oldest_pending_age_seconds == 7200.0
        assert ap.average_decision_time_seconds is not None
        assert ap.decision_time_sample_count == 5
        assert "manager" in ap.by_approver_role
        assert "finance_approver" in ap.by_approver_role
        assert "it_admin" in ap.by_approver_role

        serialized = ap.model_dump_json()
        assert "DO-NOT-LEAK" not in serialized
        assert "Confidential finance note" not in serialized
        assert "Secret procurement note" not in serialized
        assert "EMP-001" not in serialized
        assert "EMP-005" not in serialized
