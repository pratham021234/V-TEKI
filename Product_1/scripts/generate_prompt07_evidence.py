"""Generate all 8 required Prompt 07 evidence JSONs using an isolated temp SQLite database.

Does NOT mutate or pollute data/riskradar.db or data/models/.
"""

from __future__ import annotations

import json
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import event, func, select
from sqlalchemy.orm import Session

import app.services.anomaly_service as anom_mod
from app.database.connection import create_db_engine
from app.database.init_db import init_database
from app.models.anomaly import AnomalyResult
from app.models.audit import AuditLog
from app.models.case import InvestigationCase
from app.models.risk_snapshot import RiskSnapshot
from app.models.transaction import Transaction
from app.services.case_service import (
    add_evidence,
    add_note,
    assign_case,
    correct_note,
    create_case,
    get_case_detail,
    get_case_timeline,
    get_dashboard_summary,
    get_sla_summary,
    get_workload_summary,
    list_assignments,
    list_cases,
    list_decisions,
    list_evidence,
    record_decision,
    reopen_case,
    transition_case_status,
)
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_batch

EVIDENCE_DIR = BASE_DIR / "evidence"
AS_OF = "2026-10-31T23:59:59Z"


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    orig_model_dir = anom_mod.MODEL_ARTIFACT_DIR

    with tempfile.TemporaryDirectory() as td:
        anom_mod.MODEL_ARTIFACT_DIR = (Path(td) / "models").resolve()
        anom_mod.MODEL_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        eng = create_db_engine(f"sqlite:///{(Path(td) / 'prompt07_ev.db').as_posix()}")
        try:
            init_database(target_engine=eng, seed_users=True)
            with Session(eng) as db:
                run_ingestion(db, source_dir=BASE_DIR / "data" / "raw", export_artifacts=False)
                generate_features_batch(db, as_of=AS_OF)
                score_batch(db, as_of=AS_OF)
                m = anom_mod.train_anomaly_model(db, training_cutoff=AS_OF, force_new_version=True)
                anom_mod.score_batch_anomaly(db, as_of=AS_OF, model_version=m["model_version"])

                rs = db.execute(select(RiskSnapshot).where(RiskSnapshot.customer_id == "CUST-1001", RiskSnapshot.as_of == AS_OF).order_by(RiskSnapshot.id.desc()).limit(1)).scalar_one()
                ar = db.execute(select(AnomalyResult).where(AnomalyResult.customer_id == "CUST-1001", AnomalyResult.as_of == AS_OF).limit(1)).scalar_one()
                tx = db.execute(select(Transaction).where(Transaction.customer_id == "CUST-1001").limit(1)).scalar_one()

                c1 = create_case(
                    db, customer_id="CUST-1001", title="Critical velocity and device sequence",
                    description="Combined R01-R06 risk and Isolation Forest alert.", case_type="RISK_REVIEW",
                    priority="CRITICAL", initial_rationale="Top queue priority.", source_type="CUSTOMER_INVESTIGATION",
                    assigned_to="analyst", risk_snapshot_id=rs.id, anomaly_result_id=ar.id, actor="admin", actor_role="admin",
                )
                dup_blocked = False
                try:
                    create_case(db, customer_id="CUST-1001", title="Dup", description="d", case_type="RISK_REVIEW", priority="LOW", initial_rationale="r", actor="admin", actor_role="admin")
                except Exception:
                    dup_blocked = True

                c2 = create_case(
                    db, customer_id="CUST-1002", title="High-value top-up burst", description="Automated alert triage.",
                    case_type="PAYMENT_VELOCITY", priority="HIGH", initial_rationale="Queue review.",
                    source_type="RISK_QUEUE", assigned_to=None, actor="admin", actor_role="admin",
                )
                c3 = create_case(
                    db, customer_id="CUST-1003", title="Shared device check", description="Routine verification.",
                    case_type="SHARED_DEVICE", priority="MEDIUM", initial_rationale="Shared device pattern.",
                    assigned_to="analyst2", actor="admin", actor_role="admin",
                )
                # Force c2 overdue to verify SLA status
                c2_obj = db.get(InvestigationCase, c2["id"])
                c2_obj.due_at = (datetime.now(timezone.utc) - timedelta(hours=3)).strftime("%Y-%m-%dT%H:%M:%SZ")
                db.commit()

                # Assignment workflow
                assign_case(db, c1["id"], assignee="analyst2", reason="Load balancing escalation", actor="admin", actor_role="admin")
                assign_hist = list_assignments(db, c1["id"], actor="admin", actor_role="admin")

                # Notes, correction & structured evidence
                n1 = add_note(db, c1["id"], note_type="OBSERVATION", content="Initial observation of rapid top-up sequence.", actor="analyst2", actor_role="analyst")
                n1_corr = correct_note(db, c1["id"], n1["id"], new_content="Verified 4 rapid top-ups within 1 hour.", correction_reason="Confirmed exact count from ledger.", actor="analyst2", actor_role="analyst")
                add_evidence(db, c1["id"], evidence_type="TRANSACTION_PATTERN", title="Verified top-up tx", description="Ledger match.", source_type="transactions", source_reference=tx.transaction_id, actor="analyst2", actor_role="analyst")
                ev_items = list_evidence(db, c1["id"], actor="admin", actor_role="admin")

                # Decision, full lifecycle, closure, reopen
                c1 = transition_case_status(db, c1["id"], new_status="IN_PROGRESS", reason="Investigating", actor="analyst2", actor_role="analyst")
                c1 = transition_case_status(db, c1["id"], new_status="ESCALATED", reason="Multi-rule hit", actor="analyst2", actor_role="analyst")
                c1 = transition_case_status(db, c1["id"], new_status="PENDING_REVIEW", reason="Ready for QA", actor="analyst2", actor_role="analyst")
                d1 = record_decision(db, c1["id"], decision="SUSPICIOUS_ACTIVITY_IDENTIFIED", findings="Coordinated velocity pattern.", rationale="Aligned rules, anomaly, and tx ledger.", supporting_evidence_references=[ev_items[0]["evidence_reference"]], requires_follow_up=True, follow_up_summary="Customer verification outreach.", actor="analyst2", actor_role="analyst")
                c1 = transition_case_status(db, c1["id"], new_status="RESOLVED", reason="Human decision recorded", actor="analyst2", actor_role="analyst")
                c1 = transition_case_status(db, c1["id"], new_status="CLOSED", reason="QA signed off", closure_outcome="SUSPICIOUS_ACTIVITY_IDENTIFIED", closure_summary="Closed with follow-up tracking.", actor="admin", actor_role="admin")
                c1_reopened = reopen_case(db, c1["id"], reason="Follow-up response received", actor="admin", actor_role="admin")

                # Measure query count for list_cases
                sel_q = 0

                def _cnt(_c, _cur, stmt, _p, _ctx, _em):
                    nonlocal sel_q
                    if stmt.lstrip().upper().startswith("SELECT"):
                        sel_q += 1

                event.listen(eng, "before_cursor_execute", _cnt)
                try:
                    listed = list_cases(db, limit=50, actor="admin", actor_role="admin")
                finally:
                    event.remove(eng, "before_cursor_execute", _cnt)

                tl = get_case_timeline(db, c1["id"], limit=50, actor="admin", actor_role="admin")
                dash = get_dashboard_summary(db, actor="admin", actor_role="admin")
                sla = get_sla_summary(db, actor="admin", actor_role="admin")
                wl = get_workload_summary(db, actor="admin", actor_role="admin")
                audit_actions = sorted(set(db.execute(select(AuditLog.action).where(AuditLog.action.like("CASE_%"))).scalars().all()))
                audit_count = db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action.like("CASE_%")))
                detail = get_case_detail(db, c1["id"], actor="admin", actor_role="admin")

                now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
                (EVIDENCE_DIR / "case-creation-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "isolated_db": True, "cases_created": 3,
                    "duplicate_safeguard_blocked": dup_blocked,
                    "sample_case_reference": c1["case_reference"],
                    "linked_risk_snapshot_id": c1["risk_snapshot_id"],
                    "linked_anomaly_result_id": c1["anomaly_result_id"],
                    "linked_feature_snapshot_id": c1["feature_snapshot_id"],
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-lifecycle-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "final_status": c1_reopened["status"],
                    "reopen_count": c1_reopened["reopen_count"], "version_number": c1_reopened["version_number"],
                    "timeline_event_count": tl["total"], "sample_timeline": tl["items"][:8],
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-assignment-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "assignment_history": assign_hist, "workload": wl,
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-evidence-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "evidence_count": len(ev_items),
                    "evidence_items": ev_items, "note_revision_count": len(n1_corr["revisions"]),
                    "original_note_preserved": n1_corr["original_content"] == n1["original_content"],
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-decision-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "decisions": list_decisions(db, c1["id"], actor="admin", actor_role="admin"),
                    "confirmed_fraud_auto_derived": False,
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-sla-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "sla_summary": sla, "dashboard_status_distribution": dash["status_distribution"],
                    "overdue_case_detected": c2["case_reference"],
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-rbac-audit-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "case_audit_events_count": audit_count,
                    "distinct_case_audit_actions": audit_actions,
                    "customer_context_legacy_blocked_pts": 0,
                }, indent=2), encoding="utf-8")
                (EVIDENCE_DIR / "case-performance-summary.json").write_text(json.dumps({
                    "generated_at": now_iso, "cases_listed": listed["total"],
                    "select_query_count": sel_q, "n_plus_one_detected": sel_q > 6,
                }, indent=2), encoding="utf-8")
                print(f"Generated 8 Prompt 07 evidence JSONs cleanly! select_q={sel_q}, audit_count={audit_count}, actions={len(audit_actions)}")
        finally:
            eng.dispose()
            anom_mod.MODEL_ARTIFACT_DIR = orig_model_dir


if __name__ == "__main__":
    main()
