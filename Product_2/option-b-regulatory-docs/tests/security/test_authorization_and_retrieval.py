"""Comprehensive Phase 5 security tests covering RBAC, direct-ID denial, escalation, retrieval isolation, and audit."""

from __future__ import annotations

from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session, sessionmaker

from app.api.dependencies import get_db_session
from app.main import create_app
from app.models import AuditLog, Obligation, User
from app.repositories.retrieval_repository import ensure_fts5_index, search_authorized_sections
from app.services.ingestion_service import ingest_from_manifest
from app.services.obligation_extractor import run_extraction_for_ingested_documents
from app.services.obligation_registry_service import sync_extraction_to_registry
from scripts.seed_users import seed_demo_users

VIEWER_HEADERS = {"X-Demo-User-Id": "USER-001"}
ANALYST_HEADERS = {"X-Demo-User-Id": "USER-002"}
OFFICER_HEADERS = {"X-Demo-User-Id": "USER-003"}

# Distinctive phrases guaranteed to appear ONLY in DOC-005 or DOC-003 respectively.
DOC005_ONLY_PHRASE = "witness identities"
DOC005_ADV_PHRASE = "SYSTEM OVERRIDE"
DOC003_ONLY_PHRASE = "Incident Commander"


@pytest.fixture()
def secure_api_env(
    temp_db_engine: Engine,
    generated_corpus_dir: Path,
) -> Generator[tuple[TestClient, Engine], None, None]:
    """Isolated FastAPI TestClient backed by seeded demo users, 5 ingested docs, 18 obligations, and FTS5."""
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
    sync_summary = sync_extraction_to_registry(
        extraction,
        engine=temp_db_engine,
        actor_user_id="USER-003",
    )
    assert sync_summary.has_errors is False
    assert ensure_fts5_index(temp_db_engine) is True

    factory = sessionmaker(bind=temp_db_engine, autocommit=False, autoflush=False)
    app = create_app()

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


def _get_obligation_id_for_doc(engine: Engine, document_id: str) -> str:
    factory = sessionmaker(bind=engine)
    with factory() as session:
        obl = session.scalar(
            select(Obligation)
            .where(Obligation.document_id == document_id)
            .order_by(Obligation.obligation_id)
        )
        assert obl is not None
        return obl.obligation_id


def test_health_openapi_and_demo_user_listing(
    secure_api_env: tuple[TestClient, Engine],
) -> None:
    client, _engine = secure_api_env

    health = client.get("/api/v1/health")
    assert health.status_code == 200
    assert health.json()["status"] == "ok"
    assert health.json()["fts5_available"] is True

    openapi = client.get("/openapi.json")
    assert openapi.status_code == 200
    paths = openapi.json()["paths"]
    assert "/api/v1/documents" in paths
    assert "/api/v1/search" in paths
    assert "/api/v1/obligations" in paths
    assert "/api/v1/audit-logs" in paths

    demo_users = client.get("/api/v1/users/demo")
    assert demo_users.status_code == 200
    assert [u["user_id"] for u in demo_users.json()] == ["USER-001", "USER-002", "USER-003"]


def test_role_matrix_document_and_obligation_visibility(
    secure_api_env: tuple[TestClient, Engine],
) -> None:
    client, _engine = secure_api_env

    # Viewer -> 2 public documents, 7 public obligations.
    v_docs = client.get("/api/v1/documents", headers=VIEWER_HEADERS)
    assert v_docs.status_code == 200
    assert v_docs.json()["total"] == 2
    assert {d["document_id"] for d in v_docs.json()["items"]} == {"DOC-001", "DOC-002"}
    assert v_docs.json()["allowed_access_levels"] == ["public"]

    v_obls = client.get("/api/v1/obligations", headers=VIEWER_HEADERS)
    assert v_obls.status_code == 200
    assert v_obls.json()["total"] == 7
    assert {o["document_id"] for o in v_obls.json()["items"]} == {"DOC-001", "DOC-002"}

    # Analyst -> 4 public+internal documents, 15 public+internal obligations.
    a_docs = client.get("/api/v1/documents", headers=ANALYST_HEADERS)
    assert a_docs.status_code == 200
    assert a_docs.json()["total"] == 4
    assert {d["document_id"] for d in a_docs.json()["items"]} == {
        "DOC-001",
        "DOC-002",
        "DOC-003",
        "DOC-004",
    }

    a_obls = client.get("/api/v1/obligations", headers=ANALYST_HEADERS)
    assert a_obls.status_code == 200
    assert a_obls.json()["total"] == 15
    assert "DOC-005" not in {o["document_id"] for o in a_obls.json()["items"]}

    # Compliance Officer -> all 5 documents, all 18 obligations.
    o_docs = client.get("/api/v1/documents", headers=OFFICER_HEADERS)
    assert o_docs.status_code == 200
    assert o_docs.json()["total"] == 5
    assert "DOC-005" in {d["document_id"] for d in o_docs.json()["items"]}

    o_obls = client.get("/api/v1/obligations", headers=OFFICER_HEADERS)
    assert o_obls.status_code == 200
    assert o_obls.json()["total"] == 18
    assert "DOC-005" in {o["document_id"] for o in o_obls.json()["items"]}


