"""Generate all 8 required Prompt 06 Isolation Forest & model comparison evidence JSON artifacts.

Outputs:
  - evidence/anomaly-training-summary.json
  - evidence/anomaly-model-metadata.json
  - evidence/anomaly-score-samples.json
  - evidence/anomaly-ranking-summary.json
  - evidence/model-comparison-summary.json
  - evidence/model-disagreement-analysis.json
  - evidence/anomaly-temporal-check.json
  - evidence/anomaly-performance.json
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from sqlalchemy import event
from sqlalchemy.orm import Session

from app.database.connection import create_db_engine
from app.database.init_db import init_database
from app.models.reviewed_outcome import ReviewedOutcome
from app.services.anomaly_service import (
    compare_persisted_models,
    get_anomaly_explanation,
    get_anomaly_queue,
    score_batch_anomaly,
    train_anomaly_model,
)
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion

EVIDENCE_DIR = BASE_DIR / "evidence"
AS_OF = "2026-10-31T23:59:59Z"


def main() -> None:
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    init_database(seed_users=False)
    db_file = BASE_DIR / "data" / "riskradar.db"
    eng = create_db_engine(f"sqlite:///{db_file.as_posix()}")

    with Session(eng) as db:
        train_res = train_anomaly_model(
            db,
            training_cutoff=AS_OF,
            contamination=0.05,
            n_estimators=200,
            random_state=42,
            force_new_version=False,
            actor="prompt06-evidence",
            actor_role="admin",
        )
        mv = train_res["model_version"]

        select_q = 0

        def _cnt(_c, _cur, stmt, _p, _ctx, _em):
            nonlocal select_q
            if stmt.lstrip().upper().startswith("SELECT"):
                select_q += 1

        event.listen(eng, "before_cursor_execute", _cnt)
        try:
            batch_first = score_batch_anomaly(db, as_of=AS_OF, model_version=mv, actor="prompt06-evidence", actor_role="admin")
        finally:
            event.remove(eng, "before_cursor_execute", _cnt)
        batch_repeat = score_batch_anomaly(db, as_of=AS_OF, model_version=mv, actor="prompt06-evidence", actor_role="admin")

        q_top = get_anomaly_queue(db, as_of=AS_OF, model_version=mv, limit=20)
        samples = {}
        for cid in ["CUST-1001", "CUST-1049", "CUST-1059", "CUST-1079"]:
            samples[cid] = get_anomaly_explanation(db, cid, as_of=AS_OF, model_version=mv)

        comp = compare_persisted_models(
            db,
            as_of=AS_OF,
            model_version=mv,
            rule_method_version="risk-rules-v1.0-p05",
            top_k=20,
            include_retrospective=True,
            actor="prompt06-evidence",
            actor_role="admin",
        )
    eng.dispose()

    # Isolated temporal/label leakage proof for Isolation Forest training (isolated model dir too!)
    import app.services.anomaly_service as _anom_mod
    orig_model_dir = _anom_mod.MODEL_ARTIFACT_DIR
    with tempfile.TemporaryDirectory() as td:
        _anom_mod.MODEL_ARTIFACT_DIR = (Path(td) / "models").resolve()
        _anom_mod.MODEL_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
        try:
            t_eng = create_db_engine(f"sqlite:///{(Path(td) / 'iso_tl.db').as_posix()}")
            init_database(target_engine=t_eng, seed_users=False)
            with Session(t_eng) as s:
                run_ingestion(s, source_dir=BASE_DIR / "data" / "raw", export_artifacts=False)
                generate_features_batch(s, as_of=AS_OF)
                m_before = train_anomaly_model(s, training_cutoff=AS_OF, force_new_version=True)
                for rev in s.query(ReviewedOutcome).all():
                    rev.outcome = "confirmed_fraud"
                s.commit()
                m_after = train_anomaly_model(s, training_cutoff=AS_OF, force_new_version=True)
                temporal_ok = (
                    m_before["score_min_ref"] == m_after["score_min_ref"]
                    and m_before["score_max_ref"] == m_after["score_max_ref"]
                    and m_before["training_population_size"] == m_after["training_population_size"]
                )
            t_eng.dispose()
        finally:
            _anom_mod.MODEL_ARTIFACT_DIR = orig_model_dir

    disagreement_groups = {
        "agreement_sample": [r for r in comp["comparisons"] if r["agreement_group"] == "agreement"][:10],
        "rule_only_sample": [r for r in comp["comparisons"] if r["agreement_group"] == "rule_only"][:10],
        "anomaly_only_sample": [r for r in comp["comparisons"] if r["agreement_group"] == "anomaly_only"][:10],
    }

    (EVIDENCE_DIR / "anomaly-training-summary.json").write_text(json.dumps(train_res, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "anomaly-model-metadata.json").write_text(json.dumps(comp["model_metadata"], indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "anomaly-score-samples.json").write_text(json.dumps(samples, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "anomaly-ranking-summary.json").write_text(json.dumps(q_top, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "model-comparison-summary.json").write_text(
        json.dumps(
            {
                "as_of": comp["as_of"],
                "rule_method_version": comp["rule_method_version"],
                "anomaly_model_version": comp["model_metadata"]["model_version"],
                "eligible_customers": comp["eligible_customers"],
                "metrics": comp["metrics"],
                "agreement_distribution": comp["agreement_distribution"],
                "retrospective_analysis": comp["retrospective_analysis"],
                "guidance": comp["guidance"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "model-disagreement-analysis.json").write_text(json.dumps(disagreement_groups, indent=2), encoding="utf-8")
    (EVIDENCE_DIR / "anomaly-temporal-check.json").write_text(
        json.dumps(
            {
                "training_cutoff": AS_OF,
                "score_min_ref_before": m_before["score_min_ref"],
                "score_min_ref_after_label_flip": m_after["score_min_ref"],
                "score_max_ref_before": m_before["score_max_ref"],
                "score_max_ref_after_label_flip": m_after["score_max_ref"],
                "reviewed_outcomes_excluded": True,
                "result": "PASS" if temporal_ok else "FAIL",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (EVIDENCE_DIR / "anomaly-performance.json").write_text(
        json.dumps(
            {
                "training_elapsed_ms": train_res["elapsed_ms"],
                "training_population_size": train_res["training_population_size"],
                "batch_first_elapsed_ms": batch_first["elapsed_ms"],
                "batch_first_select_queries": select_q,
                "batch_repeat_elapsed_ms": batch_repeat["elapsed_ms"],
                "batch_repeat_reused": batch_repeat["idempotent_reused"],
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    print("TRAIN:", mv, "pop=", train_res["training_population_size"], "ms=", train_res["elapsed_ms"])
    print("BATCH:", batch_first, "select_q=", select_q)
    print("REPEAT:", batch_repeat)
    print("COMPARE:", json.dumps(comp["metrics"]), json.dumps(comp["agreement_distribution"]))
    print("TEMPORAL_OK:", temporal_ok)


if __name__ == "__main__":
    main()
