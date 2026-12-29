"""Stage 5 tests for employee-scoped pending approval queue and decision history."""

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
def queue_client(tmp_path: Path):
    db_file = tmp_path / "stage5_queue.db"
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
    rid = sub.json()["request_id"]
    client.post(f"/api/requests/{rid}/classify")
    ev = client.post(f"/api/requests/{rid}/evaluate-policy")
    return rid, ev.json()["assigned_approver_id"]


def test_pending_queue_and_history_are_strictly_scoped_per_employee(queue_client: TestClient):
    client = queue_client

    # EMP-005 gets 2 pending (from EMP-001 & EMP-003); EMP-006 gets 1 pending (from EMP-002); EMP-007 gets 1 finance invoice.
    r_m5_1, a1 = _create_pending(client, "EMP-001", "Pay supplier invoice IDR 4,000,000 INV-2026-801.")
    r_m5_2, a2 = _create_pending(client, "EMP-003", "Request a laptop with 32 GB RAM.")
    r_m6_1, a3 = _create_pending(client, "EMP-002", "Request 2 days annual leave from 2027-01-05 to 2027-01-06.")
    r_f7_1, a4 = _create_pending(client, "EMP-001", "Pay supplier invoice IDR 15,000,000 INV-2026-802.")
    assert (a1, a2, a3, a4) == ("EMP-005", "EMP-005", "EMP-006", "EMP-007")

    # EMP-005 sees only their 2 pending items, oldest first.
    q5 = client.get("/api/approvals/my-pending", headers={"X-Employee-Id": "EMP-005"}).json()
    assert q5["approver_id"] == "EMP-005"
    assert q5["total"] == 2
    assert [i["request_id"] for i in q5["items"]] == [r_m5_1, r_m5_2]
    assert q5["items"][0]["amount"] == "4000000.00"

    # EMP-006 sees only their 1 pending item.
    q6 = client.get("/api/approvals/my-pending", headers={"X-Employee-Id": "EMP-006"}).json()
    assert q6["total"] == 1
    assert q6["items"][0]["request_id"] == r_m6_1

    # Query-param override attempt to view another employee's queue is forbidden (403).
    override = client.get(
        "/api/approvals/my-pending?employee_id=EMP-005",
        headers={"X-Employee-Id": "EMP-006"},
    )
    assert override.status_code == 403

    # Approve one for EMP-005 and one for EMP-007.
    assert client.post(
        f"/api/requests/{r_m5_1}/approve",
        json={"comment": "Approved by manager."},
        headers={"X-Employee-Id": "EMP-005"},
    ).status_code == 200
    assert client.post(
        f"/api/requests/{r_f7_1}/approve",
        json={"comment": "Approved by finance."},
        headers={"X-Employee-Id": "EMP-007"},
    ).status_code == 200

    # Approved items leave pending queue; EMP-005 now has only 1 pending item.
    q5_after = client.get("/api/approvals/my-pending", headers={"X-Employee-Id": "EMP-005"}).json()
    assert q5_after["total"] == 1
    assert q5_after["items"][0]["request_id"] == r_m5_2

    # Decision history is strictly scoped per approver.
    h5 = client.get("/api/approvals/my-history", headers={"X-Employee-Id": "EMP-005"}).json()
    assert h5["total"] == 1
    assert h5["items"][0]["request_id"] == r_m5_1
    assert h5["items"][0]["decision"] == "approved"

    h7 = client.get("/api/approvals/my-history", headers={"X-Employee-Id": "EMP-007"}).json()
    assert h7["total"] == 1
    assert h7["items"][0]["request_id"] == r_f7_1

    h6 = client.get("/api/approvals/my-history", headers={"X-Employee-Id": "EMP-006"}).json()
    assert h6["total"] == 0