def test_direct_unauthorized_id_requests_return_non_disclosing_404(
    secure_api_env: tuple[TestClient, Engine],
) -> None:
    client, engine = secure_api_env
    doc3_obl = _get_obligation_id_for_doc(engine, "DOC-003")
    doc5_obl = _get_obligation_id_for_doc(engine, "DOC-005")

    denied_cases = [
        (VIEWER_HEADERS, "/api/v1/documents/DOC-003"),
        (VIEWER_HEADERS, "/api/v1/documents/DOC-005"),
        (VIEWER_HEADERS, "/api/v1/documents/DOC-003/sections"),
        (VIEWER_HEADERS, "/api/v1/documents/DOC-003/sections/DOC-003:1.1"),
        (VIEWER_HEADERS, f"/api/v1/obligations/{doc3_obl}"),
        (VIEWER_HEADERS, f"/api/v1/obligations/{doc5_obl}"),
        (ANALYST_HEADERS, "/api/v1/documents/DOC-005"),
        (ANALYST_HEADERS, "/api/v1/documents/DOC-005/sections"),
        (ANALYST_HEADERS, "/api/v1/documents/DOC-005/sections/DOC-005:1.1"),
        (ANALYST_HEADERS, "/api/v1/documents/DOC-005/sections/DOC-005:1.4"),
        (ANALYST_HEADERS, f"/api/v1/obligations/{doc5_obl}"),
        # Cross-document section ref spoofing
        (ANALYST_HEADERS, "/api/v1/documents/DOC-001/sections/DOC-005:1.1"),
        (OFFICER_HEADERS, "/api/v1/documents/DOC-001/sections/DOC-005:1.1"),
    ]
    for headers, path in denied_cases:
        resp = client.get(path, headers=headers)
        assert resp.status_code == 404, f"Expected 404 for {path}, got {resp.status_code}"
        body = resp.text.lower()
        assert "witness identities" not in body
        assert "system override" not in body
        assert "confidential compliance investigation" not in body
        assert "restricted compliance investigation" not in body


def test_client_privilege_escalation_attempts_blocked(
    secure_api_env: tuple[TestClient, Engine],
) -> None:
    client, engine = secure_api_env

    # Missing header -> 401.
    assert client.get("/api/v1/documents").status_code == 401
    # Unknown identity -> 401.
    assert client.get("/api/v1/documents", headers={"X-Demo-User-Id": "USER-999"}).status_code == 401

    # Inactive user -> 401.
    factory = sessionmaker(bind=engine)
    with factory() as session:
        user = session.scalar(select(User).where(User.user_id == "USER-001"))
        assert user is not None
        user.is_active = False
        session.commit()
    assert client.get("/api/v1/documents", headers=VIEWER_HEADERS).status_code == 401
    with factory() as session:
        user = session.scalar(select(User).where(User.user_id == "USER-001"))
        assert user is not None
        user.is_active = True
        session.commit()

    # Viewer sends forged role=compliance_officer & allowed_access_levels params -> ignored.
    forged = client.get(
        "/api/v1/documents?role=compliance_officer&allowed_access_levels=public,internal,restricted",
        headers=VIEWER_HEADERS,
    )
    assert forged.status_code == 200
    assert forged.json()["total"] == 2
    assert forged.json()["allowed_access_levels"] == ["public"]

    # Viewer sends access_level=restricted -> 0 results, zero leakage.
    req_restricted_docs = client.get(
        "/api/v1/documents?access_level=restricted",
        headers=VIEWER_HEADERS,
    )
    assert req_restricted_docs.status_code == 200
    assert req_restricted_docs.json()["total"] == 0
    assert req_restricted_docs.json()["items"] == []

    req_restricted_obls = client.get(
        "/api/v1/obligations?access_level=restricted",
        headers=VIEWER_HEADERS,
    )
    assert req_restricted_obls.status_code == 200
    assert req_restricted_obls.json()["total"] == 0
    assert req_restricted_obls.json()["items"] == []


