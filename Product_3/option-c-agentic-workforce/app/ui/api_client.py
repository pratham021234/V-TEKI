"""Reusable HTTPX API client for the WorkFlowGuard Streamlit dashboard.

Rules enforced here:
- Talks strictly to the FastAPI backend (never queries SQLite directly).
- Propagates ``X-Employee-Id`` via request headers only (never overrides actor
  identity or role inside JSON request bodies).
- Applies explicit request timeouts.
- Converts connection failures, HTTP errors, validation errors, and malformed
  response shapes into typed ``ApiClientError`` exceptions with clear messages.
- Never converts failures into fake successful payloads.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from app.ui.config import DashboardSettings, load_dashboard_settings


class ApiClientError(Exception):
    """Structured error raised for any backend connectivity, HTTP, or schema issue."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int | None = None,
        error_code: str = "api_error",
        details: dict[str, Any] | None = None,
        is_connection_error: bool = False,
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        self.details = details or {}
        self.is_connection_error = is_connection_error


@dataclass(frozen=True)
class ApiCallResult:
    """Thin wrapper preserving HTTP status alongside parsed JSON data."""

    status_code: int
    data: dict[str, Any]


def _extract_error_info(response: httpx.Response) -> tuple[str, str, dict[str, Any]]:
    """Parse WorkFlowGuard's standardized ``ErrorResponse`` or fallback safely."""
    try:
        payload = response.json()
    except ValueError:
        text = (response.text or "").strip()
        summary = text[:300] if text else f"Backend returned HTTP {response.status_code}."
        return summary, f"http_{response.status_code}", {}

    if isinstance(payload, dict):
        detail = payload.get("detail")
        error_code = str(payload.get("error") or f"http_{response.status_code}")
        metadata = payload.get("metadata") if isinstance(payload.get("metadata"), dict) else {}
        if isinstance(detail, str) and detail.strip():
            # Append concise validation field hints when Pydantic metadata is present.
            if response.status_code == 422 and isinstance(metadata.get("errors"), list):
                hints = []
                for err in metadata["errors"][:3]:
                    if isinstance(err, dict):
                        loc = ".".join(str(x) for x in (err.get("loc") or []) if x != "body")
                        msg = str(err.get("msg") or "").strip()
                        if loc and msg:
                            hints.append(f"{loc}: {msg}")
                        elif msg:
                            hints.append(msg)
                if hints:
                    return f"{detail} ({'; '.join(hints)})", error_code, metadata
            return detail, error_code, metadata
        if isinstance(detail, list) and detail:
            return str(detail[0]), error_code, metadata
    return f"Backend returned HTTP {response.status_code}.", f"http_{response.status_code}", {}


def _require_dict_keys(data: Any, required_keys: tuple[str, ...], endpoint: str) -> dict[str, Any]:
    if not isinstance(data, dict):
        raise ApiClientError(
            f"Unexpected response shape from {endpoint}: expected a JSON object.",
            error_code="malformed_response",
        )
    missing = [k for k in required_keys if k not in data]
    if missing:
        raise ApiClientError(
            f"Unexpected response shape from {endpoint}: missing field(s) {', '.join(missing)}.",
            error_code="malformed_response",
            details={"missing_fields": missing},
        )
    return data


def _clean_params(raw: dict[str, Any]) -> dict[str, Any]:
    cleaned: dict[str, Any] = {}
    for key, val in raw.items():
        if val is None:
            continue
        if isinstance(val, str):
            stripped = val.strip()
            if not stripped:
                continue
            cleaned[key] = stripped
        else:
            cleaned[key] = val
    return cleaned


