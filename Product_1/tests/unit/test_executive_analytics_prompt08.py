"""Prompt 08 unit tests: independent verification of KPIs, deduplication, unassessed handling,
reason/SLA/investigation aggregations, empty DB, refresh after mutations, methodology registry, and N+1.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, func, select

from app.core.exceptions import ValidationFailedError
from app.models.audit import AuditLog
from app.models.case import InvestigationCase
from app.models.customer import Customer
from app.models.risk_snapshot import RiskReason, RiskSnapshot
from app.services.analytics_service import (
    get_activity_feed,
    get_executive_overview,
    get_investigation_analytics,
    get_live_methodology_payload,
    get_risk_distribution_analytics,
    get_risk_reasons_analytics,
    get_sla_analytics,
)
from app.services.anomaly_service import train_anomaly_model
from app.services.case_service import (
    create_case,
    record_decision,
    reopen_case,
    transition_case_status,
)
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion
from app.services.reason_registry import REASON_CODES
from app.services.risk_engine import score_batch


@pytest.fixture(autouse=True)
def _isolate_model_dir(tmp_path, monkeypatch):
    iso = (tmp_path / "models").resolve()
    iso.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.services.anomaly_service.MODEL_ARTIFACT_DIR", iso)


def test_empty_database_no_division_by_zero_or_fake_defaults(db_session):
    ov = get_executive_overview(db_session, actor="admin", actor_role="admin")
    assert ov["data_ready"] is False
    assert ov["scoring_ready"] is False
    assert ov["kpis"]["total_customers"] == 0
    assert ov["kpis"]["customers_assessed"] == 0
    assert ov["kpis"]["unassessed_customers"] == 0
    assert ov["workload_summary"]["avg_resolution_hours"] is None
    assert ov["sla_summary"]["sla_compliance_pct"] is None
    assert ov["trend_sufficient"] is False


def test_customers_without_snapshots_counted_as_unassessed_not_low(db_session, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    dist = get_risk_distribution_analytics(db_session)
    assert dist["total_customers"] == 300
    assert dist["customers_assessed"] == 0
    assert dist["unassessed_customers"] == 300
    assert dist["risk_bands"]["low"] == 0


def test_kpis_deduplication_reasons_trend_and_multi_case_customer(db_engine, db_session, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    c1_ts = "2026-09-30T23:59:59Z"
    c2_ts = "2026-10-31T23:59:59Z"
    generate_features_batch(db_session, as_of=c1_ts)
    score_batch(db_session, as_of=c1_ts)
    generate_features_batch(db_session, as_of=c2_ts)
    score_batch(db_session, as_of=c2_ts)
    # Force a second revision at c2_ts -> MUST NOT double-count customers!
    score_batch(db_session, as_of=c2_ts, force_recompute=True)

    # Independent SQL count of latest risk_snapshot per customer at c2_ts
    latest_ver = db_session.execute(select(RiskSnapshot.method_version).where(RiskSnapshot.as_of == c2_ts).order_by(RiskSnapshot.id.desc()).limit(1)).scalar_one()
    raw_rows = db_session.execute(select(RiskSnapshot).where(RiskSnapshot.as_of == c2_ts, RiskSnapshot.method_version == latest_ver).order_by(RiskSnapshot.id.asc())).scalars().all()
    dedup = {}
    for r in raw_rows:
        dedup[r.customer_id] = r
    exp_assessed = sum(1 for r in dedup.values() if r.observation_status != "no_activity")
    exp_unassessed = sum(1 for r in dedup.values() if r.observation_status == "no_activity")
    exp_high = sum(1 for r in dedup.values() if r.observation_status != "no_activity" and r.category == "high")
    exp_crit = sum(1 for r in dedup.values() if r.observation_status != "no_activity" and r.category == "critical")

    # Add 2 cases for SAME customer (duplicate override) + 1 resolved + 1 overdue
    case1 = create_case(db_session, customer_id="CUST-1001", title="C1", description="d", case_type="RISK_REVIEW", priority="CRITICAL", initial_rationale="r", assigned_to="analyst", actor="admin", actor_role="admin")
    case2 = create_case(db_session, customer_id="CUST-1001", title="C2", description="d", case_type="RISK_REVIEW", priority="HIGH", initial_rationale="r", allow_duplicate=True, duplicate_override_reason="Second alert", assigned_to="analyst", actor="admin", actor_role="admin")
    case3 = create_case(db_session, customer_id="CUST-1002", title="C3", description="d", case_type="RISK_REVIEW", priority="MEDIUM", initial_rationale="r", assigned_to=None, actor="admin", actor_role="admin")
    # Make case3 overdue
    db_session.get(InvestigationCase, case3["id"]).due_at = (datetime.now(timezone.utc) - timedelta(hours=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db_session.commit()
    # Resolve & reopen case2
    record_decision(db_session, case2["id"], decision="INCONCLUSIVE", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")
    transition_case_status(db_session, case2["id"], new_status="IN_PROGRESS", reason="t", actor="admin", actor_role="admin")
    transition_case_status(db_session, case2["id"], new_status="RESOLVED", reason="t", actor="admin", actor_role="admin")
    transition_case_status(db_session, case2["id"], new_status="CLOSED", reason="t", closure_outcome="INCONCLUSIVE", closure_summary="s", actor="admin", actor_role="admin")
    reopen_case(db_session, case2["id"], reason="new evidence", actor="admin", actor_role="admin")

    # Check N+1 SELECT count on executive overview
    q_cnt = 0

    def _cnt(_c, _cur, stmt, _p, _ctx, _em):
        nonlocal q_cnt
        if stmt.lstrip().upper().startswith("SELECT"):
            q_cnt += 1

    event.listen(db_engine, "before_cursor_execute", _cnt)
    try:
        ov = get_executive_overview(db_session, as_of=c2_ts, actor="admin", actor_role="admin")
    finally:
        event.remove(db_engine, "before_cursor_execute", _cnt)

    assert q_cnt <= 25, f"Expected bounded O(1) SELECTs (<=25), got {q_cnt}"
    assert ov["kpis"]["total_customers"] == 300
    assert ov["kpis"]["customers_assessed"] == exp_assessed
    assert ov["kpis"]["unassessed_customers"] == exp_unassessed
    assert ov["kpis"]["high_priority"] == exp_high
    assert ov["kpis"]["critical_priority"] == exp_crit
    assert ov["kpis"]["open_investigations"] == 3
    assert ov["kpis"]["overdue_cases"] == 1
    assert sum(ov["risk_distribution"].values()) == 300

    # Risk trend must NOT double-count force_recompute revisions
    assert ov["trend_sufficient"] is True
    assert all(pt["total"] == 300 for pt in ov["risk_trend"])

    # Multi-case customer deduplicated
    inv_a = get_investigation_analytics(db_session, actor="admin", actor_role="admin")
    assert inv_a["total_cases"] == 3
    assert inv_a["unique_customers_with_cases"] == 2
    assert inv_a["reopened_cases"] == 1

    # SLA analytics matches case counts
    sla_a = get_sla_analytics(db_session, actor="admin", actor_role="admin")
    assert sla_a["overdue"] == 1 and sla_a["total_cases"] == 3

    # Reason registry consistency
    rr = get_risk_reasons_analytics(db_session, as_of=c2_ts)
    assert len(rr["items"]) == len(REASON_CODES)
    assert all(it["label"] == REASON_CODES[it["reason_code"]]["label"] for it in rr["items"])

    # Activity feed RBAC scoping (Analyst must NOT see authorization_denied/internal entries)
    db_session.add(AuditLog(action="authorization_denied", actor="analyst", actor_role="analyst", entity_type="endpoint_rbac", status="denied", details_json="{}", created_at="2026-12-27T00:00:00Z"))
    db_session.commit()
    act_admin = get_activity_feed(db_session, limit=50, actor="admin", actor_role="admin")
    act_analyst = get_activity_feed(db_session, limit=50, actor="analyst", actor_role="analyst")
    assert any(it["action"] == "authorization_denied" for it in act_admin["items"])
    assert not any(it["action"] == "authorization_denied" for it in act_analyst["items"])

    # Live methodology reflects actual persisted Isolation Forest metadata & in-sample disclosure
    train_anomaly_model(db_session, training_cutoff=c2_ts, force_new_version=True)
    meth = get_live_methodology_payload(db_session)
    assert meth["anomaly_detection"]["parameters"]["n_estimators"] == 200
    assert meth["anomaly_detection"]["parameters"]["contamination"] == 0.05
    assert meth["anomaly_detection"]["evaluation_mode"] == "in_sample_descriptive_ranking"
    assert len(meth["features"]) == 12


def test_invalid_filters_raise_structured_422(db_session):
    with pytest.raises(ValidationFailedError) as e1:
        get_risk_distribution_analytics(db_session, as_of="bad-ts")
    assert e1.value.error_code == "invalid_timestamp"
    with pytest.raises(ValidationFailedError) as e2:
        get_risk_distribution_analytics(db_session, category="bogus")
    assert e2.value.error_code == "invalid_filter"
    with pytest.raises(ValidationFailedError) as e3:
        get_investigation_analytics(db_session, date_from="bad-date", actor="admin", actor_role="admin")
    assert e3.value.error_code == "invalid_timestamp"


def test_sla_kpi_integrity_subsecond_boundaries_and_dual_rates(db_session, sample_raw_dir):
    """Independently verify overdue open, on-time resolve, late resolve, PENDING_INFORMATION, reopen, and sub-second boundary."""
    from app.services.case_service import _compute_sla

    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    ref_now = datetime(2026, 12, 27, 12, 0, 0, tzinfo=timezone.utc)

    # Case 1: OPEN overdue by 0.5s (sub-second truncation regression check!)
    c_over = create_case(db_session, customer_id="CUST-1001", title="Subsec overdue", description="d", case_type="RISK_REVIEW", priority="CRITICAL", initial_rationale="r", actor="admin", actor_role="admin")
    o_over = db_session.get(InvestigationCase, c_over["id"])
    o_over.opened_at = "2026-12-27T08:00:00Z"
    o_over.due_at = "2026-12-27T11:59:59Z"  # 1s before ref_now
    assert _compute_sla(o_over, now=datetime(2026, 12, 27, 11, 59, 59, tzinfo=timezone.utc))["is_overdue"] is False
    assert _compute_sla(o_over, now=datetime(2026, 12, 27, 11, 59, 59, 500000, tzinfo=timezone.utc))["is_overdue"] is True

    # Case 2: PENDING_INFORMATION still runs SLA clock (no pause) -> ON_TRACK
    c_pend = create_case(db_session, customer_id="CUST-1002", title="Pending info", description="d", case_type="RISK_REVIEW", priority="HIGH", initial_rationale="r", actor="admin", actor_role="admin")
    transition_case_status(db_session, c_pend["id"], new_status="PENDING_INFORMATION", reason="await docs", actor="admin", actor_role="admin")
    o_pend = db_session.get(InvestigationCase, c_pend["id"])
    o_pend.opened_at = "2026-12-27T10:00:00Z"
    o_pend.due_at = "2026-12-28T10:00:00Z"

    # Case 3: RESOLVED on time -> MET
    c_met = create_case(db_session, customer_id="CUST-1003", title="Met SLA", description="d", case_type="RISK_REVIEW", priority="MEDIUM", initial_rationale="r", actor="admin", actor_role="admin")
    record_decision(db_session, c_met["id"], decision="NO_ISSUE_IDENTIFIED", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")
    transition_case_status(db_session, c_met["id"], new_status="IN_PROGRESS", reason="t", actor="admin", actor_role="admin")
    transition_case_status(db_session, c_met["id"], new_status="RESOLVED", reason="t", actor="admin", actor_role="admin")
    o_met = db_session.get(InvestigationCase, c_met["id"])
    o_met.opened_at = "2026-12-27T09:00:00Z"
    o_met.resolved_at = "2026-12-27T11:00:00Z"
    o_met.due_at = "2026-12-30T09:00:00Z"

    # Case 4: CLOSED late -> CLOSED_LATE
    c_late = create_case(db_session, customer_id="CUST-1004", title="Late close", description="d", case_type="RISK_REVIEW", priority="CRITICAL", initial_rationale="r", actor="admin", actor_role="admin")
    record_decision(db_session, c_late["id"], decision="INCONCLUSIVE", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")
    transition_case_status(db_session, c_late["id"], new_status="CLOSED", reason="done", closure_outcome="INCONCLUSIVE", closure_summary="closed late", actor="admin", actor_role="admin")
    o_late = db_session.get(InvestigationCase, c_late["id"])
    o_late.opened_at = "2026-12-26T08:00:00Z"
    o_late.due_at = "2026-12-26T12:00:00Z"
    o_late.resolved_at = "2026-12-26T14:00:00Z"
    o_late.closed_at = "2026-12-26T14:00:00Z"
    db_session.commit()

    sla = get_sla_analytics(db_session, evaluated_at=ref_now, actor="admin", actor_role="admin")
    assert sla["total_cases"] == 4
    assert sla["active_cases_count"] == 2
    assert sla["completed_cases_count"] == 2
    assert sla["within_sla"] == 1        # c_pend
    assert sla["overdue"] == 1           # c_over
    assert sla["resolved_within_sla"] == 1  # c_met
    assert sla["resolved_after_sla"] == 1   # c_late
    assert sla["non_breached_cases"] == 2   # c_pend + c_met
    assert sla["breached_cases"] == 2       # c_over + c_late
    assert sla["completed_sla_compliance_pct"] == 50.0  # 1 / 2
    assert sla["overall_sla_compliance_pct"] == 50.0    # 2 / 4
    assert sla["sla_compliance_pct"] == 50.0
    assert sla["sla_compliance_scope"] == "completed_cases_only"
    assert "excludes active overdue cases (1)" in sla["sla_compliance_explanation"]

    # Reopening c_met puts it back into active clock using original due_at (not reset!)
    orig_due = o_met.due_at
    reopen_case(db_session, c_met["id"], reason="New evidence arrived", actor="admin", actor_role="admin")
    db_session.refresh(o_met)
    assert o_met.due_at == orig_due
    sla2 = get_sla_analytics(db_session, evaluated_at=ref_now, actor="admin", actor_role="admin")
    assert sla2["active_cases_count"] == 3 and sla2["completed_cases_count"] == 1
    assert sla2["completed_sla_compliance_pct"] == 0.0   # only c_late remains completed
    assert sla2["overall_sla_compliance_pct"] == 50.0    # c_pend + c_met (ON_TRACK) = 2/4
