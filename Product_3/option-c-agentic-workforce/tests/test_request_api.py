"""Stage 2 integration tests for FastAPI /api/requests endpoints."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

import app.main as main_module
from app.core.states import EmployeeRole, WorkflowState
from app.database.connection import create_database_engine, get_db
from app.database.init_db import init_database
from app.models.audit import AuditLog
from app.models.employee import Employee
from app.models.extraction import RequestExtraction
from scripts.seed_employees import seed_employees


@pytest.fixture()
def api_client(tmp_path: Path):
    db_file = tmp_path / "stage2_api.db"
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
        db.add(
            Employee(
                employee_id="EMP-INACTIVE",
                full_name="Inactive API Tester",
                email="inactive.api@workflowguard.example",
                role=EmployeeRole.STAFF.value,
                department="Operations",
                is_active=False,
            )
        )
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


def test_api_submit_classify_retrieve_and_idempotency(api_client):
    client, SessionMaker = api_client

    payload = {
        "employee_id": "EMP-001",
        "request_text": "Please pay supplier invoice Rp 4,750,000. Invoice number INV-2026-104.",
    }
    headers = {"Idempotency-Key": "api-idem-104"}

    create_resp = client.post("/api/requests", json=payload, headers=headers)
    assert create_resp.status_code == 201
    created = create_resp.json()
    req_id = created["request_id"]
    assert created["status"] == WorkflowState.SUBMITTED.value
    assert created["is_duplicate"] is False
    assert created["original_text"] == payload["request_text"]

    # Identical retry -> HTTP 200 and same request_id.
    replay_resp = client.post("/api/requests", json=payload, headers=headers)
    assert replay_resp.status_code == 200
    assert replay_resp.json()["request_id"] == req_id
    assert replay_resp.json()["is_duplicate"] is True

    # Reusing key with different content -> HTTP 409.
    conflict_resp = client.post(
        "/api/requests",
        json={"employee_id": "EMP-001", "request_text": "Grant me CRM access."},
        headers=headers,
    )
    assert conflict_resp.status_code == 409

    # Classify & extract -> remains VALIDATING (no Stage 4 PENDING_APPROVAL yet).
    classify_resp = client.post(f"/api/requests/{req_id}/classify")
    assert classify_resp.status_code == 200
    cls_body = classify_resp.json()
    assert cls_body["category"] == "invoice"
    assert cls_body["status"] == WorkflowState.VALIDATING.value
    assert cls_body["extraction"]["extracted_data"]["amount_text"] == "Rp 4,750,000"
    assert cls_body["extraction"]["invoice_number"] == "INV-2026-104"
    assert cls_body["requires_review"] is False

    # Repeat classify without reclassify -> no duplicate extraction row.
    repeat_cls = client.post(f"/api/requests/{req_id}/classify")
    assert repeat_cls.status_code == 200
    assert repeat_cls.json()["already_processed"] is True

    # Reclassify explicitly -> preserves audit trail, still 1 extraction row.
    recls = client.post(
        f"/api/requests/{req_id}/classify?reclassify=true",
        headers={"X-Employee-Id": "EMP-005"},
    )
    assert recls.status_code == 200
    assert recls.json()["reclassified"] is True

    with SessionMaker() as db:
        assert db.scalar(select(func.count(RequestExtraction.id))) == 1
        actions = list(db.scalars(select(AuditLog.action)).all())
        assert "REQUEST_SUBMITTED" in actions
        assert "REQUEST_CLASSIFIED" in actions
        assert "REQUEST_EXTRACTION_COMPLETED" in actions
        assert "REQUEST_RECLASSIFIED" in actions
        assert "DUPLICATE_SUBMISSION_DETECTED" in actions

    # Retrieve single request detail.
    detail_resp = client.get(f"/api/requests/{req_id}")
    assert detail_resp.status_code == 200
    detail = detail_resp.json()
    assert detail["request_id"] == req_id
    assert detail["employee"]["employee_id"] == "EMP-001"
    assert detail["extraction"]["invoice_number"] == "INV-2026-104"


def test_api_validation_and_error_cases(api_client):
    client, _ = api_client

    # Unknown employee -> 404.
    assert (
        client.post(
            "/api/requests",
            json={"employee_id": "EMP-999", "request_text": "Request a laptop."},
        ).status_code
        == 404
    )

    # Inactive employee -> 403.
    assert (
        client.post(
            "/api/requests",
            json={"employee_id": "EMP-INACTIVE", "request_text": "Request a laptop."},
        ).status_code
        == 403
    )

    # Whitespace-only request text -> 422 (must serialize cleanly, not 500!).
    ws_resp = client.post(
        "/api/requests",
        json={"employee_id": "EMP-001", "request_text": "   \t\n  "},
    )
    assert ws_resp.status_code == 422

    # Client-supplied role field rejected -> 422.
    role_resp = client.post(
        "/api/requests",
        json={
            "employee_id": "EMP-001",
            "request_text": "Grant CRM access.",
            "role": "it_admin",
        },
    )
    assert role_resp.status_code == 422

    # Oversized text -> 422.
    big_resp = client.post(
        "/api/requests",
        json={"employee_id": "EMP-001", "request_text": "x" * 10_001},
    )
    assert big_resp.status_code == 422

    # Unknown request ID retrieval & classify -> 404.
    assert client.get("/api/requests/REQ-2099-99999").status_code == 404
    assert client.post("/api/requests/REQ-2099-99999/classify").status_code == 404


def test_api_filtering_and_pagination(api_client):
    client, _ = api_client

    submissions = [
        ("EMP-001", "Pay supplier invoice IDR 5,000,000 INV-2026-001."),
        ("EMP-001", "Grant CRM access for reporting."),
        ("EMP-002", "I need a laptop with 32 GB RAM."),
        ("EMP-002", "Pay invoice immediately."),
    ]
    for emp_id, text in submissions:
        resp = client.post(
            "/api/requests",
            json={"employee_id": emp_id, "request_text": text},
        )
        assert resp.status_code == 201
        rid = resp.json()["request_id"]
        assert client.post(f"/api/requests/{rid}/classify").status_code == 200

    # Pagination: page_size=2 across 4 items -> 2 pages.
    page1 = client.get("/api/requests?page=1&page_size=2").json()
    page2 = client.get("/api/requests?page=2&page_size=2").json()
    assert page1["total"] == 4
    assert page1["total_pages"] == 2
    assert len(page1["items"]) == 2
    assert len(page2["items"]) == 2
    ids_p1 = {item["request_id"] for item in page1["items"]}
    ids_p2 = {item["request_id"] for item in page2["items"]}
    assert ids_p1.isdisjoint(ids_p2)

    # Filter by category.
    inv_only = client.get("/api/requests?category=invoice").json()
    assert inv_only["total"] == 2
    assert all(item["category"] == "invoice" for item in inv_only["items"])

    # Filter by status=NEEDS_INFO.
    needs_info = client.get("/api/requests?status=NEEDS_INFO").json()
    assert needs_info["total"] == 1
    assert needs_info["items"][0]["status"] == "NEEDS_INFO"

    # Filter by employee_id.
    emp2 = client.get("/api/requests?employee_id=EMP-002").json()
    assert emp2["total"] == 2
    assert all(item["employee_id"] == "EMP-002" for item in emp2["items"])

    # Invalid date range -> 422.
    bad_range = client.get("/api/requests?date_from=2027-01-10&date_to=2027-01-01")
    assert bad_range.status_code == 422
