"""Reusable, privacy-safe HTTP client for communicating with the FastAPI backend."""

from __future__ import annotations

from typing import Any

import httpx

from dashboard.config import get_dashboard_config


class APIError(Exception):
    """Safe frontend-facing error raised when backend API calls fail."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str = "api_error",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class DataSentinelAPIClient:
    """Thin HTTP client over the DataSentinel FastAPI endpoints.

    Never reads SQLite or CSV files directly, never logs request/response bodies,
    and converts low-level network or parsing failures into safe user messages.
    """

    def __init__(
        self,
        base_url: str | None = None,
        *,
        timeout_seconds: float | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        cfg = get_dashboard_config()
        self.base_url = (base_url or cfg.api_base_url).rstrip("/")
        self.timeout_seconds = timeout_seconds or cfg.request_timeout_seconds
        self._transport = transport

    def _request(
        self,
        method: str,
        path: str,
        *,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        cleaned_params = (
            {k: v for k, v in params.items() if v is not None and v != ""}
            if params
            else None
        )

        try:
            with httpx.Client(
                timeout=self.timeout_seconds,
                transport=self._transport,
            ) as client:
                response = client.request(
                    method,
                    url,
                    params=cleaned_params,
                    json=json_body,
                )
        except httpx.TimeoutException as exc:
            raise APIError(
                "The DataSentinel backend timed out before responding. Please try again.",
                error_code="timeout",
            ) from exc
        except httpx.ConnectError as exc:
            raise APIError(
                f"Cannot reach the DataSentinel API at {self.base_url}. "
                "Verify the FastAPI server is running.",
                error_code="connection_error",
            ) from exc
        except httpx.HTTPError as exc:
            raise APIError(
                "A network error occurred while communicating with the backend API.",
                error_code="network_error",
            ) from exc

        if response.status_code >= 400:
            detail = self._extract_safe_error_detail(response)
            raise APIError(
                detail,
                status_code=response.status_code,
                error_code=self._extract_error_code(response),
            )

        try:
            return response.json()
        except ValueError as exc:
            raise APIError(
                "The backend returned an unexpected non-JSON response.",
                status_code=response.status_code,
                error_code="invalid_json",
            ) from exc

    @staticmethod
    def _extract_safe_error_detail(response: httpx.Response) -> str:
        try:
            payload = response.json()
            if isinstance(payload, dict):
                detail = payload.get("detail")
                if isinstance(detail, str) and detail.strip():
                    return detail.strip()
        except ValueError:
            pass
        return f"Backend request failed with HTTP status {response.status_code}."

    @staticmethod
    def _extract_error_code(response: httpx.Response) -> str:
        try:
            payload = response.json()
            if isinstance(payload, dict):
                code = payload.get("error")
                if isinstance(code, str) and code.strip():
                    return code.strip()
        except ValueError:
            pass
        return f"http_{response.status_code}"

    # --- Health ---
    def get_health(self) -> dict[str, Any]:
        return self._request("GET", "/health")

    # --- Analytics ---
    def get_governance_analytics(self) -> dict[str, Any]:
        return self._request("GET", "/api/analytics/governance")

    # --- Sources & Scans ---
    def list_sources(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/sources")

    def get_source(self, source_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/sources/{source_id}")

    def create_source(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", "/api/sources", json_body=payload)

    def update_source(self, source_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("PATCH", f"/api/sources/{source_id}", json_body=payload)

    def scan_source(self, source_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/sources/{source_id}/scan")

    def get_source_profile(self, source_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/sources/{source_id}/profile")

    def list_source_scans(self, source_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/sources/{source_id}/scans")

    # --- Classifications ---
    def classify_source(self, source_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/sources/{source_id}/classify")

    def list_source_classifications(
        self,
        source_id: str,
        *,
        include_inactive: bool = False,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/api/sources/{source_id}/classifications",
            params={"include_inactive": str(include_inactive).lower()},
        )

    def list_classifications(
        self,
        *,
        include_inactive: bool = False,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/api/classifications",
            params={"include_inactive": str(include_inactive).lower()},
        )

    # --- Policies & Findings ---
    def list_policies(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/policies")

    def evaluate_all_policies(self) -> dict[str, Any]:
        return self._request("POST", "/api/policies/evaluate")

    def evaluate_source_policies(self, source_id: str) -> dict[str, Any]:
        return self._request("POST", f"/api/sources/{source_id}/evaluate-policies")

    def list_findings(
        self,
        *,
        source_id: str | None = None,
        policy_id: str | None = None,
        severity: str | None = None,
        status: str | None = None,
        review_status: str | None = None,
        active_only: bool = False,
    ) -> list[dict[str, Any]]:
        params: dict[str, Any] = {
            "source_id": source_id,
            "policy_id": policy_id,
            "severity": severity,
            "status": status,
            "review_status": review_status,
        }
        if active_only:
            params["active_only"] = "true"
        return self._request("GET", "/api/findings", params=params)

    def get_finding(self, finding_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/findings/{finding_id}")

    def list_source_findings(self, source_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/sources/{source_id}/findings")

    # --- Reviews ---
    def submit_review(self, finding_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        return self._request("POST", f"/api/findings/{finding_id}/review", json_body=payload)

    def list_finding_reviews(self, finding_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/findings/{finding_id}/reviews")

    # --- Remediations ---
    def create_remediation(
        self,
        finding_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self._request(
            "POST", f"/api/findings/{finding_id}/remediations", json_body=payload
        )

    def list_finding_remediations(self, finding_id: str) -> list[dict[str, Any]]:
        return self._request("GET", f"/api/findings/{finding_id}/remediations")

    def list_remediations(self, *, status: str | None = None) -> list[dict[str, Any]]:
        return self._request("GET", "/api/remediations", params={"status": status})

    def update_remediation(
        self,
        remediation_id: str,
        payload: dict[str, Any],
    ) -> dict[str, Any]:
        return self._request(
            "PATCH", f"/api/remediations/{remediation_id}", json_body=payload
        )

    # --- Audit ---
    def list_audit_logs(
        self,
        *,
        action: str | None = None,
        entity_type: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        limit: int = 200,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            "/api/audit-logs",
            params={
                "action": action,
                "entity_type": entity_type,
                "date_from": date_from,
                "date_to": date_to,
                "limit": limit,
            },
        )
