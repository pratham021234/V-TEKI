"""Prompt 08 integration tests for /api/v1/analytics/* endpoints, schemas, filters, refresh, and RBAC."""

from __future__ import annotations

import pytest

from app.services.anomaly_service import train_anomaly_model
from app.services.feature_service import generate_features_batch
from app.services.ingestion_service import run_ingestion
from app.services.risk_engine import score_batch


@pytest.fixture(autouse=True)
def _isolate_model_dir(tmp_path, monkeypatch):
    iso = (tmp_path / "models").resolve()
    iso.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr("app.services.anomaly_service.MODEL_ARTIFACT_DIR", iso)


def test_analytics_api_endpoints_filters_refresh_and_rbac(client, db_session, admin_headers, analyst_headers, sample_raw_dir):
    # Unauthenticated access rejected
    assert client.get("/api/v1/analytics/overview").status_code == 401
    assert client.get("/api/v1/analytics/risk-distribution").status_code == 401
    # Public methodology works without token
    assert client.get("/api/v1/analytics/methodology").status_code == 200

    # Empty DB returns safe 200 with zeroed / None values
    ov0 = client.get("/api/v1/analytics/overview", headers=admin_headers)
    assert ov0.status_code == 200 and ov0.json()["kpis"]["total_customers"] == 0

    # Ingest -> overview refreshes automatically (no stale cache!)
    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)
    ov1 = client.get("/api/v1/analytics/overview", headers=admin_headers).json()
    assert ov1["kpis"]["total_customers"] == 300 and ov1["kpis"]["customers_assessed"] == 0

    # Score -> overview refreshes automatically
    as_of = "2026-10-31T23:59:59Z"
    generate_features_batch(db_session, as_of=as_of)
    score_batch(db_session, as_of=as_of)
    train_anomaly_model(db_session, training_cutoff=as_of, force_new_version=True)

    ov2 = client.get(f"/api/v1/analytics/overview?as_of={as_of}", headers=admin_headers).json()
    assert ov2["kpis"]["customers_assessed"] == 288
    assert ov2["kpis"]["unassessed_customers"] == 12

    # Filtered distribution & reasons
    rd = client.get(f"/api/v1/analytics/risk-distribution?as_of={as_of}&category=critical", headers=analyst_headers)
    assert rd.status_code == 200
    assert rd.json()["risk_bands"]["low"] == 0

    rr = client.get(f"/api/v1/analytics/risk-reasons?as_of={as_of}&reason_code=FAILED_LOGIN_SPIKE", headers=analyst_headers)
    assert rr.status_code == 200 and len(rr.json()["items"]) == 1

    # Invalid filter / timestamp -> 422
    assert client.get("/api/v1/analytics/risk-distribution?as_of=not-a-date", headers=analyst_headers).status_code == 422
    assert client.get("/api/v1/analytics/risk-distribution?category=invalid", headers=analyst_headers).status_code == 422
    assert client.get("/api/v1/analytics/sla?date_from=not-a-date", headers=analyst_headers).status_code == 422

    # Create case -> overview reflects immediately
    rc = client.post("/api/v1/cases", headers=admin_headers, json={
        "customer_id": "CUST-1001", "title": "Refresh check", "description": "d",
        "case_type": "RISK_REVIEW", "priority": "CRITICAL", "initial_rationale": "r", "assigned_to": "analyst",
    })
    assert rc.status_code == 201
    ov3 = client.get(f"/api/v1/analytics/overview?as_of={as_of}", headers=admin_headers).json()
    assert ov3["kpis"]["open_investigations"] == 1

    # RBAC: Admin can read /audit-logs, Analyst gets 403
    assert client.get("/api/v1/audit-logs", headers=admin_headers).status_code == 200
    assert client.get("/api/v1/audit-logs", headers=analyst_headers).status_code == 403

    # /analytics/activity scopes by role
    act_a = client.get("/api/v1/analytics/activity", headers=analyst_headers).json()
    act_adm = client.get("/api/v1/analytics/activity", headers=admin_headers).json()
    assert act_a["scope"] == "analyst_operational"
    assert act_adm["scope"] == "admin_full"
