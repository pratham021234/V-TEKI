"""Mocked unit tests for Stage 9 UI API client, formatting, and identity-scoped state.

Covers all 15+ required scenarios without requiring a running backend server.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.config import DashboardSettings, get_seeded_dev_employees
from app.ui.formatting import (
    format_duration_ms,
    format_idr,
    format_rate,
    format_timestamp,
)
from app.ui.state import (
    KEY_CONFIRM_ACTION,
    KEY_LAST_SUBMISSION,
    KEY_SELECTED_EXECUTION_ID,
    get_cached_for_employee,
    init_session_state,
    switch_employee_identity,
)


def _mock_client(
    handler,
    *,
    employee_id: str | None = "EMP-005",
    base_url: str = "http://test-api:8003",
) -> WorkFlowGuardAPIClient:
    settings = DashboardSettings(api_base_url=base_url, api_prefix="/api", timeout_seconds=5.0)
    return WorkFlowGuardAPIClient(
        settings=settings,
        employee_id=employee_id,
        transport=httpx.MockTransport(handler),
    )


# 1. Successful API request
def test_successful_api_request_returns_parsed_payload():
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.path == "/api/requests/REQ-2026-00001"
        return httpx.Response(
            200,
            json={
                "request_id": "REQ-2026-00001",
                "status": "VALIDATING",
                "employee": {"employee_id": "EMP-001", "full_name": "Alex Morgan"},
                "original_text": "Pay invoice IDR 1,000,000",
            },
        )

    client = _mock_client(handler)
    data = client.get_request_detail("REQ-2026-00001")
    assert data["request_id"] == "REQ-2026-00001"
    assert data["status"] == "VALIDATING"


# 2. Missing backend connection & timeout
def test_connection_failure_and_timeout_raise_structured_api_error():
    def conn_fail(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("Connection refused", request=req)

    def timeout_fail(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("Timed out", request=req)

    with pytest.raises(ApiClientError) as exc_conn:
        _mock_client(conn_fail).get_overview_analytics()
    assert exc_conn.value.is_connection_error is True
    assert exc_conn.value.error_code == "connection_error"

    with pytest.raises(ApiClientError) as exc_to:
        _mock_client(timeout_fail).get_overview_analytics()
    assert exc_to.value.is_connection_error is True
    assert exc_to.value.error_code == "timeout"


# 3–6. HTTP 401, 403, 409, 422
@pytest.mark.parametrize(
    ("status_code", "error_code", "detail"),
    [
        (401, "missing_identity", "Employee identity is required."),
        (403, "analytics_access_denied", "Not authorized for analytics."),
        (409, "idempotency_conflict", "Idempotency key reused with different content."),
        (422, "validation_error", "Request payload validation failed."),
    ],
)
def test_http_error_codes_parsed_accurately(status_code: int, error_code: str, detail: str):
    def handler(_req: httpx.Request) -> httpx.Response:
        meta = (
            {"errors": [{"loc": ["body", "comment"], "msg": "Field required"}]}
            if status_code == 422
            else None
        )
        return httpx.Response(
            status_code,
            json={"error": error_code, "detail": detail, "status_code": status_code, "metadata": meta},
        )

    with pytest.raises(ApiClientError) as exc:
        _mock_client(handler).get_overview_analytics()
    assert exc.value.status_code == status_code
    assert exc.value.error_code == error_code
    assert detail in exc.value.message
    if status_code == 422:
        assert "comment: Field required" in exc.value.message


# 7. Unexpected response shape & invalid JSON
def test_malformed_json_and_missing_required_keys_rejected():
    def bad_json(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"<html>not json</html>")

    def missing_keys(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"unexpected": True})

    def non_dict(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=[1, 2, 3])

    for fn in (bad_json, missing_keys, non_dict):
        with pytest.raises(ApiClientError) as exc:
            _mock_client(fn).get_overview_analytics()
        assert exc.value.error_code == "malformed_response"


# 8. Employee identity header propagation (and never overrides body!)
def test_identity_header_propagated_and_never_injected_in_body():
    captured: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        captured.append(req)
        return httpx.Response(
            201,
            json={
                "request_id": "REQ-2026-00099",
                "status": "SUBMITTED",
                "original_text": "Test",
            },
        )

    client = _mock_client(handler, employee_id="EMP-001")
    client.submit_request(request_text="Please pay supplier invoice IDR 1,000,000 INV-1.")
    assert len(captured) == 1
    assert captured[0].headers["X-Employee-Id"] == "EMP-001"
    body = json.loads(captured[0].content.decode("utf-8"))
    assert "employee_id" not in body
    assert "role" not in body


# 9. Request submission success & failure (plus idempotency header)
def test_submit_request_success_duplicate_and_validation_failure():
    def ok_handler(req: httpx.Request) -> httpx.Response:
        assert req.headers["Idempotency-Key"] == "stable-key-1"
        return httpx.Response(
            200,
            json={
                "request_id": "REQ-2026-00010",
                "status": "SUBMITTED",
                "original_text": "Need a laptop.",
                "is_duplicate": True,
            },
        )

    res = _mock_client(ok_handler, employee_id="EMP-002").submit_request(
        request_text="Need a laptop.",
        idempotency_key="stable-key-1",
    )
    assert res.status_code == 200
    assert res.data["is_duplicate"] is True

    def fail_handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            422,
            json={"error": "validation_error", "detail": "request_text cannot be empty.", "status_code": 422},
        )

    with pytest.raises(ApiClientError) as exc:
        _mock_client(fail_handler, employee_id="EMP-002").submit_request(request_text="   ")
    assert exc.value.status_code == 422


# 10. Approval and rejection request payloads
def test_approve_and_reject_payloads_contain_no_identity_overrides():
    seen: list[tuple[str, dict[str, Any], str]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8")) if req.content else {}
        seen.append((req.url.path, body, req.headers.get("X-Employee-Id", "")))
        return httpx.Response(
            200,
            json={
                "request_id": "REQ-2026-00012",
                "approval_id": "app-1",
                "status": "APPROVED" if req.url.path.endswith("/approve") else "REJECTED",
                "decision": "approved" if req.url.path.endswith("/approve") else "rejected",
            },
        )

    client = _mock_client(handler, employee_id="EMP-005")
    client.approve_request("REQ-2026-00012", comment="Verified.")
    client.reject_request("REQ-2026-00012", comment="Missing receipt.")

    assert seen[0] == ("/api/requests/REQ-2026-00012/approve", {"comment": "Verified."}, "EMP-005")
    assert seen[1] == ("/api/requests/REQ-2026-00012/reject", {"comment": "Missing receipt."}, "EMP-005")


# 11. Execution and retry request payloads
def test_execute_and_retry_payloads_are_strict_and_propagate_headers():
    seen: list[tuple[str, dict[str, Any], dict[str, str]]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8")) if req.content else {}
        seen.append((req.url.path, body, dict(req.headers)))
        return httpx.Response(
            200,
            json={
                "execution_id": "exec-1",
                "request_id": "REQ-2026-00020",
                "request_status": "COMPLETED",
                "execution_status": "SUCCEEDED",
                "simulated": True,
            },
        )

    client = _mock_client(handler, employee_id="EMP-007")
    client.execute_request("REQ-2026-00020", note="Approved in meeting", idempotency_key="exec-idem-1")
    client.retry_execution("REQ-2026-00020", reason="Transient outage resolved")

    assert seen[0][0] == "/api/requests/REQ-2026-00020/execute"
    assert seen[0][1] == {"note": "Approved in meeting"}
    assert seen[0][2]["x-employee-id"] == "EMP-007"
    assert seen[0][2]["idempotency-key"] == "exec-idem-1"
    assert "failure_mode" not in seen[0][1]
    assert "approved" not in seen[0][1]

    assert seen[1][0] == "/api/requests/REQ-2026-00020/retry"
    assert seen[1][1] == {"reason": "Transient outage resolved"}
    assert "failure_mode" not in seen[1][1]


# 12. Null analytics rates never render as 0%
def test_null_rates_and_durations_formatted_as_na_not_zero():
    assert format_rate(None) == "N/A"
    assert format_rate(0.0) == "0.0%"
    assert format_rate(0.8889) == "88.9%"
    assert format_duration_ms(None) == "N/A"
    assert format_duration_ms(1.25) == "1.25 ms"
    assert format_duration_ms(1500) == "1.50 s"
    assert format_idr("12500000.00", "IDR") == "IDR 12,500,000"
    assert format_idr("2500000.50", "IDR") == "IDR 2,500,000.50"
    assert format_idr(None) == "—"
    assert format_timestamp("2026-12-28T18:05:00Z") == "2026-12-28 18:05 UTC"


# 13. Empty analytics datasets handled cleanly
def test_empty_analytics_datasets_parse_without_error():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/overview"):
            return httpx.Response(
                200,
                json={
                    "time_window": {"period": "all", "from_utc": None, "to_utc": None, "inclusive": True, "timezone": "UTC"},
                    "total_requests": 0,
                    "requests_by_status": {},
                    "execution_success_rate": None,
                    "approval_rate": None,
                },
            )
        if req.url.path.endswith("/integrations"):
            return httpx.Response(
                200,
                json={
                    "time_window": {"period": "all", "from_utc": None, "to_utc": None, "inclusive": True, "timezone": "UTC"},
                    "integrations": [],
                    "disclaimer": "Simulated only.",
                },
            )
        return httpx.Response(404, json={"error": "not_found", "detail": "missing"})

    client = _mock_client(handler)
    ov = client.get_overview_analytics()
    assert ov["total_requests"] == 0
    assert format_rate(ov["execution_success_rate"]) == "N/A"
    integ = client.get_integration_analytics()
    assert integ["integrations"] == []


# 14. Audit pagination and filter construction
def test_audit_search_constructs_exact_query_params():
    captured_params: dict[str, str] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        captured_params.update(dict(req.url.params))
        return httpx.Response(
            200,
            json={"items": [], "total": 0, "page": 2, "page_size": 50, "total_pages": 0},
        )

    client = _mock_client(handler)
    client.search_audit_events(
        request_id="REQ-2026-00001",
        action="REQUEST_APPROVED",
        actor_id="EMP-005",
        category="invoice",
        outcome="success",
        period="30d",
        sort="asc",
        page=2,
        page_size=50,
    )
    assert captured_params == {
        "request_id": "REQ-2026-00001",
        "action": "REQUEST_APPROVED",
        "actor_id": "EMP-005",
        "category": "invoice",
        "outcome": "success",
        "period": "30d",
        "sort": "asc",
        "page": "2",
        "page_size": "50",
    }


# 15. Switching employee identity NEVER reuses another employee's cached data
def test_switching_employee_identity_purges_cached_and_sensitive_state():
    state: dict[str, Any] = {}
    init_session_state(state, "EMP-005")
    state[KEY_LAST_SUBMISSION] = {"data": {"request_id": "REQ-SECRET"}}
    state[KEY_CONFIRM_ACTION] = {"type": "approve", "request_id": "REQ-SECRET"}
    state[KEY_SELECTED_EXECUTION_ID] = "exec-secret"

    calls = {"count": 0}

    def load_data() -> dict[str, str]:
        calls["count"] += 1
        return {"owner": state["wfg_employee_id"], "seq": str(calls["count"])}

    first = get_cached_for_employee(state, employee_id="EMP-005", cache_key="overview:all", loader=load_data)
    cached = get_cached_for_employee(state, employee_id="EMP-005", cache_key="overview:all", loader=load_data)
    assert first == cached
    assert calls["count"] == 1

    # Switch identity to EMP-001 (staff) -> cache & sensitive state purged!
    changed = switch_employee_identity(state, "EMP-001")
    assert changed is True
    assert state[KEY_LAST_SUBMISSION] is None
    assert state[KEY_CONFIRM_ACTION] is None
    assert state[KEY_SELECTED_EXECUTION_ID] is None

    second = get_cached_for_employee(state, employee_id="EMP-001", cache_key="overview:all", loader=load_data)
    assert second["owner"] == "EMP-001"
    assert calls["count"] == 2


# 16. Seeded employee selector exposes only documented fictional identities
def test_seeded_dev_employees_match_documented_fictional_directory():
    emps = get_seeded_dev_employees()
    assert len(emps) == 10
    assert all(e["email"].endswith("@workflowguard.example") for e in emps)
    roles = {e["role"] for e in emps}
    assert roles == {"staff", "manager", "finance_approver", "it_admin"}
