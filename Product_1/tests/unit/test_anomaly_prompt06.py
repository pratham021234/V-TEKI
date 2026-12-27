"""Comprehensive Prompt 06 tests: persisted Isolation Forest training, checksums, inference, N+1, temporal isolation, comparison, and RBAC."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from sqlalchemy import event, func, select

from app.core.exceptions import ConflictError, ValidationFailedError
from app.models.anomaly import AnomalyModel, AnomalyResult
from app.models.audit import AuditLog
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import FeatureSnapshot
from app.services.anomaly_service import (
    ISOLATION_FOREST_FEATURES,
    _extract_feature_vector,
    _safe_artifact_path,
    compare_persisted_models,
    get_anomaly_explanation,
    get_anomaly_history,
    get_anomaly_queue,
    list_anomaly_models,
    score_batch_anomaly,
    score_customer_anomaly,
    train_anomaly_model,
)
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_batch


@pytest.fixture(autouse=True)
def _isolate_model_artifact_dir(tmp_path, monkeypatch):
    """Prevent pytest runs from writing to or overwriting live data/models/ artifacts."""
    isolated_dir = (tmp_path / "models").resolve()
    isolated_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.services.anomaly_service.MODEL_ARTIFACT_DIR", isolated_dir)


def test_excluded_features_and_strict_missing_invalid_rejection():
    for forbidden in ("customer_id", "device_id", "risk_score", "risk_band", "investigation_status", "outcome"):
        assert forbidden not in ISOLATION_FOREST_FEATURES

    # Missing key rejected (not silently converted to 0)
    with pytest.raises(ValidationFailedError):
        _extract_feature_vector({}, ISOLATION_FOREST_FEATURES)

    # Non-numeric / None rejected
    bad = {k: 0 for k in ISOLATION_FOREST_FEATURES}
    bad["topup_amount_24h"] = None
    with pytest.raises(ValidationFailedError):
        _extract_feature_vector(bad, ISOLATION_FOREST_FEATURES)

    bad["topup_amount_24h"] = "invalid"
    with pytest.raises(ValidationFailedError):
        _extract_feature_vector(bad, ISOLATION_FOREST_FEATURES)


def test_path_traversal_blocked():
    with pytest.raises(ValidationFailedError):
        _safe_artifact_path("../evil.joblib")
    with pytest.raises(ValidationFailedError):
        _safe_artifact_path("sub/evil.joblib")


def test_insufficient_and_empty_training_rejected(db_session):
    with pytest.raises(ValidationFailedError) as exc:
        train_anomaly_model(db_session, training_cutoff="2026-10-31T23:59:59Z")
    assert exc.value.error_code == "insufficient_training_data"


def test_full_train_reproducibility_batch_parity_n_plus_one_comparison_and_rbac(
    client, db_engine, db_session, admin_headers, analyst_headers, sample_raw_dir
):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    as_of = "2026-10-31T23:59:59Z"
    generate_features_batch(db_session, as_of=as_of)
    score_batch(db_session, as_of=as_of)

    # Analyst cannot train or score
    assert client.post("/api/v1/anomaly/train", headers=analyst_headers, json={"training_cutoff": as_of}).status_code == 403
    assert client.post("/api/v1/anomaly/score/batch", headers=analyst_headers, json={"as_of": as_of}).status_code == 403

    # Admin trains model (fixed seed 42, n_estimators=200, contamination=0.05)
    t1 = client.post("/api/v1/anomaly/train", headers=admin_headers, json={"training_cutoff": as_of, "force_new_version": True})
    assert t1.status_code == 200
    m1 = t1.json()
    assert m1["n_estimators"] == 200
    assert m1["contamination"] == 0.05
    assert m1["random_state"] == 42
    assert m1["training_population_size"] == 288
    mv1 = m1["model_version"]

    # Force a second identical-config model version -> deterministic outputs must match!
    t2 = client.post("/api/v1/anomaly/train", headers=admin_headers, json={"training_cutoff": as_of, "force_new_version": True})
    assert t2.status_code == 200
    mv2 = t2.json()["model_version"]
    assert mv2 != mv1

    # Batch inference with N+1 SELECT count check
    select_q = 0

    def _cnt(_conn, _cursor, stmt, _p, _ctx, _em):
        nonlocal select_q
        if stmt.lstrip().upper().startswith("SELECT"):
            select_q += 1

    event.listen(db_engine, "before_cursor_execute", _cnt)
    try:
        b1 = score_batch_anomaly(db_session, as_of=as_of, model_version=mv1)
    finally:
        event.remove(db_engine, "before_cursor_execute", _cnt)

    assert b1["customers_scored"] == 288
    assert select_q < 15, f"Expected O(1) SELECTs (<15), got {select_q}"

    b2 = score_batch_anomaly(db_session, as_of=as_of, model_version=mv2)
    # Reproducibility check: identical seed/data/config yields identical scores
    e1 = get_anomaly_explanation(db_session, "CUST-1001", as_of=as_of, model_version=mv1)
    e2 = get_anomaly_explanation(db_session, "CUST-1001", as_of=as_of, model_version=mv2)
    assert e1["anomaly_score"] == e2["anomaly_score"]
    assert e1["raw_decision_score"] == e2["raw_decision_score"]

    # Old model & results remain retrievable
    models = client.get("/api/v1/anomaly/models", headers=analyst_headers)
    assert models.status_code == 200
    assert models.json()["total"] >= 2

    hist = client.get("/api/v1/anomaly/CUST-1001/history", headers=analyst_headers)
    assert hist.status_code == 200
    assert hist.json()["total"] == 2

    # Queue endpoint
    q = client.get(f"/api/v1/anomaly/queue?as_of={as_of}&model_version={mv1}&limit=10", headers=analyst_headers)
    assert q.status_code == 200
    assert len(q.json()["items"]) == 10
    scores = [i["anomaly_score"] for i in q.json()["items"]]
    assert scores == sorted(scores, reverse=True)

    # Comparison endpoint (exact intersection/union * 100 formula)
    cmp_r = client.get(f"/api/v1/anomaly/comparison?as_of={as_of}&model_version={mv1}&top_k=20", headers=analyst_headers)
    assert cmp_r.status_code == 200
    cb = cmp_r.json()
    m = cb["metrics"]
    assert m["overlap_percentage"] == round(100.0 * m["intersection_count"] / m["union_count"], 2)
    assert cb["eligible_customers"] == 288
    assert cb["agreement_distribution"]["agreement"] + cb["agreement_distribution"]["rule_only"] + cb["agreement_distribution"]["anomaly_only"] + cb["agreement_distribution"]["neither"] == 288

    # Incompatible feature version rejected
    with pytest.raises(ValidationFailedError):
        score_batch_anomaly(db_session, as_of="2026-09-02T00:00:00Z", model_version=mv1)

    # Audit events logged
    assert db_session.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "anomaly_model_trained")) >= 2
    assert db_session.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == "anomaly_batch_scored")) >= 2

    # Artifact corruption check
    mrec = db_session.execute(select(AnomalyModel).where(AnomalyModel.model_version == mv1)).scalar_one()
    orig_sha = mrec.artifact_sha256
    mrec.artifact_sha256 = "0" * 64
    db_session.commit()
    with pytest.raises(ConflictError):
        score_customer_anomaly(db_session, customer_id="CUST-1001", as_of="2026-10-15T23:59:59Z", model_version=mv1)
    mrec.artifact_sha256 = orig_sha
    db_session.commit()


def test_reviewed_outcomes_and_future_snapshots_excluded_from_training(db_session, sample_raw_dir):
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    cutoff = "2026-10-31T23:59:59Z"
    generate_features_batch(db_session, as_of=cutoff)
    m1 = train_anomaly_model(db_session, training_cutoff=cutoff, force_new_version=True)

    # Mutate all reviewed_outcomes to confirmed_fraud -> retrain must produce identical min_ref/max_ref/scores!
    for rev in db_session.execute(select(ReviewedOutcome)).scalars().all():
        rev.outcome = "confirmed_fraud"
    db_session.commit()
    m2 = train_anomaly_model(db_session, training_cutoff=cutoff, force_new_version=True)
    assert m1["score_min_ref"] == m2["score_min_ref"]
    assert m1["score_max_ref"] == m2["score_max_ref"]


def test_missing_artifact_and_nonfinite_and_drive_path_rejected(db_session, sample_raw_dir):
    from app.core.exceptions import NotFoundError
    from app.services.anomaly_service import _load_validated_artifact

    with pytest.raises(ValidationFailedError):
        _safe_artifact_path("C:evil.joblib")
    with pytest.raises(ValidationFailedError):
        _safe_artifact_path("")

    bad = {k: 0 for k in ISOLATION_FOREST_FEATURES}
    bad["topup_amount_24h"] = float("nan")
    with pytest.raises(ValidationFailedError):
        _extract_feature_vector(bad, ISOLATION_FOREST_FEATURES)
    bad["topup_amount_24h"] = float("inf")
    with pytest.raises(ValidationFailedError):
        _extract_feature_vector(bad, ISOLATION_FOREST_FEATURES)

    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    generate_features_batch(db_session, as_of="2026-10-31T23:59:59Z")
    m = train_anomaly_model(db_session, training_cutoff="2026-10-31T23:59:59Z", force_new_version=True)
    mrec = db_session.execute(select(AnomalyModel).where(AnomalyModel.model_version == m["model_version"])).scalar_one()
    orig = mrec.artifact_filename
    mrec.artifact_filename = "nonexistent_audit_check.joblib"
    with pytest.raises(NotFoundError) as exc:
        _load_validated_artifact(mrec)
    assert exc.value.error_code == "model_artifact_missing"
    mrec.artifact_filename = orig


def test_db_backed_temporal_challenge_and_readonly_comparison(client, db_session, analyst_headers, sample_raw_dir):
    """Insert events + reviewed outcome strictly after historical cutoff; verify history stays unchanged while later as_of updates."""
    from decimal import Decimal
    from app.models.login_event import LoginEvent
    from app.models.transaction import Transaction
    from app.services.feature_service import generate_and_persist_features

    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    hist_as_of = "2026-10-15T23:59:59Z"
    later_as_of = "2026-10-16T03:00:00Z"
    target_cid = "CUST-1079"

    generate_features_batch(db_session, as_of=hist_as_of)
    m = train_anomaly_model(db_session, training_cutoff=hist_as_of, force_new_version=True)
    mv = m["model_version"]
    score_batch_anomaly(db_session, as_of=hist_as_of, model_version=mv)

    before_fs = db_session.execute(
        select(FeatureSnapshot).where(FeatureSnapshot.customer_id == target_cid, FeatureSnapshot.as_of == hist_as_of)
    ).scalar_one()
    before_ar = get_anomaly_explanation(db_session, target_cid, as_of=hist_as_of, model_version=mv)

    # Fetch an existing device for target_cid
    existing_login = db_session.execute(select(LoginEvent).where(LoginEvent.customer_id == target_cid).limit(1)).scalar_one()
    dev_id = existing_login.device_id

    # Insert future burst strictly AFTER hist_as_of (before later_as_of)
    for i in range(6):
        db_session.add(
            LoginEvent(
                event_id=f"EVT-AUD-TL-{i}",
                customer_id=target_cid,
                device_id=dev_id,
                event_type="login",
                event_timestamp=f"2026-10-16T01:0{i}:00Z",
                login_status="failed",
                ip_address="198.51.100.99",
                location="Jakarta",
            )
        )
    for i in range(4):
        db_session.add(
            Transaction(
                transaction_id=f"TXN-AUD-TL-{i}",
                customer_id=target_cid,
                device_id=dev_id,
                transaction_timestamp=f"2026-10-16T01:3{i}:00Z",
                transaction_type="top_up",
                amount=Decimal("900000.00"),
                currency="IDR",
                status="successful",
                merchant_id="MCH-TOPUP-AUDIT",
            )
        )
    db_session.add(
        ReviewedOutcome(
            review_id="REV-AUD-TL-01",
            customer_id=target_cid,
            outcome="confirmed_fraud",
            reviewed_at="2026-11-20T00:00:00Z",
            reviewer_id="AUDITOR",
            review_notes="Synthetic future temporal test label",
        )
    )
    db_session.commit()

    # Recompute historical features & historical anomaly score -> MUST remain identical
    re_snap, _ = generate_and_persist_features(db_session, customer_id=target_cid, as_of=hist_as_of, force_recompute=False)
    assert json.loads(re_snap.features_json) == json.loads(before_fs.features_json)
    re_ar = score_customer_anomaly(db_session, customer_id=target_cid, as_of=hist_as_of, model_version=mv)
    assert re_ar["idempotent_reused"] is True
    assert re_ar["anomaly_score"] == before_ar["anomaly_score"]
    assert re_ar["raw_decision_score"] == before_ar["raw_decision_score"]
    assert re_ar["anomaly_rank"] == before_ar["anomaly_rank"]
    assert re_ar["anomaly_flag"] == before_ar["anomaly_flag"]

    # Score at later_as_of -> MUST observe new events & update score WITHOUT overwriting history
    generate_and_persist_features(db_session, customer_id=target_cid, as_of=later_as_of, force_recompute=True)
    later_ar = score_customer_anomaly(db_session, customer_id=target_cid, as_of=later_as_of, model_version=mv)
    assert later_ar["anomaly_score"] > before_ar["anomaly_score"]
    assert later_ar["raw_decision_score"] < before_ar["raw_decision_score"]
    assert later_ar["anomaly_rank"] >= 1
    assert 0.0 < later_ar["percentile"] <= 100.0
    # Verify historical record STILL untouched
    after_hist_ar = get_anomaly_explanation(db_session, target_cid, as_of=hist_as_of, model_version=mv)
    assert after_hist_ar["anomaly_score"] == before_ar["anomaly_score"]
    assert after_hist_ar["anomaly_rank"] == before_ar["anomaly_rank"]

    # Verify standalone single-customer score computes empirical rank against cohort (NOT hardcoded 1)
    ordinary_cid = "CUST-1299"
    generate_and_persist_features(db_session, customer_id=ordinary_cid, as_of=later_as_of, force_recompute=True)
    ord_ar = score_customer_anomaly(db_session, customer_id=ordinary_cid, as_of=later_as_of, model_version=mv)
    assert ord_ar["anomaly_rank"] > 1, "Ordinary customer must not be hardcoded to rank 1"
    assert ord_ar["percentile"] < 100.0

    # Read-only comparison on unscored cutoff must NOT auto-write anomaly results under Analyst GET
    cmp_empty = client.get(f"/api/v1/anomaly/comparison?as_of=2026-10-14T23:59:59Z&model_version={mv}", headers=analyst_headers)
    assert cmp_empty.status_code == 422
    assert cmp_empty.json()["error"]["code"] == "missing_anomaly_results"
    assert db_session.scalar(select(func.count()).select_from(AnomalyResult).where(AnomalyResult.as_of == "2026-10-14T23:59:59Z")) == 0
