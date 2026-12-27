"""HTTP client wrapper for RiskRadar FastAPI backend.

The Streamlit presentation layer NEVER imports ORM models, database sessions,
or risk calculation services directly. All data originates from /api/v1.
"""

from __future__ import annotations

import os
from typing import Any, Optional

import httpx


DEFAULT_API_BASE_URL = os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/")


class ApiError(Exception):
    def __init__(self, status_code: int, message: str, code: str = "api_error", details: Any = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.code = code
        self.details = details


class RiskRadarClient:
    def __init__(self, base_url: str = DEFAULT_API_BASE_URL, token: Optional[str] = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token

    def _headers(self) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: Optional[dict[str, Any]] = None,
        json_body: Optional[dict[str, Any]] = None,
        timeout: float = 30.0,
    ) -> dict[str, Any]:
        url = f"{self.base_url}/api/v1{path}"
        cleaned_params = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
        try:
            with httpx.Client(timeout=timeout) as client:
                resp = client.request(
                    method,
                    url,
                    headers=self._headers(),
                    params=cleaned_params or None,
                    json=json_body,
                )
        except httpx.RequestError as exc:
            raise ApiError(
                0,
                f"Cannot reach RiskRadar API at {self.base_url}. Ensure the backend server is running.",
                code="connection_error",
            ) from exc

        if resp.status_code >= 400:
            try:
                body = resp.json()
                err = body.get("error", {})
                msg = err.get("message") or body.get("detail") or f"HTTP {resp.status_code} error"
                code = err.get("code", "http_error")
                details = err.get("details")
            except Exception:
                msg = f"HTTP {resp.status_code}: {resp.text[:200]}"
                code = "http_error"
                details = None
            raise ApiError(resp.status_code, msg, code=code, details=details)

        return resp.json()

    # Public
    def health(self) -> dict[str, Any]:
        return self._request("GET", "/health", timeout=5.0)

    def login(self, username: str, password: str) -> dict[str, Any]:
        return self._request("POST", "/auth/login", json_body={"username": username, "password": password})

    def methodology(self) -> dict[str, Any]:
        return self._request("GET", "/risk/methodology")

    # Authenticated
    def me(self) -> dict[str, Any]:
        return self._request("GET", "/auth/me")

    def overview(self, as_of: Optional[str] = None) -> dict[str, Any]:
        return self._request("GET", "/analytics/overview", params={"as_of": as_of})

    def analytics_risk_distribution(
        self,
        *,
        as_of: Optional[str] = None,
        category: Optional[str] = None,
        assessment_status: Optional[str] = None,
        reason_code: Optional[str] = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/risk-distribution",
            params={"as_of": as_of, "category": category, "assessment_status": assessment_status, "reason_code": reason_code},
        )

    def analytics_risk_reasons(
        self,
        *,
        as_of: Optional[str] = None,
        category: Optional[str] = None,
        assessment_status: Optional[str] = None,
        reason_code: Optional[str] = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/risk-reasons",
            params={"as_of": as_of, "category": category, "assessment_status": assessment_status, "reason_code": reason_code},
        )

    def analytics_investigations(
        self,
        *,
        status: Optional[str] = None,
        assigned_to: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/investigations",
            params={"status": status, "assigned_to": assigned_to, "date_from": date_from, "date_to": date_to},
        )

    def analytics_sla(
        self,
        *,
        status: Optional[str] = None,
        assigned_to: Optional[str] = None,
        date_from: Optional[str] = None,
        date_to: Optional[str] = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/sla",
            params={"status": status, "assigned_to": assigned_to, "date_from": date_from, "date_to": date_to},
        )

    def analytics_activity(self, limit: int = 20) -> dict[str, Any]:
        return self._request("GET", "/analytics/activity", params={"limit": limit})

    def analytics_methodology(self) -> dict[str, Any]:
        return self._request("GET", "/analytics/methodology")

    def manifest(self) -> dict[str, Any]:
        return self._request("GET", "/ingestion/manifest")

    def ingestion_runs(self, limit: int = 50) -> dict[str, Any]:
        return self._request("GET", "/ingestion/runs", params={"limit": limit})

    def trigger_ingestion(self, dataset_name: Optional[str] = None) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if dataset_name:
            body["dataset_name"] = dataset_name
        return self._request("POST", "/ingestion/run", json_body=body, timeout=60.0)

    def ingestion_quality(self) -> dict[str, Any]:
        return self._request("GET", "/ingestion/quality")

    def quarantine_detail(self, record_id: int) -> dict[str, Any]:
        return self._request("GET", f"/ingestion/quarantine/{record_id}")

    def quarantine(
        self,
        *,
        source_file: Optional[str] = None,
        reason_code: Optional[str] = None,
        search: Optional[str] = None,
        offset: int = 0,
        limit: int = 100,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/ingestion/quarantine",
            params={
                "source_file": source_file,
                "reason_code": reason_code,
                "search": search,
                "offset": offset,
                "limit": limit,
            },
        )

    def customers(self, search: Optional[str] = None, limit: int = 300) -> dict[str, Any]:
        return self._request("GET", "/customers", params={"search": search, "limit": limit})

    def customer_detail(self, customer_id: str) -> dict[str, Any]:
        return self._request("GET", f"/customers/{customer_id}")

    def customer_activity(self, customer_id: str, as_of: Optional[str] = None) -> dict[str, Any]:
        return self._request("GET", f"/customers/{customer_id}/activity", params={"as_of": as_of})

    def customer_devices(self, customer_id: str, as_of: Optional[str] = None) -> dict[str, Any]:
        return self._request("GET", f"/customers/{customer_id}/devices", params={"as_of": as_of})

    def customer_risk(self, customer_id: str, as_of: Optional[str] = None) -> dict[str, Any]:
        return self._request("GET", f"/risk/customers/{customer_id}", params={"as_of": as_of})

    def score_customer(self, customer_id: str, as_of: str) -> dict[str, Any]:
        return self._request("POST", "/risk/score", json_body={"customer_id": customer_id, "as_of": as_of})

    def score_batch(self, as_of: str, include_default_history: bool = False) -> dict[str, Any]:
        return self._request(
            "POST",
            "/risk/score/batch",
            json_body={"as_of": as_of, "include_default_history": include_default_history},
            timeout=60.0,
        )

    def queue(
        self,
        *,
        as_of: Optional[str] = None,
        category: Optional[str] = None,
        assessment_status: Optional[str] = None,
        include_unassessed: bool = True,
        search: Optional[str] = None,
        min_score: float = 0.0,
        max_score: float = 100.0,
        investigation_status: Optional[str] = None,
        min_activity: int = 0,
        sort_by: str = "score_desc",
        offset: int = 0,
        limit: int = 50,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/risk/queue",
            params={
                "as_of": as_of,
                "category": category,
                "assessment_status": assessment_status,
                "include_unassessed": include_unassessed,
                "search": search,
                "min_score": min_score,
                "max_score": max_score,
                "investigation_status": investigation_status,
                "min_activity": min_activity,
                "sort_by": sort_by,
                "offset": offset,
                "limit": limit,
            },
        )

    def compare_models(self, as_of: str, top_k: int = 20, include_retrospective: bool = False) -> dict[str, Any]:
        return self._request(
            "POST",
            "/risk/compare",
            json_body={
                "as_of": as_of,
                "top_k": top_k,
                "include_retrospective": include_retrospective,
            },
            timeout=45.0,
        )

    def anomaly_models(self) -> dict[str, Any]:
        return self._request("GET", "/anomaly/models")

    def anomaly_comparison(self, as_of: str, top_k: int = 20, include_retrospective: bool = False) -> dict[str, Any]:
        return self._request(
            "GET",
            "/anomaly/comparison",
            params={"as_of": as_of, "top_k": top_k, "include_retrospective": include_retrospective},
            timeout=45.0,
        )

    def anomaly_explanation(self, customer_id: str, as_of: Optional[str] = None) -> dict[str, Any]:
        return self._request("GET", f"/anomaly/{customer_id}/explanation", params={"as_of": as_of})

    def risk_explanation(self, customer_id: str, as_of: Optional[str] = None) -> dict[str, Any]:
        return self._request("GET", f"/risk/{customer_id}/explanation", params={"as_of": as_of})

    def investigations(
        self,
        *,
        status: Optional[str] = None,
        customer_id: Optional[str] = None,
        outcome: Optional[str] = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/investigations",
            params={"status": status, "customer_id": customer_id, "outcome": outcome},
        )

    def create_investigation(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/investigations", json_body=payload)

    def update_investigation(self, investigation_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/investigations/{investigation_id}", json_body=payload)

    def investigation_history(self, investigation_id: int) -> dict[str, Any]:
        return self._request("GET", f"/investigations/{investigation_id}/history")

    def audit_logs(
        self,
        *,
        action: Optional[str] = None,
        actor: Optional[str] = None,
        limit: int = 100,
    ) -> dict[str, Any]:
        return self._request("GET", "/audit-logs", params={"action": action, "actor": actor, "limit": limit})

    # ------------------------------------------------------------------
    # Prompt 07 — Enterprise Case Management (/api/v1/cases)
    # ------------------------------------------------------------------
    def case_users(self) -> dict[str, Any]:
        return self._request("GET", "/cases/users")

    def case_dashboard(self) -> dict[str, Any]:
        return self._request("GET", "/cases/dashboard/summary")

    def case_sla_summary(self) -> dict[str, Any]:
        return self._request("GET", "/cases/sla/summary")

    def case_workload(self) -> dict[str, Any]:
        return self._request("GET", "/cases/workload")

    def cases_list(
        self,
        *,
        queue: str = "team",
        status: Optional[str] = None,
        priority: Optional[str] = None,
        assigned_to: Optional[str] = None,
        customer_id: Optional[str] = None,
        overdue_only: bool = False,
        search: Optional[str] = None,
        sort_by: str = "priority_due",
        offset: int = 0,
        limit: int = 25,
    ) -> dict[str, Any]:
        path = "/cases" if queue == "all" else f"/cases/queues/{queue}"
        params: dict[str, Any] = {
            "status": status,
            "priority": priority,
            "overdue_only": overdue_only if overdue_only else None,
            "search": search,
            "sort_by": sort_by,
            "offset": offset,
            "limit": limit,
        }
        if queue in ("all", "team"):
            params["assigned_to"] = assigned_to
        if queue == "all":
            params["customer_id"] = customer_id
        return self._request("GET", path, params=params)

    def case_detail(self, case_id: int) -> dict[str, Any]:
        return self._request("GET", f"/cases/{case_id}")

    def case_create(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/cases", json_body=payload)

    def case_update(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/cases/{case_id}", json_body=payload)

    def case_transition(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/transition", json_body=payload)

    def case_reopen(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/reopen", json_body=payload)

    def case_assign(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/assign", json_body=payload)

    def case_unassign(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/unassign", json_body=payload)

    def case_assignments(self, case_id: int) -> dict[str, Any]:
        return self._request("GET", f"/cases/{case_id}/assignments")

    def case_notes(self, case_id: int) -> dict[str, Any]:
        return self._request("GET", f"/cases/{case_id}/notes")

    def case_add_note(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/notes", json_body=payload)

    def case_correct_note(self, case_id: int, note_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/notes/{note_id}/corrections", json_body=payload)

    def case_evidence(self, case_id: int) -> dict[str, Any]:
        return self._request("GET", f"/cases/{case_id}/evidence")

    def case_add_evidence(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/evidence", json_body=payload)

    def case_decisions(self, case_id: int) -> dict[str, Any]:
        return self._request("GET", f"/cases/{case_id}/decisions")

    def case_add_decision(self, case_id: int, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/cases/{case_id}/decisions", json_body=payload)

    def case_timeline(
        self, case_id: int, *, event_type: Optional[str] = None, offset: int = 0, limit: int = 50
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/cases/{case_id}/timeline",
            params={"event_type": event_type, "offset": offset, "limit": limit},
        )
