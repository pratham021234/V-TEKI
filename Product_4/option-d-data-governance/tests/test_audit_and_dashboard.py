"""Tests for the read-only audit API and DataSentinel Streamlit dashboard client."""

from __future__ import annotations

import csv
import json
from collections.abc import Generator
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import get_db
from app.main import app
from app.services.config_loader import load_source_registry
from dashboard.api_client import APIError, DataSentinelAPIClient
from dashboard.config import DEFAULT_API_URL, get_dashboard_config
from dashboard.utils.formatting import (
    display_or_missing,
    format_ratio_pct,
    format_timestamp,
    is_overdue,
)


@pytest.fixture()
def api_client(db_session: Session) -> Generator[TestClient, None, None]:
    def _override() -> Generator[Session, None, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override
    try:
        with TestClient(app) as client:
            yield client
    finally:
        app.dependency_overrides.clear()


def test_audit_logs_endpoint_filters_readonly_and_privacy_safe(
    api_client: TestClient,
) -> None:
    """GET /api/audit-logs lists events chronologically, filters cleanly, and leaks no PII."""
    for entry in load_source_registry():
        reg = api_client.post(
            "/api/sources",
            json={
                "source_name": entry.source_name,
                "source_type": entry.source_type,
                "file_path": entry.file_path,
                "owner": entry.owner,
                "description": entry.description,
                "access_level": entry.access_level,
                "business_purpose": entry.business_purpose,
            },
        )
        sid = reg.json()["source_id"]
        assert api_client.post(f"/api/sources/{sid}/scan").status_code == 200
        assert api_client.post(f"/api/sources/{sid}/classify").status_code == 200
    assert api_client.post("/api/policies/evaluate").status_code == 200

    all_events = api_client.get("/api/audit-logs")
    assert all_events.status_code == 200
    events = all_events.json()
    assert len(events) > 10

    # Chronological descending order.
    timestamps = [e["timestamp"] for e in events]
    assert timestamps == sorted(timestamps, reverse=True)

    # Filter by action & entity_type.
    reg_events = api_client.get("/api/audit-logs?action=SOURCE_REGISTERED&entity_type=data_source").json()
    assert len(reg_events) == 4
    assert all(e["action"] == "SOURCE_REGISTERED" for e in reg_events)

    # Read-only: write methods rejected (405).
    assert api_client.post("/api/audit-logs", json={}).status_code == 405
    assert api_client.delete("/api/audit-logs").status_code == 405

    # Privacy check: no raw synthetic PII inside audit endpoint response.
    data_dir = get_settings().data_dir
    raw_sensitive: set[str] = set()
    for filename, cols in [
        ("customers.csv", ("email_address", "phone_number", "customer_name")),
        ("employees.csv", ("work_email", "national_id", "employee_name")),
        ("orders.csv", ("shipping_address", "order_number")),
    ]:
        with (data_dir / filename).open("r", encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for col in cols:
                    val = row[col].strip()
                    if val and len(val) >= 6:
                        raw_sensitive.add(val)

    serialized = json.dumps(events)
    assert not any(sample in serialized for sample in raw_sensitive)


def test_dashboard_config_fallback_and_env_override(monkeypatch: pytest.MonkeyPatch) -> None:
    """Dashboard config safely falls back to local default when env var is missing/blank."""
    monkeypatch.delenv("DATASENTINEL_API_URL", raising=False)
    monkeypatch.delenv("DATASENTINEL_API_TIMEOUT", raising=False)
    cfg_default = get_dashboard_config()
    assert cfg_default.api_base_url == DEFAULT_API_URL
    assert cfg_default.request_timeout_seconds == 15.0

    monkeypatch.setenv("DATASENTINEL_API_URL", "http://127.0.0.1:9001/")
    monkeypatch.setenv("DATASENTINEL_API_TIMEOUT", "bad-number")
    cfg_override = get_dashboard_config()
    assert cfg_override.api_base_url == "http://127.0.0.1:9001"
    assert cfg_override.request_timeout_seconds == 15.0


def test_api_client_error_handling_safety() -> None:
    """Connection error, timeout, invalid JSON, and HTTP errors raise safe APIError."""
    def _conn_err(_req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused")

    def _timeout(_req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    def _bad_json(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>not json</html>")

    def _http_err(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            409,
            json={"error": "duplicate_source_path", "detail": "Already registered.", "status_code": 409},
        )

    with pytest.raises(APIError) as e1:
        DataSentinelAPIClient(transport=httpx.MockTransport(_conn_err)).get_health()
    assert e1.value.error_code == "connection_error"

    with pytest.raises(APIError) as e2:
        DataSentinelAPIClient(transport=httpx.MockTransport(_timeout)).get_health()
    assert e2.value.error_code == "timeout"

    with pytest.raises(APIError) as e3:
        DataSentinelAPIClient(transport=httpx.MockTransport(_bad_json)).get_health()
    assert e3.value.error_code == "invalid_json"

    with pytest.raises(APIError) as e4:
        DataSentinelAPIClient(transport=httpx.MockTransport(_http_err)).create_source({})
    assert e4.value.status_code == 409
    assert e4.value.message == "Already registered."


def test_api_client_routes_and_filter_params_end_to_end(api_client: TestClient) -> None:
    """API client invokes the exact FastAPI routes and forwards filter query params."""
    recorded: list[tuple[str, str, dict[str, str]]] = []

    def _bridge(request: httpx.Request) -> httpx.Response:
        recorded.append((request.method, request.url.path, dict(request.url.params)))
        resp = api_client.request(
            request.method,
            f"{request.url.path}?{request.url.query.decode()}" if request.url.query else request.url.path,
            content=request.content if request.content else None,
            headers={"Content-Type": "application/json"} if request.content else None,
        )
        return httpx.Response(resp.status_code, content=resp.content, headers=dict(resp.headers))

    client = DataSentinelAPIClient(base_url="http://testserver", transport=httpx.MockTransport(_bridge))

    assert client.get_health()["status"] == "ok"
    created = client.create_source(
        {
            "source_name": "HR Records",
            "source_type": "CSV",
            "file_path": "data/employees.csv",
            "owner": None,
            "access_level": "all_staff",
        }
    )
    sid = created["source_id"]
    assert client.list_sources()[0]["source_id"] == sid
    assert client.update_source(sid, {"description": "HR desc"})["description"] == "HR desc"
    assert client.scan_source(sid)["status"] == "COMPLETED"
    assert client.get_source_profile(sid)["column_count"] == 7
    assert len(client.list_source_scans(sid)) == 1
    assert client.classify_source(sid)["total_columns_evaluated"] == 7
    assert len(client.list_classifications()) == 7
    assert len(client.list_policies()) == 5
    eval_res = client.evaluate_all_policies()
    assert eval_res["active_findings_count"] > 0

    filtered = client.list_findings(source_id=sid, policy_id="POL-002", active_only=True)
    assert len(filtered) == 1
    fid = filtered[0]["finding_id"]

    rev = client.submit_review(fid, {"decision": "CONFIRMED", "reviewer": "ui_test_reviewer"})
    assert rev["finding"]["status"] == "CONFIRMED"
    assert len(client.list_finding_reviews(fid)) == 1

    rem = client.create_remediation(
        fid,
        {
            "action_type": "ASSIGN_OWNER",
            "assigned_to": "HR Ops",
            "description": "Assign owner",
            "priority": "medium",
        },
    )
    rid = rem["remediation_id"]
    assert client.update_remediation(rid, {"status": "IN_PROGRESS"})["status"] == "IN_PROGRESS"
    assert len(client.list_remediations(status="IN_PROGRESS")) == 1
    assert client.get_governance_analytics()["inventory"]["total_sources"] == 1
    assert len(client.list_audit_logs(action="FINDING_REVIEWED")) == 1

    # Confirm filters actually arrived as query params.
    findings_call = next(r for r in recorded if r[0] == "GET" and r[1] == "/api/findings")
    assert findings_call[2] == {"source_id": sid, "policy_id": "POL-002", "active_only": "true"}


def test_formatting_helpers_and_dashboard_modules_import_cleanly() -> None:
    """Formatting helpers handle edge cases and every dashboard page imports cleanly."""
    assert format_timestamp(None) == "—"
    assert format_timestamp("2026-12-29T15:00:00Z") == "2026-12-29 15:00 UTC"
    assert format_ratio_pct(0.75) == "75.0%"
    assert format_ratio_pct(None) == "N/A"
    assert display_or_missing("   ") == "Missing"
    assert display_or_missing("HR Ops") == "HR Ops"

    past = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    future = (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()
    assert is_overdue(past, "OPEN") is True
    assert is_overdue(past, "COMPLETED") is False
    assert is_overdue(future, "OPEN") is False

    # Import all 8 pages and main entrypoint to confirm no broken imports.
    import dashboard.app  # noqa: F401
    import dashboard.pages.audit  # noqa: F401
    import dashboard.pages.classification  # noqa: F401
    import dashboard.pages.findings  # noqa: F401
    import dashboard.pages.overview  # noqa: F401
    import dashboard.pages.policies  # noqa: F401
    import dashboard.pages.remediations  # noqa: F401
    import dashboard.pages.reviews  # noqa: F401
    import dashboard.pages.sources  # noqa: F401
