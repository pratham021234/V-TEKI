"""Integration tests for FastAPI /api/v1 endpoints end-to-end."""


def test_health_and_methodology_public_endpoints(client):
    h = client.get("/api/v1/health")
    assert h.status_code == 200
    assert h.json()["database_connected"] is True

    m = client.get("/api/v1/risk/methodology")
    assert m.status_code == 200
    body = m.json()
    assert body["risk_method_version"] == "risk-rules-v1.0"
    assert len(body["features"]) >= 8
    assert len(body["reason_codes"]) == 6


def test_full_api_workflow(client, db_session, admin_headers, analyst_headers, sample_raw_dir):
    from app.services.ingestion_service import run_ingestion

    run_ingestion(db_session, source_dir=sample_raw_dir, export_artifacts=False)

    # Batch score as admin
    bs = client.post(
        "/api/v1/risk/score/batch",
        headers=admin_headers,
        json={"as_of": "2026-10-31T23:59:59Z", "include_default_history": False},
    )
    assert bs.status_code == 200
    assert bs.json()["customers_scored"] == 300
    assert bs.json()["category_distribution"]["critical"] >= 1

    # Queue sorted descending
    q = client.get("/api/v1/risk/queue?as_of=2026-10-31T23:59:59Z&limit=10", headers=analyst_headers)
    assert q.status_code == 200
    items = q.json()["items"]
    assert len(items) == 10
    scores = [i["score"] for i in items]
    assert scores == sorted(scores, reverse=True)

    # Single customer risk explanation + history
    top_cid = items[0]["customer_id"]
    rd = client.get(f"/api/v1/risk/customers/{top_cid}", headers=analyst_headers)
    assert rd.status_code == 200
    assert rd.json()["current"]["score"] >= 60
    assert len(rd.json()["current"]["reasons"]) >= 1

    # Legitimate family shared-device customer scores 0
    fam = client.get("/api/v1/risk/customers/CUST-1059", headers=analyst_headers)
    assert fam.status_code == 200
    assert fam.json()["current"]["score"] == 0.0

    # Legacy-blocked clean customer scores 0
    leg = client.get("/api/v1/risk/customers/CUST-1079", headers=analyst_headers)
    assert leg.status_code == 200
    assert leg.json()["current"]["score"] == 0.0

    # Activity & devices endpoints
    act = client.get(f"/api/v1/customers/{top_cid}/activity?as_of=2026-10-31T23:59:59Z", headers=analyst_headers)
    assert act.status_code == 200
    assert all(ev["timestamp"] < "2026-10-31T23:59:59Z" for ev in act.json()["timeline"])

    devs = client.get("/api/v1/customers/CUST-1059/devices", headers=analyst_headers)
    assert devs.status_code == 200
    assert devs.json()["devices"][0]["shared_account_count"] >= 1

    # Model comparison
    cmp_r = client.post(
        "/api/v1/risk/compare",
        headers=analyst_headers,
        json={"as_of": "2026-10-31T23:59:59Z", "top_k": 20, "include_retrospective": True},
    )
    assert cmp_r.status_code == 200
    assert cmp_r.json()["status"] == "available"
    assert cmp_r.json()["retrospective_analysis"] is not None

    # Overview KPIs (Prompt 08 separates 12 unassessed no_activity customers from 288 assessed)
    ov = client.get("/api/v1/analytics/overview", headers=analyst_headers)
    assert ov.status_code == 200
    assert ov.json()["kpis"]["total_customers"] == 300
    assert ov.json()["kpis"]["customers_assessed"] == 288
    assert ov.json()["kpis"]["unassessed_customers"] == 12

    # Validation error sanitized (422)
    bad = client.post("/api/v1/risk/compare", headers=analyst_headers, json={"as_of": "2026-10-31T23:59:59Z", "top_k": 1})
    assert bad.status_code == 422
    assert bad.json()["error"]["code"] == "request_validation_error"
