"""HTTP API tests for Stage 8 analytics endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from app.schemas.integration import SimulatedFailureMode
from app.services.execution_service import execute_request
from scripts.seed_employees import seed_employees

# EMP-005 is manager (privileged).
PRIVILEGED_HEADERS = {"X-Employee-Id": "EMP-005"}
FINANCE_HEADERS = {"X-Employee-Id": "EMP-007"}
IT_HEADERS = {"X-Employee-Id": "EMP-009"}


@pytest.fixture()
def analytics_client(tmp_path: Path):
    db_file = tmp_path / "stage8_api.db"
    test_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(test_engine)
    TestingSession = sessionmaker(
        bind=test_engine, autocommit=False, autoflush=False, expire_on_commit=False, class_=Session
    )
    with TestingSession() as db:
        seed_employees(db)

    def _override_get_db():
        db = TestingSession()
        try:
            yield db
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    main_module.app.dependency_overrides[get_db] = _override_get_db
    try:
        with TestClient(main_module.app) as client:
            yield client, TestingSession
    finally:
        main_module.app.dependency_overrides.clear()
        test_engine.dispose()


def _create_approved_and_execute(
    client: TestClient,
    SessionMaker,
    emp: str,
    text: str,
    *,
    fail_first: bool = False,
) -> tuple[str, str]:
    sub = client.post("/api/requests", json={"employee_id": emp, "request_text": text})
    assert sub.status_code == 201
    rid = sub.json()["request_id"]
    assert client.post(f"/api/requests/{rid}/classify").status_code == 200
    ev = client.post(f"/api/requests/{rid}/evaluate-policy")
    assert ev.status_code == 200
    approver = ev.json()["assigned_approver_id"]
    assert (
        client.post(
            f"/api/requests/{rid}/approve",
            json={"comment": "Private approval note"},
            headers={"X-Employee-Id": approver},
        ).status_code
        == 200
    )
    if fail_first:
        with SessionMaker() as db:
            execute_request(
                db,
                rid,
                actor_employee_id=approver,
                failure_mode=SimulatedFailureMode.SERVICE_UNAVAILABLE,
            )
        assert (
            client.post(f"/api/requests/{rid}/retry", headers={"X-Employee-Id": approver}).status_code
            == 200
        )
    else:
        assert (
            client.post(f"/api/requests/{rid}/execute", headers={"X-Employee-Id": approver}).status_code
            == 200
        )
    return rid, approver


def test_all_six_analytics_endpoints_return_200_on_empty_db(analytics_client):
    client, _ = analytics_client
    for path in (
        "/api/analytics/overview",
        "/api/analytics/workflow-funnel",
        "/api/analytics/categories",
        "/api/analytics/integrations",
        "/api/analytics/failures",
        "/api/analytics/approvals",
    ):
        resp = client.get(path, headers=PRIVILEGED_HEADERS)
        assert resp.status_code == 200, f"{path}: {resp.text}"
        assert resp.json()["time_window"]["timezone"] == "UTC"
        assert resp.json()["time_window"]["inclusive"] is True


def test_overview_endpoint_returns_real_persisted_counts(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 5,000,000 INV-2026-501."
    )
    resp = client.get("/api/analytics/overview", headers=FINANCE_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["total_requests"] == 1
    assert body["completed_execution_count"] == 1
    assert body["execution_success_rate"] == 1.0
    assert body["approval_rate"] == 1.0
    assert body["retry_count"] == 0
    assert "mock" in body["simulated_metrics_note"].lower()


def test_workflow_funnel_endpoint_structure(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Give me read-only access to Salesforce.", fail_first=True
    )
    resp = client.get("/api/analytics/workflow-funnel", headers=IT_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["current_state_counts"]["COMPLETED"] == 1
    assert body["historical_event_counts"]["SUBMITTED"] == 1
    assert body["historical_event_counts"]["COMPLETED"] == 1
    assert body["historical_event_counts"]["FAILED"] == 1
    assert len(body["limitations"]) > 0


def test_categories_endpoint_reports_retry_and_simulated_flag(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Give me read-only access to Salesforce.", fail_first=True
    )
    resp = client.get("/api/analytics/categories", headers=PRIVILEGED_HEADERS)
    assert resp.status_code == 200
    by_cat = {c["category"]: c for c in resp.json()["categories"]}
    assert by_cat["system_access"]["retry_attempts"] == 1
    assert by_cat["system_access"]["completed_executions"] == 1
    assert by_cat["system_access"]["simulated"] is True


def test_integrations_endpoint_includes_disclaimer_and_simulated_metrics(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 6,000,000 INV-2026-601."
    )
    resp = client.get("/api/analytics/integrations", headers=PRIVILEGED_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert "not real" in body["disclaimer"].lower()
    assert len(body["integrations"]) == 1
    assert body["integrations"][0]["integration_name"] == "mock_erp_finance"
    assert body["integrations"][0]["simulated"] is True


def test_failures_endpoint_reports_recovered_retry(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Give me read-only access to Salesforce.", fail_first=True
    )
    resp = client.get("/api/analytics/failures", headers=PRIVILEGED_HEADERS)
    assert resp.status_code == 200
    body = resp.json()
    assert body["failed_logical_executions"] == 1
    assert body["failed_attempts"] == 1
    assert body["recovered_executions"] == 1
    assert body["unresolved_failed_executions"] == 0
    assert body["retry_recovery_rate"] == 1.0
    assert body["simulated"] is True


def test_approvals_endpoint_excludes_private_comments(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 3,000,000 INV-2026-701."
    )
    resp = client.get("/api/analytics/approvals", headers=PRIVILEGED_HEADERS)
    assert resp.status_code == 200
    assert "Private approval note" not in resp.text
    assert resp.json()["approved_count"] == 1
    assert resp.json()["throughput_count"] == 1


@pytest.mark.parametrize(
    "query",
    [
        "from=2026-12-01T00:00:00",  # naive timestamp
        "to=2026-12-01T00:00:00",  # naive timestamp
        "from=2026-12-10T00:00:00Z&to=2026-12-01T00:00:00Z",  # from > to
        "period=invalid",  # unsupported preset
    ],
)
def test_analytics_endpoints_reject_invalid_time_filters_with_422(analytics_client, query: str):
    client, _ = analytics_client
    resp = client.get(f"/api/analytics/overview?{query}", headers=PRIVILEGED_HEADERS)
    assert resp.status_code == 422


def test_analytics_period_and_custom_utc_range_accepted(analytics_client):
    client, _ = analytics_client
    for q in (
        "period=24h",
        "period=7d",
        "period=30d",
        "period=90d",
        "period=all",
        "from=2026-01-01T00:00:00Z&to=2027-01-01T00:00:00Z",
    ):
        resp = client.get(f"/api/analytics/overview?{q}", headers=PRIVILEGED_HEADERS)
        assert resp.status_code == 200, f"{q}: {resp.text}"


def test_analytics_are_strictly_read_only_and_do_not_mutate_db_counts(analytics_client):
    client, SessionMaker = analytics_client
    _create_approved_and_execute(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 4,000,000 INV-2026-801."
    )
    from sqlalchemy import func, select
    from app.models.audit import AuditLog
    from app.models.execution import ToolExecution
    from app.models.request import Request

    with SessionMaker() as db:
        before = (
            db.scalar(select(func.count(Request.id))),
            db.scalar(select(func.count(ToolExecution.id))),
            db.scalar(select(func.count(AuditLog.id))),
        )

    for path in (
        "/api/analytics/overview",
        "/api/analytics/workflow-funnel",
        "/api/analytics/categories",
        "/api/analytics/integrations",
        "/api/analytics/failures",
        "/api/analytics/approvals",
        "/api/audit/events",
    ):
        assert client.get(path, headers=PRIVILEGED_HEADERS).status_code == 200

    with SessionMaker() as db:
        after = (
            db.scalar(select(func.count(Request.id))),
            db.scalar(select(func.count(ToolExecution.id))),
            db.scalar(select(func.count(AuditLog.id))),
        )
    assert before == after
