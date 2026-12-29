"""Tests for Stage 8 audit event search, redaction, and request/execution timelines."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from app.models.audit import AuditLog
from app.models.request import Request
from app.schemas.integration import SimulatedFailureMode
from app.services.execution_service import execute_request
from scripts.seed_employees import seed_employees

MANAGER_HEADERS = {"X-Employee-Id": "EMP-005"}


@pytest.fixture()
def audit_client(tmp_path: Path):
    db_file = tmp_path / "stage8_audit.db"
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


def _create_full_workflow(client: TestClient, SessionMaker, emp: str, text: str, *, fail_once: bool = False):
    sub = client.post("/api/requests", json={"employee_id": emp, "request_text": text})
    rid = sub.json()["request_id"]
    client.post(f"/api/requests/{rid}/classify")
    ev = client.post(f"/api/requests/{rid}/evaluate-policy")
    approver = ev.json()["assigned_approver_id"]
    client.post(
        f"/api/requests/{rid}/approve",
        json={"comment": "SENSITIVE_APPROVAL_COMMENT_XYZ"},
        headers={"X-Employee-Id": approver},
    )
    if fail_once:
        with SessionMaker() as db:
            execute_request(
                db, rid, actor_employee_id=approver, failure_mode=SimulatedFailureMode.CONNECTION_FAILURE
            )
        ex_resp = client.post(f"/api/requests/{rid}/retry", headers={"X-Employee-Id": approver})
    else:
        ex_resp = client.post(f"/api/requests/{rid}/execute", headers={"X-Employee-Id": approver})
    return rid, approver, ex_resp.json()["execution_id"]


def test_audit_events_pagination_and_deterministic_sort(audit_client):
    client, SessionMaker = audit_client
    _create_full_workflow(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 7,500,000 INV-2026-901."
    )

    p1 = client.get("/api/audit/events?page=1&page_size=5&sort=asc", headers=MANAGER_HEADERS)
    p2 = client.get("/api/audit/events?page=2&page_size=5&sort=asc", headers=MANAGER_HEADERS)
    assert p1.status_code == 200 and p2.status_code == 200
    body1 = p1.json()
    body2 = p2.json()
    assert body1["total"] > 5
    assert body1["total_pages"] >= 2
    ids1 = {e["event_id"] for e in body1["items"]}
    ids2 = {e["event_id"] for e in body2["items"]}
    assert ids1.isdisjoint(ids2)
    assert body1["items"][0]["action"] == "REQUEST_SUBMITTED"


def test_audit_events_filters_by_request_action_actor_category_and_outcome(audit_client):
    client, SessionMaker = audit_client
    rid, approver, _ = _create_full_workflow(
        client, SessionMaker, "EMP-001", "Give me read-only access to Salesforce.", fail_once=True
    )

    by_req = client.get(f"/api/audit/events?request_id={rid}", headers=MANAGER_HEADERS)
    assert by_req.status_code == 200
    assert by_req.json()["total"] > 0
    assert all(e["request_id"] == rid for e in by_req.json()["items"])

    by_action = client.get("/api/audit/events?action=EXECUTION_RETRY_SUCCEEDED", headers=MANAGER_HEADERS)
    assert by_action.status_code == 200
    assert by_action.json()["total"] == 1

    by_actor = client.get(f"/api/audit/events?actor_id={approver}", headers=MANAGER_HEADERS)
    assert by_actor.status_code == 200
    assert by_actor.json()["total"] >= 1
    assert all(e["actor_id"] == approver for e in by_actor.json()["items"])

    by_cat = client.get("/api/audit/events?category=system_access", headers=MANAGER_HEADERS)
    assert by_cat.status_code == 200
    assert all(e["category"] == "system_access" for e in by_cat.json()["items"])

    by_fail = client.get("/api/audit/events?outcome=failure", headers=MANAGER_HEADERS)
    assert by_fail.status_code == 200
    assert any(e["action"] == "EXECUTION_FAILED" for e in by_fail.json()["items"])

    by_succ = client.get("/api/audit/events?outcome=success", headers=MANAGER_HEADERS)
    assert by_succ.status_code == 200
    assert any(e["action"] == "EXECUTION_SUCCEEDED" or e["action"] == "EXECUTION_RETRY_SUCCEEDED" for e in by_succ.json()["items"])


def test_audit_events_redacts_sensitive_fields_and_tolerates_sparse_legacy_json(audit_client):
    client, SessionMaker = audit_client
    rid, _, _ = _create_full_workflow(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 2,000,000 INV-2026-902."
    )

    with SessionMaker() as db:
        req = db.scalar(select(Request).where(Request.request_id == rid))
        # Simulate a legacy audit entry with empty/minimal details JSON and secret-looking keys.
        db.add(
            AuditLog(
                event_id="EVT-LEGACY-001",
                request_id=req.id,
                actor_id="system_legacy",
                action="LEGACY_CUSTOM_EVENT",
                previous_status=None,
                new_status=None,
                details={
                    "secret": "top-secret-value",
                    "api_key": "sk-fake",
                    "original_text": "raw text hidden",
                    "decision_comment": "hidden comment",
                    "nested_blob": {"raw": "omitted"},
                    "safe_flag": True,
                },
            )
        )
        db.commit()

    resp = client.get("/api/audit/events?page_size=100", headers=MANAGER_HEADERS)
    assert resp.status_code == 200
    text = resp.text
    assert "SENSITIVE_APPROVAL_COMMENT_XYZ" not in text
    assert "top-secret-value" not in text
    assert "sk-fake" not in text
    assert "raw text hidden" not in text
    assert "hidden comment" not in text
    legacy = next(e for e in resp.json()["items"] if e["event_id"] == "EVT-LEGACY-001")
    assert legacy["safe_details"] == {"safe_flag": True}
    assert "nested_blob" not in legacy["safe_details"]


def test_audit_events_rejects_invalid_pagination_and_time_ranges(audit_client):
    client, _ = audit_client
    assert client.get("/api/audit/events?page=0", headers=MANAGER_HEADERS).status_code == 422
    assert client.get("/api/audit/events?page_size=101", headers=MANAGER_HEADERS).status_code == 422
    assert (
        client.get(
            "/api/audit/events?from=2026-12-10T00:00:00Z&to=2026-12-01T00:00:00Z",
            headers=MANAGER_HEADERS,
        ).status_code
        == 422
    )
    assert (
        client.get("/api/audit/events?from=2026-12-01T00:00:00", headers=MANAGER_HEADERS).status_code
        == 422
    )


def test_request_timeline_chronological_and_does_not_fabricate_missing_events(audit_client):
    client, _ = audit_client
    sub = client.post(
        "/api/requests",
        json={"employee_id": "EMP-001", "request_text": "Pay supplier invoice IDR 1,500,000 INV-2026-903."},
    )
    rid = sub.json()["request_id"]

    resp = client.get(f"/api/audit/requests/{rid}/timeline", headers={"X-Employee-Id": "EMP-001"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["request_id"] == rid
    assert body["current_status"] == "SUBMITTED"
    assert [e["action"] for e in body["entries"]] == ["REQUEST_SUBMITTED"]
    assert "never fabricated" in body["missing_event_note"].lower()


def test_request_timeline_full_lifecycle_redacts_comments(audit_client):
    client, SessionMaker = audit_client
    rid, approver, _ = _create_full_workflow(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 4,500,000 INV-2026-904."
    )
    resp = client.get(f"/api/audit/requests/{rid}/timeline", headers={"X-Employee-Id": approver})
    assert resp.status_code == 200
    actions = [e["action"] for e in resp.json()["entries"]]
    assert actions[0] == "REQUEST_SUBMITTED"
    assert "REQUEST_APPROVED" in actions
    assert "EXECUTION_SUCCEEDED" in actions
    assert "SENSITIVE_APPROVAL_COMMENT_XYZ" not in resp.text


def test_request_timeline_404_for_unknown_request(audit_client):
    client, _ = audit_client
    resp = client.get("/api/audit/requests/REQ-DOES-NOT-EXIST/timeline", headers=MANAGER_HEADERS)
    assert resp.status_code == 404


def test_execution_timeline_merges_audit_events_and_attempts(audit_client):
    client, SessionMaker = audit_client
    rid, approver, exec_id = _create_full_workflow(
        client, SessionMaker, "EMP-001", "Give me read-only access to Salesforce.", fail_once=True
    )
    resp = client.get(f"/api/audit/executions/{exec_id}/timeline", headers={"X-Employee-Id": "EMP-001"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["execution_id"] == exec_id
    assert body["request_id"] == rid
    assert body["attempt_number"] == 2
    assert body["simulated"] is True
    entry_types = {e["entry_type"] for e in body["entries"]}
    assert entry_types == {"audit_event", "execution_attempt"}
    attempt_actions = [e["action"] for e in body["entries"] if e["entry_type"] == "execution_attempt"]
    assert "ATTEMPT_1_FAILED" in attempt_actions
    assert "ATTEMPT_2_SUCCEEDED" in attempt_actions


def test_execution_timeline_404_for_unknown_execution(audit_client):
    client, _ = audit_client
    resp = client.get("/api/audit/executions/00000000-0000-0000-0000-000000000000/timeline", headers=MANAGER_HEADERS)
    assert resp.status_code == 404


def test_audit_log_remains_append_only_after_stage8(audit_client):
    client, SessionMaker = audit_client
    rid, _, _ = _create_full_workflow(
        client, SessionMaker, "EMP-001", "Pay supplier PT Sinar invoice IDR 3,200,000 INV-2026-905."
    )
    with SessionMaker() as db:
        entry = db.scalar(select(AuditLog).limit(1))
        entry.action = "TAMPERED"
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()
        entry = db.scalar(select(AuditLog).limit(1))
        db.delete(entry)
        with pytest.raises(ValueError, match="append-only"):
            db.flush()
        db.rollback()
