"""Unit & API-integration tests for the Phase 8 Streamlit client, state hygiene, and review endpoint."""

from __future__ import annotations

import json
from collections.abc import Generator
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_db_session
from app.main import create_app
from app.models import AuditLog, Obligation
from app.repositories.retrieval_repository import ensure_fts5_index
from app.services.ingestion_service import ingest_from_manifest
from app.services.obligation_extractor import run_extraction_for_ingested_documents
from app.services.obligation_registry_service import sync_extraction_to_registry
from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.state import apply_identity_switch, navigate_to
from scripts.seed_users import seed_demo_users

UI_ROOT = Path(__file__).resolve().parent.parent.parent / "app" / "ui"


def test_ui_layer_has_no_direct_database_imports() -> None:
    forbidden = ("import sqlite3", "from sqlite3", "import sqlalchemy", "from sqlalchemy", "app.database", "app.models")
    for py_file in UI_ROOT.rglob("*.py"):
        content = py_file.read_text(encoding="utf-8")
        for token in forbidden:
            assert token not in content, f"Direct DB import '{token}' found in {py_file}"


def test_api_client_attaches_identity_header_and_never_sends_role() -> None:
    captured: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={"status": "answered", "citations": []})

    client = RegIntelAPIClient(
        base_url="http://testserver",
        user_id="USER-002",
        transport=httpx.MockTransport(handler),
    )
    resp = client.ask_question("What is the incident reporting deadline?")
    assert resp["status"] == "answered"
    assert len(captured) == 1
    req = captured[0]
    assert req.headers["X-Demo-User-Id"] == "USER-002"
    body = json.loads(req.content.decode("utf-8"))
    assert "role" not in body
    assert body["question"] == "What is the incident reporting deadline?"


