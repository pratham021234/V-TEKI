"""Stage 5 API tests for /approve, /reject, forbidden fields, and request detail."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from scripts.seed_employees import seed_employees


@pytest.fixture()
def approval_client(tmp_path: Path):
    db_file = tmp_path / "stage5_api.db"
    test_engine = create_database_engine(f"sqlite:///{db_file.as_posix()}")
    init_database(test_engine)
    TestingSession = sessionmaker(
        bind=test_engine,
        autocommit=False,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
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
            yield client
    finally:
        main_module.app.dependency_overrides.clear()
        test_engine.dispose()


def _create_pending(client: TestClient, emp: str, text: str) -> tuple[str, str]:
    sub = client.post("/api/requests", json={"employee_id": emp, "request_text": text})
    assert sub.status_code == 201
    rid = sub.json()["request_id"]
    assert client.post(f"/api/requests/{rid}/classify").status_code == 200
    ev = client.post(f"/api/requests/{rid}/evaluate-policy")
    assert ev.status_code == 200
    return rid, ev.json()["assigned_approver_id"]


def test_api_approve_reject_and_detail_exposure(approval_client: TestClient):
    client = approval_client

    rid_app, approver = _create_pending(client, "EMP-001", "Pay supplier invoice IDR 8,500,000 INV-2026-701.")
    assert approver == "EMP-005"

    # Approve via exact assigned approver.
    r_ok = client.post(
        f"/api/requests/{rid_app}/approve",
        json={"comment": "Reviewed and approved."},
        headers={"X-Employee-Id": approver},
    )
    assert r_ok.status_code == 200
    b = r_ok.json()
    assert b["status"] == "APPROVED"
    assert b["decision"] == "approved"
    assert b["approver_id"] == "EMP-005"
    assert b["approved_at"] is not None

    # Request detail embeds approval object.
    det = client.get(f"/api/requests/{rid_app}").json()
    assert det["status"] == "APPROVED"
    assert det["approval"]["decision"] == "approved"
    assert det["approval"]["approver_id"] == "EMP-005"
    assert det["approval"]["is_pending"] is False

    # Opposite decision -> HTTP 409.
    r_opp = client.post(
        f"/api/requests/{rid_app}/reject",
        json={"comment": "Trying to reverse approval."},
        headers={"X-Employee-Id": approver},
    )
    assert r_opp.status_code == 409

    # Reject with mandatory reason leaves approved_at null.
    rid_rej, rej_approver = _create_pending(client, "EMP-001", "Pay supplier invoice IDR 3,000,000 INV-2026-702.")
    r_rej = client.post(
        f"/api/requests/{rid_rej}/reject",
        json={"comment": "Insufficient supporting documentation."},
        headers={"X-Employee-Id": rej_approver},
    )
    assert r_rej.status_code == 200
    assert r_rej.json()["status"] == "REJECTED"
    assert r_rej.json()["decision"] == "rejected"
    assert r_rej.json()["approved_at"] is None
    assert r_rej.json()["decided_at"] is not None


def test_api_rejects_bad_payloads_and_spoofed_fields(approval_client: TestClient):
    client = approval_client
    rid, approver = _create_pending(client, "EMP-001", "Pay supplier invoice IDR 5,000,000 INV-2026-703.")

    # Missing/empty/whitespace rejection comment -> 422.
    assert client.post(f"/api/requests/{rid}/reject", json={}, headers={"X-Employee-Id": approver}).status_code == 422
    assert client.post(f"/api/requests/{rid}/reject", json={"comment": "   "}, headers={"X-Employee-Id": approver}).status_code == 422

    # Oversized comment (> 2000 chars) -> 422.
    assert client.post(
        f"/api/requests/{rid}/approve",
        json={"comment": "x" * 2001},
        headers={"X-Employee-Id": approver},
    ).status_code == 422

    # Forbidden extra fields (approver_id, role, decision, status) -> 422.
    for bad_payload in (
        {"approver_id": "EMP-005"},
        {"role": "manager"},
        {"decision": "approved"},
        {"status": "APPROVED"},
    ):
        resp = client.post(
            f"/api/requests/{rid}/approve",
            json=bad_payload,
            headers={"X-Employee-Id": approver},
        )
        assert resp.status_code == 422

    # Missing/unknown identity header -> 401.
    assert client.post(f"/api/requests/{rid}/approve", json={}).status_code == 401
    assert client.post(f"/api/requests/{rid}/approve", json={}, headers={"X-Employee-Id": "EMP-999"}).status_code == 401

    # Unauthorized manager -> 403.
    assert client.post(f"/api/requests/{rid}/approve", json={}, headers={"X-Employee-Id": "EMP-006"}).status_code == 403
