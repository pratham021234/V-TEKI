"""Comprehensive Prompt 07 test suite: 45+ scenarios covering case creation, lifecycle,
assignment, notes/revisions, structured evidence, decisions, SLA, RBAC, horizontal access,
audit trail, concurrency, idempotency, DB safety, filters, workload, and N+1 query checks.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import event, func, inspect, select

from app.core.constants import UserRole
from app.core.exceptions import ConflictError, ForbiddenError, NotFoundError, ValidationFailedError
from app.core.security import create_access_token
from app.database.init_db import init_database
from app.models.anomaly import AnomalyResult
from app.models.audit import AuditLog, User
from app.models.case import (
    InvestigationAssignmentHistory,
    InvestigationCase,
    InvestigationDecision,
    InvestigationEvidence,
    InvestigationNote,
    InvestigationNoteRevision,
    InvestigationStatusHistory,
)
from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.risk_snapshot import FeatureSnapshot, RiskSnapshot
from app.models.transaction import Transaction
from app.services.anomaly_service import score_batch_anomaly, train_anomaly_model
from app.services.case_service import (
    SLA_HOURS_BY_PRIORITY,
    add_evidence,
    add_note,
    assign_case,
    correct_note,
    create_case,
    get_case_detail,
    get_case_timeline,
    get_dashboard_summary,
    get_evidence_detail,
    get_sla_summary,
    get_workload_summary,
    list_assignments,
    list_cases,
    list_decisions,
    list_evidence,
    list_notes,
    record_decision,
    reopen_case,
    transition_case_status,
    unassign_case,
    update_case,
)
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_batch


@pytest.fixture(autouse=True)
def _isolate_model_artifact_dir(tmp_path, monkeypatch):
    iso_dir = (tmp_path / "models").resolve()
    iso_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.services.anomaly_service.MODEL_ARTIFACT_DIR", iso_dir)


@pytest.fixture()
def seeded_env(db_session, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    as_of = "2026-10-31T23:59:59Z"
    generate_features_batch(db_session, as_of=as_of)
    score_batch(db_session, as_of=as_of)
    m = train_anomaly_model(db_session, training_cutoff=as_of, force_new_version=True)
    score_batch_anomaly(db_session, as_of=as_of, model_version=m["model_version"])
    risk_snap = db_session.execute(
        select(RiskSnapshot).where(RiskSnapshot.customer_id == "CUST-1001", RiskSnapshot.as_of == as_of).order_by(RiskSnapshot.id.desc()).limit(1)
    ).scalar_one()
    anom_res = db_session.execute(
        select(AnomalyResult).where(AnomalyResult.customer_id == "CUST-1001", AnomalyResult.as_of == as_of).limit(1)
    ).scalar_one()
    feat_snap = db_session.execute(
        select(FeatureSnapshot).where(FeatureSnapshot.customer_id == "CUST-1001", FeatureSnapshot.as_of == as_of).limit(1)
    ).scalar_one()
    login_ev = db_session.execute(select(LoginEvent).where(LoginEvent.customer_id == "CUST-1001").limit(1)).scalar_one()
    txn = db_session.execute(select(Transaction).where(Transaction.customer_id == "CUST-1001").limit(1)).scalar_one()
    dev = db_session.execute(select(Device).limit(1)).scalar_one()
    return {
        "as_of": as_of,
        "risk_snap": risk_snap,
        "anom_res": anom_res,
        "feat_snap": feat_snap,
        "login_ev": login_ev,
        "txn": txn,
        "dev": dev,
    }


def _analyst2_headers():
    tok, _ = create_access_token(username="analyst2", role=UserRole.ANALYST.value, display_name="Senior Risk Analyst")
    return {"Authorization": f"Bearer {tok}"}


def _make_base_case(db_session, *, customer_id="CUST-1001", priority="HIGH", assigned_to="admin", actor="admin", actor_role="admin", **kw):
    return create_case(
        db_session,
        customer_id=customer_id,
        title=kw.pop("title", "Review suspicious velocity pattern"),
        description=kw.pop("description", "Initial investigation of rapid transactions and logins."),
        case_type=kw.pop("case_type", "RISK_REVIEW"),
        priority=priority,
        initial_rationale=kw.pop("initial_rationale", "Prioritized from risk queue review."),
        assigned_to=assigned_to,
        actor=actor,
        actor_role=actor_role,
        **kw,
    )


# ---------------------------------------------------------------------------
# 1–9: Creation & Duplicate Safeguards
# ---------------------------------------------------------------------------
def test_01_valid_manual_case_creation(db_session, seeded_env):
    c = _make_base_case(db_session)
    assert c["case_reference"].startswith("RR-CASE-")
    assert c["status"] == "OPEN"
    assert c["version_number"] == 1
    assert c["sla"]["target_hours"] == SLA_HOURS_BY_PRIORITY["HIGH"]


def test_02_creation_from_risk_assessment(db_session, seeded_env):
    rs = seeded_env["risk_snap"]
    c = _make_base_case(db_session, source_type="RISK_QUEUE", risk_snapshot_id=rs.id)
    assert c["risk_snapshot_id"] == rs.id
    assert c["rule_method_version"] == rs.method_version
    assert c["assessment_summary"]["risk_score"] == int(rs.score)
    ev = list_evidence(db_session, c["id"], actor="admin", actor_role="admin")
    assert any(e["evidence_type"] == "RISK_RULE" for e in ev)


def test_03_creation_from_anomaly_assessment(db_session, seeded_env):
    ar = seeded_env["anom_res"]
    c = _make_base_case(db_session, source_type="ANOMALY_QUEUE", anomaly_result_id=ar.id)
    assert c["anomaly_result_id"] == ar.id
    assert c["anomaly_model_version"] == ar.model_version
    assert c["assessment_summary"]["anomaly_score"] == round(ar.anomaly_score, 2)


def test_04_creation_with_both_assessments(db_session, seeded_env):
    c = _make_base_case(
        db_session,
        source_type="CUSTOMER_INVESTIGATION",
        risk_snapshot_id=seeded_env["risk_snap"].id,
        anomaly_result_id=seeded_env["anom_res"].id,
        feature_snapshot_id=seeded_env["feat_snap"].id,
    )
    assert c["risk_snapshot_id"] is not None and c["anomaly_result_id"] is not None and c["feature_snapshot_id"] is not None
    ev = list_evidence(db_session, c["id"], actor="admin", actor_role="admin")
    assert {e["evidence_type"] for e in ev} >= {"RISK_RULE", "ANOMALY_RESULT", "FEATURE_SNAPSHOT"}


def test_05_duplicate_active_case_warning(db_session, seeded_env):
    _make_base_case(db_session)
    with pytest.raises(ConflictError) as exc:
        _make_base_case(db_session, title="Second unflagged case")
    assert exc.value.error_code == "duplicate_active_case"
    assert len(exc.value.details["existing_cases"]) == 1


def test_06_authorized_duplicate_override_with_reason(db_session, seeded_env):
    _make_base_case(db_session)
    with pytest.raises(ValidationFailedError):
        _make_base_case(db_session, allow_duplicate=True, duplicate_override_reason="   ")
    c2 = _make_base_case(db_session, title="Distinct incident", allow_duplicate=True, duplicate_override_reason="Separate merchant complaint.")
    assert c2["duplicate_override_reason"] == "Separate merchant complaint."


def test_07_invalid_customer_rejected(db_session, seeded_env):
    with pytest.raises(NotFoundError):
        _make_base_case(db_session, customer_id="NO-SUCH-CUSTOMER")


def test_08_invalid_assessment_reference_rejected(db_session, seeded_env):
    with pytest.raises(ValidationFailedError):
        _make_base_case(db_session, risk_snapshot_id=999999)
    with pytest.raises(ValidationFailedError):
        _make_base_case(db_session, anomaly_result_id=999999)
    with pytest.raises(ValidationFailedError):
        _make_base_case(db_session, feature_snapshot_id=999999)


def test_09_atomic_case_creation_failure_no_partial_persist(db_session, seeded_env, monkeypatch):
    before = db_session.scalar(select(func.count()).select_from(InvestigationCase))

    def _boom(*_a, **_kw):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr("app.services.case_service.record_audit", _boom)
    with pytest.raises(RuntimeError):
        _make_base_case(db_session)
    after = db_session.scalar(select(func.count()).select_from(InvestigationCase))
    assert after == before


# ---------------------------------------------------------------------------
# 10–16: Lifecycle, Closure & Reopen + Optimistic Concurrency
# ---------------------------------------------------------------------------
def test_10_valid_transitions_end_to_end(db_session, seeded_env):
    c = _make_base_case(db_session)
    c = transition_case_status(db_session, c["id"], new_status="IN_PROGRESS", reason="Starting triage", actor="admin", actor_role="admin")
    c = transition_case_status(db_session, c["id"], new_status="PENDING_INFORMATION", reason="Requesting bank confirmation", actor="admin", actor_role="admin")
    c = transition_case_status(db_session, c["id"], new_status="ESCALATED", reason="Escalating velocity burst", actor="admin", actor_role="admin")
    c = transition_case_status(db_session, c["id"], new_status="PENDING_REVIEW", reason="Ready for QA", actor="admin", actor_role="admin")
    record_decision(db_session, c["id"], decision="SUSPICIOUS_ACTIVITY_IDENTIFIED", findings="Burst confirmed", rationale="Multiple alerts align", no_evidence_reason="Internal review summary attached", actor="admin", actor_role="admin")
    c = transition_case_status(db_session, c["id"], new_status="RESOLVED", reason="Decision logged", actor="admin", actor_role="admin")
    assert c["status"] == "RESOLVED" and c["resolved_at"] is not None
    c = transition_case_status(db_session, c["id"], new_status="CLOSED", reason="Final closure", closure_outcome="SUSPICIOUS_ACTIVITY_IDENTIFIED", closure_summary="Closed after review.", actor="admin", actor_role="admin")
    assert c["status"] == "CLOSED" and c["closed_at"] is not None


def test_11_invalid_transitions_rejected(db_session, seeded_env):
    c = _make_base_case(db_session)
    with pytest.raises(ValidationFailedError) as exc:
        transition_case_status(db_session, c["id"], new_status="RESOLVED", reason="Skip ahead", actor="admin", actor_role="admin")
    assert exc.value.error_code == "invalid_status_transition"
    with pytest.raises(ValidationFailedError):
        transition_case_status(db_session, c["id"], new_status="PENDING_REVIEW", reason="Bad hop", actor="admin", actor_role="admin")


def test_12_closure_requires_decision(db_session, seeded_env):
    c = _make_base_case(db_session)
    with pytest.raises(ValidationFailedError) as exc:
        transition_case_status(db_session, c["id"], new_status="CLOSED", reason="Close direct", closure_outcome="NO_ISSUE_IDENTIFIED", closure_summary="Done", actor="admin", actor_role="admin")
    assert exc.value.error_code == "decision_required_for_closure"


def test_13_closure_requires_summary_and_outcome(db_session, seeded_env):
    c = _make_base_case(db_session, risk_snapshot_id=seeded_env["risk_snap"].id)
    ev = list_evidence(db_session, c["id"], actor="admin", actor_role="admin")[0]
    record_decision(db_session, c["id"], decision="NO_ISSUE_IDENTIFIED", findings="Looks normal", rationale="Verified with logs", supporting_evidence_references=[ev["evidence_reference"]], actor="admin", actor_role="admin")
    with pytest.raises(ValidationFailedError):
        transition_case_status(db_session, c["id"], new_status="CLOSED", reason="Close", closure_outcome="NO_ISSUE_IDENTIFIED", closure_summary="   ", actor="admin", actor_role="admin")


def test_14_reopen_requires_reason_and_increments_counter(db_session, seeded_env):
    c = _make_base_case(db_session)
    record_decision(db_session, c["id"], decision="INCONCLUSIVE", findings="Limited data", rationale="Await reply", no_evidence_reason="No logs yet", actor="admin", actor_role="admin")
    c = transition_case_status(db_session, c["id"], new_status="CLOSED", reason="Close", closure_outcome="INCONCLUSIVE", closure_summary="Closed provisionally", actor="admin", actor_role="admin")
    with pytest.raises(ValidationFailedError):
        reopen_case(db_session, c["id"], reason="   ", actor="admin", actor_role="admin")
    r = reopen_case(db_session, c["id"], reason="New transaction alert arrived", actor="admin", actor_role="admin")
    assert r["status"] == "IN_PROGRESS" and r["reopen_count"] == 1


def test_15_unauthorized_reopen_denied_and_audited(db_session, seeded_env):
    c = _make_base_case(db_session, assigned_to="analyst")
    record_decision(db_session, c["id"], decision="INCONCLUSIVE", findings="f", rationale="r", no_evidence_reason="n", actor="analyst", actor_role="analyst")
    c = transition_case_status(db_session, c["id"], new_status="IN_PROGRESS", reason="t", actor="analyst", actor_role="analyst")
    c = transition_case_status(db_session, c["id"], new_status="RESOLVED", reason="t", actor="analyst", actor_role="analyst")
    c = transition_case_status(db_session, c["id"], new_status="CLOSED", reason="t", closure_outcome="INCONCLUSIVE", closure_summary="s", actor="analyst", actor_role="analyst")
    with pytest.raises(ForbiddenError):
        reopen_case(db_session, c["id"], reason="Analyst trying reopen", actor="analyst", actor_role="analyst")
    denied = db_session.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "authorization_denied"))
    assert denied >= 1


def test_16_concurrent_version_conflict_rejected(db_session, seeded_env):
    c = _make_base_case(db_session)
    assert c["version_number"] == 1
    update_case(db_session, c["id"], title="First edit", expected_version=1, actor="admin", actor_role="admin")
    with pytest.raises(ConflictError) as exc:
        update_case(db_session, c["id"], title="Stale edit", expected_version=1, actor="admin", actor_role="admin")
    assert exc.value.error_code == "case_version_conflict"


# ---------------------------------------------------------------------------
# 17–21: Assignment
# ---------------------------------------------------------------------------
def test_17_assign_valid_user(db_session, seeded_env):
    c = _make_base_case(db_session, assigned_to=None)
    c = assign_case(db_session, c["id"], assignee="analyst", reason="Assigning to queue owner", actor="admin", actor_role="admin")
    assert c["assigned_to"] == "analyst"


def test_18_assign_nonexistent_user_rejected(db_session, seeded_env):
    c = _make_base_case(db_session, assigned_to=None)
    with pytest.raises(ValidationFailedError):
        assign_case(db_session, c["id"], assignee="ghost_user", reason="Invalid", actor="admin", actor_role="admin")


def test_19_20_reassign_and_assignment_history_retained(db_session, seeded_env):
    c = _make_base_case(db_session, assigned_to="analyst")
    assign_case(db_session, c["id"], assignee="analyst2", reason="Load balancing", actor="admin", actor_role="admin")
    unassign_case(db_session, c["id"], reason="Temporary hold", actor="admin", actor_role="admin")
    ah = list_assignments(db_session, c["id"], actor="admin", actor_role="admin")
    assert len(ah) == 3
    assert ah[1]["previous_assignee"] == "analyst" and ah[1]["new_assignee"] == "analyst2"
    assert ah[2]["new_assignee"] is None


def test_21_analyst_assignment_boundary_enforced(db_session, seeded_env):
    c = _make_base_case(db_session, assigned_to="analyst")
    with pytest.raises(ForbiddenError):
        assign_case(db_session, c["id"], assignee="analyst2", reason="Trying reassign", actor="analyst", actor_role="analyst")
    c2 = _make_base_case(db_session, customer_id="CUST-1002", assigned_to=None)
    with pytest.raises(ForbiddenError):
        assign_case(db_session, c2["id"], assignee="analyst2", reason="Assigning someone else", actor="analyst", actor_role="analyst")
    # Self-assigning unassigned IS allowed
    c2 = assign_case(db_session, c2["id"], assignee="analyst", reason="Claiming case", actor="analyst", actor_role="analyst")
    assert c2["assigned_to"] == "analyst"


# ---------------------------------------------------------------------------
# 22–28: Notes, Revisions, Evidence & Timeline
# ---------------------------------------------------------------------------
def test_22_23_add_note_and_reject_empty(db_session, seeded_env):
    c = _make_base_case(db_session)
    n = add_note(db_session, c["id"], note_type="OBSERVATION", content="Reviewed login IP spread.", actor="admin", actor_role="admin")
    assert n["content"] == "Reviewed login IP spread."
    with pytest.raises(ValidationFailedError):
        add_note(db_session, c["id"], note_type="GENERAL", content="   ", actor="admin", actor_role="admin")


def test_24_correct_note_preserves_original_and_revisions(db_session, seeded_env):
    c = _make_base_case(db_session)
    n = add_note(db_session, c["id"], note_type="OBSERVATION", content="Original observation", actor="admin", actor_role="admin")
    corr = correct_note(db_session, c["id"], n["id"], new_content="Corrected observation", correction_reason="Clarified timestamp", actor="admin", actor_role="admin")
    assert corr["is_edited"] is True
    assert corr["original_content"] == "Original observation"
    assert corr["content"] == "Corrected observation"
    assert len(corr["revisions"]) == 1 and corr["revisions"][0]["previous_content"] == "Original observation"


def test_25_add_structured_evidence_with_hash(db_session, seeded_env):
    c = _make_base_case(db_session)
    ev = add_evidence(
        db_session, c["id"], evidence_type="TRANSACTION_PATTERN", title="Top-up tx", description="Observed top-up",
        source_type="transactions", source_reference=seeded_env["txn"].transaction_id, actor="admin", actor_role="admin",
    )
    assert len(ev["integrity_hash"]) == 64
    assert ev["metadata"]["resolution"]["resolved"] is True


def test_26_invalid_evidence_reference_rejected(db_session, seeded_env):
    c = _make_base_case(db_session)
    with pytest.raises(NotFoundError):
        add_evidence(
            db_session, c["id"], evidence_type="TRANSACTION_PATTERN", title="Bad", description="Missing txn",
            source_type="transactions", source_reference="TXN-DOES-NOT-EXIST", actor="admin", actor_role="admin",
        )


def test_27_sensitive_evidence_and_note_permission_enforcement(db_session, seeded_env):
    c = _make_base_case(db_session, assigned_to=None, actor="admin", actor_role="admin")
    ev = add_evidence(
        db_session, c["id"], evidence_type="ANALYST_OBSERVATION", title="Sensitive note", description="Protected details",
        source_type="manual", source_reference="EXT-SEC-1", is_sensitive=True, actor="admin", actor_role="admin",
    )
    add_note(db_session, c["id"], note_type="OBSERVATION", content="Top secret detail", is_sensitive=True, actor="admin", actor_role="admin")
    # Unassigned case viewable by analyst, but sensitive items redacted / denied
    ev_list = list_evidence(db_session, c["id"], actor="analyst", actor_role="analyst")
    assert ev_list[0]["title"] == "[RESTRICTED — Sensitive evidence]"
    with pytest.raises(ForbiddenError):
        get_evidence_detail(db_session, c["id"], ev["id"], actor="analyst", actor_role="analyst")
    notes_a = list_notes(db_session, c["id"], actor="analyst", actor_role="analyst")
    assert notes_a[0]["content"] == "[RESTRICTED — Sensitive note]"


def test_28_timeline_ordering_filter_and_pagination(db_session, seeded_env):
    c = _make_base_case(db_session)
    add_note(db_session, c["id"], note_type="GENERAL", content="n1", actor="admin", actor_role="admin")
    add_note(db_session, c["id"], note_type="GENERAL", content="n2", actor="admin", actor_role="admin")
    tl = get_case_timeline(db_session, c["id"], offset=0, limit=2, actor="admin", actor_role="admin")
    assert tl["total"] >= 4 and len(tl["items"]) == 2
    notes_only = get_case_timeline(db_session, c["id"], event_type="NOTE", actor="admin", actor_role="admin")
    assert all(e["event_type"] == "NOTE" for e in notes_only["items"])


# ---------------------------------------------------------------------------
# 29–33: Decisions & Resolution Guards
# ---------------------------------------------------------------------------
def test_29_30_valid_decision_and_history_retained(db_session, seeded_env):
    c = _make_base_case(db_session, risk_snapshot_id=seeded_env["risk_snap"].id)
    ev_ref = list_evidence(db_session, c["id"], actor="admin", actor_role="admin")[0]["evidence_reference"]
    d1 = record_decision(db_session, c["id"], decision="REFERRED_FOR_FURTHER_REVIEW", findings="f1", rationale="r1", supporting_evidence_references=[ev_ref], requires_follow_up=True, follow_up_summary="Verify KYC", actor="admin", actor_role="admin")
    d2 = record_decision(db_session, c["id"], decision="SUSPICIOUS_ACTIVITY_IDENTIFIED", findings="f2", rationale="r2", supporting_evidence_references=[ev_ref], actor="admin", actor_role="admin")
    all_d = list_decisions(db_session, c["id"], actor="admin", actor_role="admin")
    assert len(all_d) == 2 and all_d[0]["id"] == d1["id"] and all_d[1]["id"] == d2["id"]


def test_31_resolution_requires_findings_and_rationale(db_session, seeded_env):
    c = _make_base_case(db_session)
    with pytest.raises(ValidationFailedError):
        record_decision(db_session, c["id"], decision="INCONCLUSIVE", findings="  ", rationale="r", no_evidence_reason="none", actor="admin", actor_role="admin")
    with pytest.raises(ValidationFailedError):
        record_decision(db_session, c["id"], decision="INCONCLUSIVE", findings="f", rationale="  ", no_evidence_reason="none", actor="admin", actor_role="admin")


def test_32_supporting_evidence_requirement_enforced(db_session, seeded_env):
    c = _make_base_case(db_session)
    with pytest.raises(ValidationFailedError) as exc:
        record_decision(db_session, c["id"], decision="NO_ISSUE_IDENTIFIED", findings="f", rationale="r", actor="admin", actor_role="admin")
    assert exc.value.error_code == "supporting_evidence_required"
    with pytest.raises(ValidationFailedError):
        record_decision(db_session, c["id"], decision="NO_ISSUE_IDENTIFIED", findings="f", rationale="r", supporting_evidence_references=["EVD-999999"], actor="admin", actor_role="admin")


def test_33_no_automatic_or_confirmed_fraud_decision(db_session, seeded_env):
    c = _make_base_case(db_session, risk_snapshot_id=seeded_env["risk_snap"].id)
    assert c["status"] == "OPEN" and c["closure_outcome"] is None
    with pytest.raises(ValidationFailedError):
        record_decision(db_session, c["id"], decision="CONFIRMED_FRAUD", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")


# ---------------------------------------------------------------------------
# 34–38: API RBAC, Horizontal Access, Audit & Atomicity
# ---------------------------------------------------------------------------
def test_34_35_36_api_analyst_admin_and_horizontal_access(client, db_session, seeded_env, admin_headers, analyst_headers):
    a2h = _analyst2_headers()
    # Admin creates case assigned to analyst
    r = client.post("/api/v1/cases", headers=admin_headers, json={
        "customer_id": "CUST-1001", "title": "API Case", "description": "Created via API",
        "case_type": "RISK_REVIEW", "priority": "CRITICAL", "initial_rationale": "High risk",
        "assigned_to": "analyst", "risk_snapshot_id": seeded_env["risk_snap"].id,
    })
    assert r.status_code == 201
    cid = r.json()["id"]

    # Assigned analyst can read & work
    assert client.get(f"/api/v1/cases/{cid}", headers=analyst_headers).status_code == 200
    assert client.post(f"/api/v1/cases/{cid}/notes", headers=analyst_headers, json={"note_type": "GENERAL", "content": "Working on case"}).status_code == 201
    assert client.post(f"/api/v1/cases/{cid}/transition", headers=analyst_headers, json={"new_status": "IN_PROGRESS", "reason": "Started"}).status_code == 200

    # Horizontal access: analyst2 CANNOT view or mutate analyst's assigned case
    assert client.get(f"/api/v1/cases/{cid}", headers=a2h).status_code == 403
    assert client.post(f"/api/v1/cases/{cid}/notes", headers=a2h, json={"note_type": "GENERAL", "content": "Intrusion"}).status_code == 403

    # Admin can view everything & hit dashboard/queues/workload/sla/users
    assert client.get("/api/v1/cases/dashboard/summary", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/cases/sla/summary", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/cases/workload", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/cases/users", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/cases/queues/my", headers=analyst_headers).json()["total"] == 1
    assert client.get("/api/v1/cases/queues/unassigned", headers=analyst_headers).json()["total"] == 0
    assert client.get("/api/v1/cases/queues/team", headers=admin_headers).json()["total"] == 1


def test_37_audit_records_written(db_session, seeded_env):
    c = _make_base_case(db_session, risk_snapshot_id=seeded_env["risk_snap"].id)
    update_case(db_session, c["id"], priority="CRITICAL", actor="admin", actor_role="admin")
    assign_case(db_session, c["id"], assignee="analyst", reason="t", actor="admin", actor_role="admin")
    n = add_note(db_session, c["id"], note_type="GENERAL", content="ok", actor="admin", actor_role="admin")
    correct_note(db_session, c["id"], n["id"], new_content="ok2", correction_reason="typo", actor="admin", actor_role="admin")
    add_evidence(db_session, c["id"], evidence_type="LOGIN_ACTIVITY", title="l", description="d", source_type="login_events", source_reference=seeded_env["login_ev"].event_id, actor="admin", actor_role="admin")
    ev_ref = list_evidence(db_session, c["id"], actor="admin", actor_role="admin")[0]["evidence_reference"]
    record_decision(db_session, c["id"], decision="NO_ISSUE_IDENTIFIED", findings="f", rationale="r", supporting_evidence_references=[ev_ref], actor="admin", actor_role="admin")
    transition_case_status(db_session, c["id"], new_status="ESCALATED", reason="esc", actor="admin", actor_role="admin")
    transition_case_status(db_session, c["id"], new_status="RESOLVED", reason="res", actor="admin", actor_role="admin")
    transition_case_status(db_session, c["id"], new_status="CLOSED", reason="cls", closure_outcome="NO_ISSUE_IDENTIFIED", closure_summary="done", actor="admin", actor_role="admin")
    reopen_case(db_session, c["id"], reason="new alert", actor="admin", actor_role="admin")
    unassign_case(db_session, c["id"], reason="un", actor="admin", actor_role="admin")

    actions = set(db_session.execute(select(AuditLog.action)).scalars().all())
    for expected in [
        "CASE_CREATED", "CASE_UPDATED", "CASE_REASSIGNED", "CASE_UNASSIGNED",
        "CASE_ESCALATED", "CASE_NOTE_ADDED", "CASE_NOTE_CORRECTED",
        "CASE_EVIDENCE_ADDED", "CASE_DECISION_RECORDED", "CASE_RESOLVED",
        "CASE_CLOSED", "CASE_REOPENED",
    ]:
        assert expected in actions, f"Missing audit action: {expected}"


def test_38_failed_transition_does_not_partially_persist(db_session, seeded_env):
    c = _make_base_case(db_session)
    with pytest.raises(ValidationFailedError):
        transition_case_status(db_session, c["id"], new_status="RESOLVED", reason="no decision", actor="admin", actor_role="admin")
    reloaded = db_session.get(InvestigationCase, c["id"])
    assert reloaded.status == "OPEN" and reloaded.version_number == 1
    assert db_session.scalar(select(func.count()).select_from(InvestigationStatusHistory).where(InvestigationStatusHistory.case_id == c["id"])) == 1


# ---------------------------------------------------------------------------
# 39–45: DB Safety, SLA, Filters, Pagination, Workload & N+1
# ---------------------------------------------------------------------------
def test_39_40_existing_data_preserved_and_repeat_init_safe(db_engine, db_session, seeded_env):
    cust_before = db_session.scalar(select(func.count()).select_from(Customer))
    init_database(target_engine=db_engine, seed_users=True)
    init_database(target_engine=db_engine, seed_users=True)
    assert db_session.scalar(select(func.count()).select_from(Customer)) == cust_before
    tables = set(inspect(db_engine).get_table_names())
    assert "investigation_cases" in tables and "investigation_case_decisions" in tables


def test_41_sla_calculations_overdue_and_on_track(db_session, seeded_env):
    c = _make_base_case(db_session, priority="CRITICAL")
    assert c["sla"]["target_hours"] == 4 and c["sla"]["sla_status"] == "ON_TRACK"
    # Force due_at into the past to verify OVERDUE detection
    obj = db_session.get(InvestigationCase, c["id"])
    obj.due_at = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    db_session.commit()
    detail = get_case_detail(db_session, c["id"], actor="admin", actor_role="admin")
    assert detail["sla"]["is_overdue"] is True and detail["sla"]["sla_status"] == "OVERDUE"
    sla_sum = get_sla_summary(db_session, actor="admin", actor_role="admin")
    assert sla_sum["overdue_active"] == 1


def test_42_43_queue_filters_and_stable_pagination(db_session, seeded_env):
    for i, (cid, prio) in enumerate([("CUST-1001", "CRITICAL"), ("CUST-1002", "HIGH"), ("CUST-1003", "LOW"), ("CUST-1004", "MEDIUM")]):
        _make_base_case(db_session, customer_id=cid, priority=prio, title=f"Case {i}")
    assert list_cases(db_session, priority="CRITICAL", actor="admin", actor_role="admin")["total"] == 1
    assert list_cases(db_session, search="CUST-1002", actor="admin", actor_role="admin")["total"] == 1
    p1 = list_cases(db_session, offset=0, limit=2, actor="admin", actor_role="admin")
    p2 = list_cases(db_session, offset=2, limit=2, actor="admin", actor_role="admin")
    assert p1["total"] == 4 and len(p1["items"]) == 2 and len(p2["items"]) == 2
    assert p1["items"][0]["priority"] == "CRITICAL"
    assert set(x["id"] for x in p1["items"]).isdisjoint(set(x["id"] for x in p2["items"]))


def test_44_workload_aggregates_correct(db_session, seeded_env):
    _make_base_case(db_session, customer_id="CUST-1001", priority="CRITICAL", assigned_to="analyst")
    _make_base_case(db_session, customer_id="CUST-1002", priority="HIGH", assigned_to="analyst")
    _make_base_case(db_session, customer_id="CUST-1003", priority="LOW", assigned_to=None)
    wl = get_workload_summary(db_session, actor="admin", actor_role="admin")
    a_row = next(r for r in wl["assignees"] if r["username"] == "analyst")
    assert a_row["total_active"] == 2 and a_row["CRITICAL"] == 1 and a_row["HIGH"] == 1
    assert wl["unassigned"]["total_active"] == 1


def test_45_list_cases_no_linear_n_plus_one_selects(db_engine, db_session, seeded_env):
    for idx in range(15):
        _make_base_case(
            db_session,
            customer_id=f"CUST-{1001 + idx}",
            priority="MEDIUM",
            risk_snapshot_id=seeded_env["risk_snap"].id if idx == 0 else None,
        )
    q_count = 0

    def _cnt(_c, _cur, stmt, _p, _ctx, _em):
        nonlocal q_count
        if stmt.lstrip().upper().startswith("SELECT"):
            q_count += 1

    event.listen(db_engine, "before_cursor_execute", _cnt)
    try:
        res = list_cases(db_session, limit=50, actor="admin", actor_role="admin")
    finally:
        event.remove(db_engine, "before_cursor_execute", _cnt)
    assert res["total"] == 15
    assert q_count <= 6, f"Expected O(1) batched SELECTs (<=6), got {q_count}"


# ---------------------------------------------------------------------------
# Prompt 07.1 Final Audit Regression Tests
# ---------------------------------------------------------------------------
def test_46_cross_customer_device_evidence_rejected(db_session, seeded_env):
    other_dev = db_session.execute(select(Device).where(Device.customer_id != "CUST-1001").limit(1)).scalar_one()
    c = _make_base_case(db_session, customer_id="CUST-1001")
    with pytest.raises(ValidationFailedError) as exc:
        add_evidence(
            db_session, c["id"], evidence_type="DEVICE_ACTIVITY", title="Wrong device", description="d",
            source_type="devices", source_reference=other_dev.device_id, actor="admin", actor_role="admin",
        )
    assert exc.value.error_code == "unrelated_device_evidence"


def test_47_mismatched_assessment_snapshot_cutoffs_rejected(db_session, seeded_env):
    generate_features_batch(db_session, as_of="2026-09-30T23:59:59Z")
    score_batch(db_session, as_of="2026-09-30T23:59:59Z")
    rs_sep = db_session.execute(
        select(RiskSnapshot).where(RiskSnapshot.customer_id == "CUST-1002", RiskSnapshot.as_of == "2026-09-30T23:59:59Z").limit(1)
    ).scalar_one()
    fs_oct = db_session.execute(
        select(FeatureSnapshot).where(FeatureSnapshot.customer_id == "CUST-1002", FeatureSnapshot.as_of == "2026-10-31T23:59:59Z").limit(1)
    ).scalar_one()
    with pytest.raises(ValidationFailedError) as exc:
        _make_base_case(db_session, customer_id="CUST-1002", risk_snapshot_id=rs_sep.id, feature_snapshot_id=fs_oct.id)
    assert exc.value.error_code == "incompatible_assessment_snapshots"


def test_48_invalid_date_filters_and_captured_at_return_422(client, db_session, seeded_env, admin_headers):
    r = client.get("/api/v1/cases?date_from=not-a-timestamp", headers=admin_headers)
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "invalid_timestamp"
    c = _make_base_case(db_session)
    with pytest.raises(ValidationFailedError) as exc:
        add_evidence(
            db_session, c["id"], evidence_type="EXTERNAL_REFERENCE", title="Ext", description="d",
            source_type="external", source_reference="EXT-1", captured_at="bad-ts", actor="admin", actor_role="admin",
        )
    assert exc.value.error_code == "invalid_timestamp"


def test_49_closed_case_blocks_notes_evidence_decisions_until_reopened(db_session, seeded_env):
    c = _make_base_case(db_session)
    record_decision(db_session, c["id"], decision="NO_ISSUE_IDENTIFIED", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")
    transition_case_status(db_session, c["id"], new_status="CLOSED", reason="done", closure_outcome="NO_ISSUE_IDENTIFIED", closure_summary="closed", actor="admin", actor_role="admin")
    with pytest.raises(ValidationFailedError) as e1:
        add_note(db_session, c["id"], note_type="GENERAL", content="post close", actor="admin", actor_role="admin")
    assert e1.value.error_code == "case_is_closed"
    with pytest.raises(ValidationFailedError) as e2:
        add_evidence(db_session, c["id"], evidence_type="EXTERNAL_REFERENCE", title="t", description="d", source_type="ext", source_reference="R-1", actor="admin", actor_role="admin")
    assert e2.value.error_code == "case_is_closed"
    with pytest.raises(ValidationFailedError) as e3:
        record_decision(db_session, c["id"], decision="INCONCLUSIVE", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")
    assert e3.value.error_code == "case_is_closed"


def test_50_external_evidence_marked_unverified_and_metadata_sanitized(db_session, seeded_env):
    c = _make_base_case(db_session)
    ev = add_evidence(
        db_session, c["id"], evidence_type="EXTERNAL_REFERENCE", title="Ticket", description="External ref",
        source_type="ticket", source_reference="EXT-TKT-42",
        metadata={"password": "secret-should-be-redacted", "ticket_ref": "EXT-TKT-42"},
        actor="admin", actor_role="admin",
    )
    assert ev["metadata"]["resolution"]["external_content_verified"] is False
    assert "secret-should-be-redacted" not in str(ev["metadata"])


def test_51_audit_failure_rolls_back_all_case_mutations(db_session, seeded_env, monkeypatch):
    c = _make_base_case(db_session, assigned_to="analyst")
    def _boom(*_a, **_kw):
        raise RuntimeError("forced audit error")
    monkeypatch.setattr("app.services.case_service.record_audit", _boom)

    with pytest.raises(RuntimeError):
        update_case(db_session, c["id"], title="Should rollback", actor="admin", actor_role="admin")
    assert db_session.get(InvestigationCase, c["id"]).title != "Should rollback"

    with pytest.raises(RuntimeError):
        transition_case_status(db_session, c["id"], new_status="IN_PROGRESS", reason="r", actor="admin", actor_role="admin")
    assert db_session.get(InvestigationCase, c["id"]).status == "OPEN"

    with pytest.raises(RuntimeError):
        assign_case(db_session, c["id"], assignee="analyst2", reason="r", actor="admin", actor_role="admin")
    assert db_session.get(InvestigationCase, c["id"]).assigned_to == "analyst"

    with pytest.raises(RuntimeError):
        add_note(db_session, c["id"], note_type="GENERAL", content="Should rollback", actor="admin", actor_role="admin")
    assert db_session.scalar(select(func.count()).select_from(InvestigationNote).where(InvestigationNote.case_id == c["id"])) == 0

    with pytest.raises(RuntimeError):
        add_evidence(db_session, c["id"], evidence_type="EXTERNAL_REFERENCE", title="t", description="d", source_type="ext", source_reference="X-1", actor="admin", actor_role="admin")
    assert db_session.scalar(select(func.count()).select_from(InvestigationEvidence).where(InvestigationEvidence.case_id == c["id"])) == 0

    with pytest.raises(RuntimeError):
        record_decision(db_session, c["id"], decision="INCONCLUSIVE", findings="f", rationale="r", no_evidence_reason="n", actor="admin", actor_role="admin")
    assert db_session.scalar(select(func.count()).select_from(InvestigationDecision).where(InvestigationDecision.case_id == c["id"])) == 0


def test_52_dual_session_optimistic_concurrency_on_file_db(tmp_path):
    from sqlalchemy.orm import Session
    from app.database.connection import create_db_engine
    from pathlib import Path
    eng = create_db_engine(f"sqlite:///{(tmp_path / 'conc.db').as_posix()}")
    try:
        init_database(target_engine=eng, seed_users=True)
        with Session(eng) as s:
            run_ingestion(s, source_dir=Path("data/raw"), export_artifacts=False)
            c = _make_base_case(s, customer_id="CUST-1001")
            cid = c["id"]
        with Session(eng) as s1, Session(eng) as s2:
            update_case(s1, cid, title="Writer 1", expected_version=1, actor="admin", actor_role="admin")
            with pytest.raises(ConflictError) as exc:
                update_case(s2, cid, title="Writer 2", expected_version=1, actor="admin", actor_role="admin")
            assert exc.value.error_code == "case_version_conflict"
        with Session(eng) as s3:
            assert s3.get(InvestigationCase, cid).title == "Writer 1"
            assert s3.get(InvestigationCase, cid).version_number == 2
    finally:
        eng.dispose()

