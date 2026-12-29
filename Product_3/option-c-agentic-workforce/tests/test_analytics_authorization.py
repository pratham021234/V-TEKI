"""Authorization and privacy tests for Stage 8 analytics and audit endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from app.models.employee import Employee
from scripts.seed_employees import seed_employees

STAFF_HEADERS = {"X-Employee-Id": "EMP-001"}
OTHER_STAFF_HEADERS = {"X-Employee-Id": "EMP-004"}
MANAGER_HEADERS = {"X-Employee-Id": "EMP-005"}
UNRELATED_MANAGER_HEADERS = {"X-Employee-Id": "EMP-006"}
FINANCE_HEADERS = {"X-Employee-Id": "EMP-007"}
IT_HEADERS = {"X-Employee-Id": "EMP-009"}


@pytest.fixture()
def auth_client(tmp_path: Path):
    db_file = tmp_path / "stage8_auth.db"
    test_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(test_engine)
    TestingSession = sessionmaker(
        bind=test_engine, autocommit=False, autoflush=False, expire_on_commit=False, class_=Session
    )
    with TestingSession() as db:
        seed_employees(db)
        # Ensure one inactive privileged employee for negative test.
        inactive = Employee(
            employee_id="EMP-INACT-S8",
            full_name="Inactive Manager",
            email="inactive.s8@example.invalid",
            role="manager",
            department="Operations",
            is_active=False,
        )
        db.add(inactive)
        db.commit()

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


def _create_executed_request(client: TestClient) -> tuple[str, str, str]:
    sub = client.post(
        "/api/requests",
        json={
            "employee_id": "EMP-001",
            "request_text": "Pay supplier PT Sinar invoice IDR 4,750,000 INV-2026-111.",
        },
    )
    rid = sub.json()["request_id"]
    client.post(f"/api/requests/{rid}/classify")
    ev = client.post(f"/api/requests/{rid}/evaluate-policy")
    approver = ev.json()["assigned_approver_id"]
    client.post(
        f"/api/requests/{rid}/approve",
        json={"comment": "Looks good"},
        headers={"X-Employee-Id": approver},
    )
    ex = client.post(f"/api/requests/{rid}/execute", headers={"X-Employee-Id": approver})
    return rid, approver, ex.json()["execution_id"]


@pytest.mark.parametrize(
    "path",
    [
        "/api/analytics/overview",
        "/api/analytics/workflow-funnel",
        "/api/analytics/categories",
        "/api/analytics/integrations",
        "/api/analytics/failures",
        "/api/analytics/approvals",
        "/api/audit/events",
    ],
)
def test_staff_denied_on_all_privileged_analytics_and_audit_search(auth_client, path: str):
    client, _ = auth_client
    resp = client.get(path, headers=STAFF_HEADERS)
    assert resp.status_code == 403


@pytest.mark.parametrize("headers", [MANAGER_HEADERS, FINANCE_HEADERS, IT_HEADERS])
def test_all_privileged_roles_allowed_on_overview_and_audit_events(auth_client, headers: dict[str, str]):
    client, _ = auth_client
    assert client.get("/api/analytics/overview", headers=headers).status_code == 200
    assert client.get("/api/audit/events", headers=headers).status_code == 200


def test_missing_unknown_and_inactive_identity_rejected(auth_client):
    client, _ = auth_client
    assert client.get("/api/analytics/overview").status_code == 401
    assert client.get("/api/analytics/overview", headers={"X-Employee-Id": "EMP-NOPE"}).status_code == 401
    assert client.get("/api/analytics/overview", headers={"X-Employee-Id": "EMP-INACT-S8"}).status_code == 403
    assert client.get("/api/audit/events").status_code == 401
    assert client.get("/api/audit/events", headers={"X-Employee-Id": "EMP-INACT-S8"}).status_code == 403


def test_forbidden_override_query_params_rejected_with_403(auth_client):
    client, _ = auth_client
    rid, _, exec_id = _create_executed_request(client)

    for bad_param in ("employee_id=EMP-005", "role=finance_approver", "approver_id=EMP-007", "actor_id=EMP-005"):
        assert client.get(f"/api/analytics/overview?{bad_param}", headers=STAFF_HEADERS).status_code == 403
        assert client.get(f"/api/analytics/overview?{bad_param}", headers=MANAGER_HEADERS).status_code == 403
        assert client.get(f"/api/audit/requests/{rid}/timeline?{bad_param}", headers=STAFF_HEADERS).status_code == 403
        assert client.get(f"/api/audit/executions/{exec_id}/timeline?{bad_param}", headers=STAFF_HEADERS).status_code == 403

    for bad_param in ("employee_id=EMP-005", "role=it_admin", "approver_id=EMP-007"):
        assert client.get(f"/api/audit/events?{bad_param}", headers=MANAGER_HEADERS).status_code == 403


def test_request_timeline_scoped_strictly_to_requester_and_assigned_approver(auth_client):
    client, _ = auth_client
    rid, approver, _ = _create_executed_request(client)

    # Requester and exact assigned approver allowed.
    assert client.get(f"/api/audit/requests/{rid}/timeline", headers=STAFF_HEADERS).status_code == 200
    assert client.get(f"/api/audit/requests/{rid}/timeline", headers={"X-Employee-Id": approver}).status_code == 200

    # Unrelated staff and unrelated manager / finance / IT denied (403).
    for denied in (OTHER_STAFF_HEADERS, UNRELATED_MANAGER_HEADERS, FINANCE_HEADERS, IT_HEADERS):
        if denied["X-Employee-Id"] == approver:
            continue
        assert client.get(f"/api/audit/requests/{rid}/timeline", headers=denied).status_code == 403


def test_execution_timeline_allows_requester_approver_and_privileged_but_denies_other_staff(auth_client):
    client, _ = auth_client
    _, approver, exec_id = _create_executed_request(client)

    assert client.get(f"/api/audit/executions/{exec_id}/timeline", headers=STAFF_HEADERS).status_code == 200
    assert client.get(f"/api/audit/executions/{exec_id}/timeline", headers={"X-Employee-Id": approver}).status_code == 200
    assert client.get(f"/api/audit/executions/{exec_id}/timeline", headers=FINANCE_HEADERS).status_code == 200
    assert client.get(f"/api/audit/executions/{exec_id}/timeline", headers=IT_HEADERS).status_code == 200
    assert client.get(f"/api/audit/executions/{exec_id}/timeline", headers=OTHER_STAFF_HEADERS).status_code == 403