@pytest.mark.parametrize(
    ("status_code", "expected_kind"),
    [
        (401, "unauthorized"),
        (403, "forbidden"),
        (404, "not_found"),
        (409, "conflict"),
        (422, "validation_error"),
        (500, "server_error"),
    ],
)
def test_api_client_handles_http_errors_safely(
    status_code: int,
    expected_kind: str,
) -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status_code, json={"detail": "Sensitive internal detail"})

    client = RegIntelAPIClient(
        base_url="http://testserver",
        user_id="USER-001",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(RegIntelAPIError) as exc_info:
        client.get_document("DOC-005")
    assert exc_info.value.status_code == status_code
    assert exc_info.value.error_kind == expected_kind
    if status_code == 500:
        assert "Sensitive internal detail" not in exc_info.value.message


def test_api_client_handles_backend_unavailable() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused")

    client = RegIntelAPIClient(
        base_url="http://127.0.0.1:9999",
        user_id="USER-001",
        transport=httpx.MockTransport(handler),
    )
    with pytest.raises(RegIntelAPIError) as exc_info:
        client.get_health()
    assert exc_info.value.error_kind == "unavailable"
    assert "uvicorn app.main:app" in exc_info.value.message


def test_identity_switch_clears_all_stale_restricted_session_state() -> None:
    state: dict[str, object] = {"active_user_id": "USER-003"}
    navigate_to(
        state,
        "Document Reader",
        document_id="DOC-005",
        section_ref="DOC-005:1.4",
        obligation_id="OBL-DOC-005-1.1-01",
    )
    state["last_qa_response"] = {"answer": "RESTRICTED ANSWER", "citations": [{"document_id": "DOC-005"}]}
    state["last_qa_question"] = "Who can access restricted investigation records?"
    state["review_feedback"] = "Approved restricted obligation"
    state["qa_draft_question"] = "DOC-005"

    # Same user -> no wipe.
    assert apply_identity_switch(state, "USER-003") is False
    assert state["selected_document_id"] == "DOC-005"

    # Switch down from Compliance Officer -> Viewer -> EVERYTHING scoped is cleared.
    assert apply_identity_switch(state, "USER-001") is True
    assert state["active_user_id"] == "USER-001"
    assert state["active_page"] == "Overview"
    assert "selected_document_id" not in state
    assert "selected_section_ref" not in state
    assert "selected_obligation_id" not in state
    assert "last_qa_response" not in state
    assert "last_qa_question" not in state
    assert "review_feedback" not in state
    assert "qa_draft_question" not in state


@pytest.fixture()
def ui_review_api_client(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> Generator[tuple[TestClient, Engine], None, None]:
    seed_demo_users(temp_db_engine)
    ingest_from_manifest(
        manifest_path=generated_corpus_dir / "manifest.json",
        documents_dir=generated_corpus_dir,
        engine=temp_db_engine,
    )
    extraction = run_extraction_for_ingested_documents(
        engine=temp_db_engine,
        write_artifacts=False,
    )
    sync_extraction_to_registry(extraction, engine=temp_db_engine, actor_user_id="USER-003")
    ensure_fts5_index(temp_db_engine)

    factory = sessionmaker(bind=temp_db_engine, autocommit=False, autoflush=False)
    app = create_app()
    app.state.audit_engine = temp_db_engine

    def _override_db() -> Generator[Session, None, None]:
        session = factory()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app)
    try:
        yield client, temp_db_engine
    finally:
        app.dependency_overrides.clear()


def test_review_endpoint_enforces_auth_and_persists_real_decisions(
    ui_review_api_client: tuple[TestClient, Engine],
) -> None:
    client, engine = ui_review_api_client
    factory = sessionmaker(bind=engine)
    with factory() as session:
        doc1_obl = session.scalar(select(Obligation).where(Obligation.document_id == "DOC-001"))
        doc5_obl = session.scalar(select(Obligation).where(Obligation.document_id == "DOC-005"))
        assert doc1_obl is not None and doc5_obl is not None
        doc1_id, doc5_id = doc1_obl.obligation_id, doc5_obl.obligation_id

    # Viewer/Analyst cannot review restricted DOC-005 obligation (non-disclosing 404).
    assert (
        client.post(
            f"/api/v1/obligations/{doc5_id}/review",
            json={"status": "approved", "note": "attempt"},
            headers={"X-Demo-User-Id": "USER-001"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/v1/obligations/{doc5_id}/review",
            json={"status": "approved", "note": "attempt"},
            headers={"X-Demo-User-Id": "USER-002"},
        ).status_code
        == 404
    )

    # Read-only Viewer cannot mutate review status even on a PUBLIC obligation -> 403 + audited.
    viewer_public_rev = client.post(
        f"/api/v1/obligations/{doc1_id}/review",
        json={"status": "approved", "note": "unauthorized viewer mutation"},
        headers={"X-Demo-User-Id": "USER-001"},
    )
    assert viewer_public_rev.status_code == 403
    with factory() as session:
        denied_evt = session.scalar(
            select(AuditLog).where(
                AuditLog.action == "OBLIGATION_REVIEW_REJECTED",
                AuditLog.user_id == "USER-001",
            )
        )
        assert denied_evt is not None
        assert denied_evt.status == "denied"

    # Extra reviewer override field rejected -> 422.
    assert (
        client.post(
            f"/api/v1/obligations/{doc1_id}/review",
            json={"status": "approved", "reviewer_user_id": "USER-003"},
            headers={"X-Demo-User-Id": "USER-001"},
        ).status_code
        == 422
    )

    # Reject without note -> 422.
    assert (
        client.post(
            f"/api/v1/obligations/{doc1_id}/review",
            json={"status": "rejected", "note": "   "},
            headers={"X-Demo-User-Id": "USER-003"},
        ).status_code
        == 422
    )

    # Authorized approve succeeds, persists reviewer=USER-003, and logs audit event.
    ok = client.post(
        f"/api/v1/obligations/{doc1_id}/review",
        json={"status": "approved", "note": "Verified from UI test."},
        headers={"X-Demo-User-Id": "USER-003"},
    )
    assert ok.status_code == 200
    data = ok.json()
    assert data["new_status"] == "approved"
    assert data["reviewed_by"] == "USER-003"
    assert data["source_verified"] is True

    with factory() as session:
        evt = session.scalar(select(AuditLog).where(AuditLog.action == "OBLIGATION_APPROVED"))
        assert evt is not None