class WorkFlowGuardAPIClient:
    """Stateless-per-call HTTPX client scoped to a selected development employee."""

    def __init__(
        self,
        *,
        settings: DashboardSettings | None = None,
        employee_id: str | None = None,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.settings = settings or load_dashboard_settings()
        self.employee_id = employee_id.strip() if isinstance(employee_id, str) and employee_id.strip() else None
        self._transport = transport
        # Reuse a single keep-alive Client without OS proxy discovery overhead on localhost.
        self._client = httpx.Client(
            timeout=self.settings.timeout_seconds,
            transport=self._transport,
            trust_env=False,
        )

    def close(self) -> None:
        self._client.close()

    def _headers(self, *, extra: dict[str, str] | None = None, include_identity: bool = True) -> dict[str, str]:
        headers: dict[str, str] = {"Accept": "application/json"}
        if include_identity and self.employee_id:
            headers[self.settings.identity_header] = self.employee_id
        if extra:
            for k, v in extra.items():
                if v is not None and str(v).strip():
                    headers[k] = str(v).strip()
        return headers

    def _url(self, path: str, *, prefixed: bool = True) -> str:
        norm_path = path if path.startswith("/") else "/" + path
        if prefixed:
            return f"{self.settings.api_base_url}{self.settings.api_prefix}{norm_path}"
        return f"{self.settings.api_base_url}{norm_path}"

    def _request(
        self,
        method: str,
        path: str,
        *,
        prefixed: bool = True,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
        extra_headers: dict[str, str] | None = None,
        include_identity: bool = True,
        required_keys: tuple[str, ...] = (),
    ) -> ApiCallResult:
        url = self._url(path, prefixed=prefixed)
        headers = self._headers(extra=extra_headers, include_identity=include_identity)
        cleaned_params = _clean_params(params) if params else None

        try:
            response = self._client.request(
                method=method.upper(),
                url=url,
                params=cleaned_params,
                json=json_body,
                headers=headers,
            )
        except httpx.TimeoutException as exc:
            raise ApiClientError(
                f"Request to {path} timed out after {self.settings.timeout_seconds:g}s. "
                f"Verify the WorkFlowGuard API is running at {self.settings.api_base_url}.",
                error_code="timeout",
                is_connection_error=True,
            ) from exc
        except httpx.RequestError as exc:
            raise ApiClientError(
                f"Could not reach the WorkFlowGuard API at {self.settings.api_base_url}. "
                "Start the backend server and try again.",
                error_code="connection_error",
                is_connection_error=True,
            ) from exc

        if response.status_code >= 400:
            message, error_code, metadata = _extract_error_info(response)
            raise ApiClientError(
                message,
                status_code=response.status_code,
                error_code=error_code,
                details=metadata,
            )

        try:
            parsed = response.json()
        except ValueError as exc:
            raise ApiClientError(
                f"Backend returned invalid JSON from {path} (HTTP {response.status_code}).",
                status_code=response.status_code,
                error_code="malformed_response",
            ) from exc

        validated = _require_dict_keys(parsed, required_keys, path)
        return ApiCallResult(status_code=response.status_code, data=validated)

    # --- System ---

    def get_health(self) -> dict[str, Any]:
        """Check backend availability and SQLite connectivity (no identity header)."""
        try:
            resp = self._client.get(
                self._url("/health", prefixed=False),
                headers={"Accept": "application/json"},
                timeout=min(self.settings.timeout_seconds, 5.0),
            )
        except httpx.RequestError as exc:
            raise ApiClientError(
                f"Backend unreachable at {self.settings.api_base_url}.",
                error_code="connection_error",
                is_connection_error=True,
            ) from exc
        try:
            data = resp.json()
        except ValueError as exc:
            raise ApiClientError(
                "Health endpoint returned invalid JSON.",
                status_code=resp.status_code,
                error_code="malformed_response",
            ) from exc
        if not isinstance(data, dict):
            raise ApiClientError(
                "Health endpoint returned an unexpected response shape.",
                status_code=resp.status_code,
                error_code="malformed_response",
            )
        return data

    # --- Requests ---

    def list_requests(
        self,
        *,
        category: str | None = None,
        status: str | None = None,
        employee_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/requests",
            params={
                "category": category,
                "status": status,
                "employee_id": employee_id,
                "date_from": date_from,
                "date_to": date_to,
                "page": page,
                "page_size": page_size,
            },
            required_keys=("items", "total", "page", "page_size", "total_pages"),
        ).data

    def get_request_detail(self, request_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/requests/{request_id.strip()}",
            required_keys=("request_id", "status", "employee", "original_text"),
        ).data

    def submit_request(
        self,
        *,
        request_text: str,
        idempotency_key: str | None = None,
    ) -> ApiCallResult:
        """Submit a new request using ``X-Employee-Id`` header (never overrides body role/actor)."""
        extra = {"Idempotency-Key": idempotency_key} if idempotency_key and idempotency_key.strip() else None
        return self._request(
            "POST",
            "/requests",
            json_body={"request_text": request_text},
            extra_headers=extra,
            required_keys=("request_id", "status", "original_text"),
        )

    def classify_request(self, request_id: str, *, reclassify: bool = False) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/requests/{request_id.strip()}/classify",
            params={"reclassify": str(bool(reclassify)).lower()},
            required_keys=("request_id", "status", "category", "extraction"),
        ).data

    def evaluate_policy(self, request_id: str, *, reevaluate: bool = False) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/requests/{request_id.strip()}/evaluate-policy",
            params={"reevaluate": str(bool(reevaluate)).lower()},
            required_keys=("request_id", "status", "policy_decision"),
        ).data

    # --- Approvals ---

    def get_my_pending_approvals(self, *, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        return self._request(
            "GET",
            "/approvals/my-pending",
            params={"page": page, "page_size": page_size},
            required_keys=("approver_id", "items", "total", "page", "page_size", "total_pages"),
        ).data

    def get_my_approval_history(self, *, page: int = 1, page_size: int = 20) -> dict[str, Any]:
        return self._request(
            "GET",
            "/approvals/my-history",
            params={"page": page, "page_size": page_size},
            required_keys=("approver_id", "items", "total", "page", "page_size", "total_pages"),
        ).data

    def approve_request(self, request_id: str, *, comment: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if comment is not None and comment.strip():
            body["comment"] = comment.strip()
        return self._request(
            "POST",
            f"/requests/{request_id.strip()}/approve",
            json_body=body,
            required_keys=("request_id", "approval_id", "status", "decision"),
        ).data

    def reject_request(self, request_id: str, *, comment: str) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/requests/{request_id.strip()}/reject",
            json_body={"comment": comment},
            required_keys=("request_id", "approval_id", "status", "decision"),
        ).data

    # --- Executions ---

    def execute_request(
        self,
        request_id: str,
        *,
        note: str | None = None,
        idempotency_key: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if note is not None and note.strip():
            body["note"] = note.strip()
        extra = {"Idempotency-Key": idempotency_key} if idempotency_key and idempotency_key.strip() else None
        return self._request(
            "POST",
            f"/requests/{request_id.strip()}/execute",
            json_body=body,
            extra_headers=extra,
            required_keys=("execution_id", "request_id", "request_status", "execution_status", "simulated"),
        ).data

    def retry_execution(self, request_id: str, *, reason: str | None = None) -> dict[str, Any]:
        body: dict[str, Any] = {}
        if reason is not None and reason.strip():
            body["reason"] = reason.strip()
        return self._request(
            "POST",
            f"/requests/{request_id.strip()}/retry",
            json_body=body,
            required_keys=("execution_id", "request_id", "request_status", "execution_status", "simulated"),
        ).data

    def get_request_execution(self, request_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/requests/{request_id.strip()}/execution",
            required_keys=("execution_id", "request_id", "execution_status", "simulated"),
        ).data

    def get_execution_by_id(self, execution_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/executions/{execution_id.strip()}",
            required_keys=("execution_id", "request_id", "execution_status", "simulated"),
        ).data

    # --- Analytics ---

    def _analytics_params(
        self,
        *,
        period: str | None = None,
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return {"period": period, "from": from_dt, "to": to_dt}

    def get_overview_analytics(
        self,
        *,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/overview",
            params=self._analytics_params(period=period, from_dt=from_dt, to_dt=to_dt),
            required_keys=("time_window", "total_requests", "requests_by_status"),
        ).data

    def get_workflow_funnel(
        self,
        *,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/workflow-funnel",
            params=self._analytics_params(period=period, from_dt=from_dt, to_dt=to_dt),
            required_keys=("time_window", "current_state_counts", "historical_event_counts"),
        ).data

    def get_category_analytics(
        self,
        *,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/categories",
            params=self._analytics_params(period=period, from_dt=from_dt, to_dt=to_dt),
            required_keys=("time_window", "categories"),
        ).data

    def get_integration_analytics(
        self,
        *,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/integrations",
            params=self._analytics_params(period=period, from_dt=from_dt, to_dt=to_dt),
            required_keys=("time_window", "integrations", "disclaimer"),
        ).data

    def get_failure_analytics(
        self,
        *,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/failures",
            params=self._analytics_params(period=period, from_dt=from_dt, to_dt=to_dt),
            required_keys=("time_window", "failed_logical_executions", "failed_attempts"),
        ).data

    def get_approval_analytics(
        self,
        *,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/analytics/approvals",
            params=self._analytics_params(period=period, from_dt=from_dt, to_dt=to_dt),
            required_keys=("time_window", "pending_count", "approved_count", "rejected_count"),
        ).data

    # --- Audit ---

    def search_audit_events(
        self,
        *,
        request_id: str | None = None,
        action: str | None = None,
        actor_id: str | None = None,
        category: str | None = None,
        outcome: str | None = None,
        period: str | None = "all",
        from_dt: str | None = None,
        to_dt: str | None = None,
        sort: str = "desc",
        page: int = 1,
        page_size: int = 20,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/audit/events",
            params={
                "request_id": request_id,
                "action": action,
                "actor_id": actor_id,
                "category": category,
                "outcome": outcome,
                "period": period,
                "from": from_dt,
                "to": to_dt,
                "sort": sort,
                "page": page,
                "page_size": page_size,
            },
            required_keys=("items", "total", "page", "page_size", "total_pages"),
        ).data

    def get_request_timeline(self, request_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/audit/requests/{request_id.strip()}/timeline",
            required_keys=("request_id", "current_status", "entries"),
        ).data

    def get_execution_timeline(self, execution_id: str) -> dict[str, Any]:
        return self._request(
            "GET",
            f"/audit/executions/{execution_id.strip()}/timeline",
            required_keys=("execution_id", "request_id", "entries", "simulated"),
        ).data