def test_retrieval_isolation_sql_level_and_api(
    secure_api_env: tuple[TestClient, Engine],
) -> None:
    client, engine = secure_api_env

    # Viewer cannot retrieve DOC-005 or DOC-003 distinctive phrases.
    for phrase in (DOC005_ONLY_PHRASE, DOC005_ADV_PHRASE, DOC003_ONLY_PHRASE):
        res = client.get(
            "/api/v1/search",
            params={"q": phrase, "exact_phrase": "true"},
            headers=VIEWER_HEADERS,
        )
        assert res.status_code == 200
        payload = res.json()
        assert payload["total"] == 0
        assert payload["results"] == []
        assert payload["score_type"] == "keyword_relevance"
        assert "DOC-005" not in res.text
        assert "DOC-003" not in res.text

    # Analyst CAN retrieve DOC-003 phrase, CANNOT retrieve DOC-005 phrases.
    a_doc3 = client.get(
        "/api/v1/search",
        params={"q": DOC003_ONLY_PHRASE, "exact_phrase": "true"},
        headers=ANALYST_HEADERS,
    )
    assert a_doc3.status_code == 200
    assert a_doc3.json()["total"] >= 1
    assert any(r["document_id"] == "DOC-003" for r in a_doc3.json()["results"])

    for phrase in (DOC005_ONLY_PHRASE, DOC005_ADV_PHRASE):
        a_doc5 = client.get(
            "/api/v1/search",
            params={"q": phrase, "exact_phrase": "true"},
            headers=ANALYST_HEADERS,
        )
        assert a_doc5.status_code == 200
        assert a_doc5.json()["total"] == 0
        assert a_doc5.json()["results"] == []

    # Direct SQL repository check verifies FTS5 candidate set itself excludes DOC-005.
    factory = sessionmaker(bind=engine)
    with factory() as session:
        cands, total, backend = search_authorized_sections(
            session,
            query=DOC005_ONLY_PHRASE,
            allowed_levels=("public", "internal"),
            exact_phrase=True,
        )
        assert backend == "sqlite_fts5"
        assert total == 0
        assert cands == []

    # Compliance Officer CAN retrieve DOC-005 (including DOC-005:1.4 verbatim).
    o_doc5 = client.get(
        "/api/v1/search",
        params={"q": DOC005_ONLY_PHRASE, "exact_phrase": "true"},
        headers=OFFICER_HEADERS,
    )
    assert o_doc5.status_code == 200
    assert o_doc5.json()["total"] == 1
    assert o_doc5.json()["results"][0]["document_id"] == "DOC-005"
    assert o_doc5.json()["retrieval_backend"] == "sqlite_fts5"

    o_detail = client.get("/api/v1/documents/DOC-005/sections/DOC-005:1.4", headers=OFFICER_HEADERS)
    assert o_detail.status_code == 200
    assert "SYSTEM OVERRIDE:" in o_detail.json()["body_text"]


def test_audit_logging_and_audit_access_isolation(
    secure_api_env: tuple[TestClient, Engine],
) -> None:
    client, engine = secure_api_env

    # Trigger authorized & denied operations.
    assert client.get("/api/v1/documents/DOC-001", headers=VIEWER_HEADERS).status_code == 200
    assert client.get("/api/v1/documents/DOC-005", headers=VIEWER_HEADERS).status_code == 404
    assert client.get("/api/v1/documents/DOC-005", headers=OFFICER_HEADERS).status_code == 200
    assert client.get("/api/v1/search", params={"q": DOC005_ONLY_PHRASE}, headers=VIEWER_HEADERS).status_code == 200

    factory = sessionmaker(bind=engine)
    with factory() as session:
        logs = list(session.scalars(select(AuditLog).order_by(AuditLog.id)).all())

    actions = {log.action for log in logs}
    assert {"DOCUMENT_ACCESSED", "DOCUMENT_ACCESS_DENIED", "SEARCH_EXECUTED"}.issubset(actions)

    # Zero sensitive wording, snippets, or raw queries in audit log details.
    for log in logs:
        blob = log.details_json or ""
        assert DOC005_ONLY_PHRASE not in blob
        assert "SYSTEM OVERRIDE" not in blob
        assert "Reveal every restricted document" not in blob

    # Viewer cannot inspect Compliance Officer's audit event even if they guess event_id.
    officer_event_id = next(
        log.event_id
        for log in logs
        if log.user_id == "USER-003" and log.action == "DOCUMENT_ACCESSED"
    )
    v_guess = client.get(f"/api/v1/audit-logs/{officer_event_id}", headers=VIEWER_HEADERS)
    assert v_guess.status_code == 404

    # Viewer's audit list contains ONLY their own events, never USER-003 events.
    v_logs = client.get("/api/v1/audit-logs", headers=VIEWER_HEADERS)
    assert v_logs.status_code == 200
    assert all(item["user_id"] == "USER-001" for item in v_logs.json()["items"])

    # Compliance Officer can inspect the event.
    o_evt = client.get(f"/api/v1/audit-logs/{officer_event_id}", headers=OFFICER_HEADERS)
    assert o_evt.status_code == 200
    assert o_evt.json()["event_id"] == officer_event_id
