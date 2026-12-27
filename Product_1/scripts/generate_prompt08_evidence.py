"""Generate all Prompt 08 evidence JSONs into evidence/prompt08/ on an isolated temp DB."""

from __future__ import annotations

import json
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import event, select
from sqlalchemy.orm import Session

import app.services.anomaly_service as anom_mod
from app.database.connection import create_db_engine
from app.database.init_db import init_database
from app.models.case import InvestigationCase
from app.models.risk_snapshot import RiskSnapshot
from app.services.analytics_service import (
    get_executive_overview,
    get_investigation_analytics,
    get_live_methodology_payload,
    get_risk_distribution_analytics,
    get_risk_reasons_analytics,
    get_sla_analytics,
)
from app.services.case_service import create_case, record_decision, transition_case_status
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_batch

OUT_DIR = BASE_DIR / "evidence" / "prompt08"
AS_OF_PREV = "2026-09-30T23:59:59Z"
AS_OF = "2026-10-31T23:59:59Z"


def _timed(eng, fn):
    cnt = 0

    def _c(_conn, _cur, stmt, _p, _ctx, _em):
        nonlocal cnt
        if stmt.lstrip().upper().startswith("SELECT"):
            cnt += 1

    event.listen(eng, "before_cursor_execute", _c)
    t0 = time.perf_counter()
    try:
        res = fn()
    finally:
        event.remove(eng, "before_cursor_execute", _c)
    return res, round((time.perf_counter() - t0) * 1000.0, 2), cnt


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    orig_dir = anom_mod.MODEL_ARTIFACT_DIR

    with tempfile.TemporaryDirectory() as td:
        anom_mod.MODEL_ARTIFACT_DIR = (Path(td) / "models").resolve()
        anom_mod.MODEL_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        eng = create_db_engine(f"sqlite:///{(Path(td) / 'p08_ev.db').as_posix()}")
        try:
            init_database(target_engine=eng, seed_users=True)
            with Session(eng) as db:
                run_ingestion(db, source_dir=BASE_DIR / "data" / "raw", export_artifacts=False)
                generate_features_batch(db, as_of=AS_OF_PREV)
                score_batch(db, as_of=AS_OF_PREV)
                generate_features_batch(db, as_of=AS_OF)
                score_batch(db, as_of=AS_OF)
                anom_mod.train_anomaly_model(db, training_cutoff=AS_OF, force_new_version=True)

                rs1 = db.execute(select(RiskSnapshot).where(RiskSnapshot.customer_id == "CUST-1001", RiskSnapshot.as_of == AS_OF).limit(1)).scalar_one()
                c1 = create_case(db, customer_id="CUST-1001", title="Critical alert triage", description="Prompt 08 evidence case.", case_type="RISK_REVIEW", priority="CRITICAL", initial_rationale="Queue top.", assigned_to="analyst", risk_snapshot_id=rs1.id, actor="admin", actor_role="admin")
                c2 = create_case(db, customer_id="CUST-1002", title="High top-up burst", description="Evidence case 2.", case_type="PAYMENT_VELOCITY", priority="HIGH", initial_rationale="Queue review.", assigned_to=None, actor="admin", actor_role="admin")
                db.get(InvestigationCase, c2["id"]).due_at = (datetime.now(timezone.utc) - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
                db.commit()
                record_decision(db, c1["id"], decision="SUSPICIOUS_ACTIVITY_IDENTIFIED", findings="Verified burst", rationale="Multiple rules", no_evidence_reason="Summary in case", actor="analyst", actor_role="analyst")
                transition_case_status(db, c1["id"], new_status="IN_PROGRESS", reason="Start", actor="analyst", actor_role="analyst")
                transition_case_status(db, c1["id"], new_status="RESOLVED", reason="Done", actor="analyst", actor_role="analyst")

                ov, ov_ms, ov_q = _timed(eng, lambda: get_executive_overview(db, as_of=AS_OF, actor="admin", actor_role="admin"))
                rd, rd_ms, rd_q = _timed(eng, lambda: get_risk_distribution_analytics(db, as_of=AS_OF))
                rr, rr_ms, rr_q = _timed(eng, lambda: get_risk_reasons_analytics(db, as_of=AS_OF))
                ia, ia_ms, ia_q = _timed(eng, lambda: get_investigation_analytics(db, actor="admin", actor_role="admin"))
                sl, sl_ms, sl_q = _timed(eng, lambda: get_sla_analytics(db, actor="admin", actor_role="admin"))
                meth = get_live_methodology_payload(db)

                (OUT_DIR / "executive-overview.json").write_text(json.dumps(ov, indent=2), encoding="utf-8")
                (OUT_DIR / "risk-distribution.json").write_text(json.dumps(rd, indent=2), encoding="utf-8")
                (OUT_DIR / "risk-reasons.json").write_text(json.dumps(rr, indent=2), encoding="utf-8")
                (OUT_DIR / "investigation-analytics.json").write_text(json.dumps(ia, indent=2), encoding="utf-8")
                (OUT_DIR / "sla-analytics.json").write_text(json.dumps(sl, indent=2), encoding="utf-8")
                (OUT_DIR / "methodology-registry.json").write_text(json.dumps(meth, indent=2), encoding="utf-8")
                (OUT_DIR / "prompt08-performance-summary.json").write_text(json.dumps({
                    "isolated_db": True,
                    "population_customers": rd["total_customers"],
                    "overview": {"elapsed_ms": ov_ms, "select_queries": ov_q},
                    "risk_distribution": {"elapsed_ms": rd_ms, "select_queries": rd_q},
                    "risk_reasons": {"elapsed_ms": rr_ms, "select_queries": rr_q},
                    "investigation_analytics": {"elapsed_ms": ia_ms, "select_queries": ia_q},
                    "sla_analytics": {"elapsed_ms": sl_ms, "select_queries": sl_q},
                    "n_plus_one_detected": ov_q > 30,
                }, indent=2), encoding="utf-8")
                print(f"Prompt 08 evidence generated! ov_ms={ov_ms} ov_q={ov_q} rd_q={rd_q} rr_q={rr_q} ia_q={ia_q} sl_q={sl_q}")
        finally:
            eng.dispose()
            anom_mod.MODEL_ARTIFACT_DIR = orig_dir


if __name__ == "__main__":
    main()
