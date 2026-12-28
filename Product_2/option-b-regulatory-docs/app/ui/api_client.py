"""Centralized FastAPI HTTP client for the RegIntel Streamlit interface.

Rules enforced:
    - Zero direct SQLite or SQLAlchemy access.
    - Configurable base URL via `REGINTEL_API_BASE_URL` env var.
    - Attaches `X-Demo-User-Id` on every authenticated request (never sends a client role).
    - Structured `RegIntelAPIError` handling without leaking tracebacks or raw server internals.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

import httpx

DEFAULT_API_BASE_URL = "http://127.0.0.1:8000"
DEFAULT_TIMEOUT_SECONDS = 10.0


@dataclass(frozen=True)
class RegIntelAPIError(Exception):
    """Structured error surfaced to the Streamlit UI layer."""

    message: str
    status_code: int | None = None
    error_kind: str = "api_error"

    def __str__(self) -> str:
        return self.message


def get_api_base_url() -> str:
    return os.getenv("REGINTEL_API_BASE_URL", DEFAULT_API_BASE_URL).rstrip("/")


class RegIntelAPIClient:
    """Thin HTTP client wrapping all authorized RegIntel `/api/v1` endpoints."""

    def __init__(
        self,
        base_url: str | None = None,
        user_id: str | None = None,
        timeout: float = DEFAULT_TIMEOUT_SECONDS,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.base_url = (base_url or get_api_base_url()).rstrip("/")
        self.user_id = user_id
        self.timeout = timeout
        self._transport = transport

    def _headers(self, *, authenticated: bool = True) -> dict[str, str]:
        headers = {"Accept": "application/json"}
        if authenticated and self.user_id:
            headers["X-Demo-User-Id"] = self.user_id
        return headers

    def _extract_error_message(self, response: httpx.Response) -> str:
        status = response.status_code
        if status == 401:
            return "Authentication required: invalid, missing, or inactive demo identity."
        if status == 403:
            return "Access denied by backend authorization policy."
        if status == 404:
            return "The requested resource was not found or is not accessible for the active role."
        if status == 409:
            return "Conflict: source integrity or state check failed on the backend."
        if status == 422:
            try:
                body = response.json()
                detail = body.get("detail")
                if isinstance(detail, str):
                    return detail
                if isinstance(detail, list) and detail:
                    msgs = [
                        str(item.get("msg", "Invalid input."))
                        for item in detail
                        if isinstance(item, dict)
                    ]
                    if msgs:
                        return "Validation error: " + "; ".join(msgs[:3])
            except Exception:
                pass
            return "Request failed input validation."
        return "The backend service returned an unexpected error. Please retry or check service status."

    def _request(
        self,
        method: str,
        path: str,
        *,
        authenticated: bool = True,
        params: dict[str, Any] | None = None,
        json_body: dict[str, Any] | None = None,
    ) -> Any:
        url = f"{self.base_url}{path}"
        clean_params = (
            {k: v for k, v in params.items() if v is not None and v != ""}
            if params
            else None
        )
        try:
            with httpx.Client(timeout=self.timeout, transport=self._transport) as client:
                response = client.request(
                    method,
                    url,
                    headers=self._headers(authenticated=authenticated),
                    params=clean_params,
                    json=json_body,
                )
        except httpx.TimeoutException as exc:
            raise RegIntelAPIError(
                message="Backend API request timed out. Confirm the FastAPI server is responsive.",
                status_code=None,
                error_kind="timeout",
            ) from exc
        except httpx.ConnectError as exc:
            raise RegIntelAPIError(
                message=(
                    f"Unable to connect to the RegIntel API at {self.base_url}. "
                    "Start FastAPI with: uvicorn app.main:app --host 127.0.0.1 --port 8000"
                ),
                status_code=None,
                error_kind="unavailable",
            ) from exc
        except httpx.HTTPError as exc:
            raise RegIntelAPIError(
                message="Network error while communicating with the RegIntel API.",
                status_code=None,
                error_kind="network_error",
            ) from exc

        if response.status_code >= 400:
            kind_map = {
                401: "unauthorized",
                403: "forbidden",
                404: "not_found",
                409: "conflict",
                422: "validation_error",
            }
            raise RegIntelAPIError(
                message=self._extract_error_message(response),
                status_code=response.status_code,
                error_kind=kind_map.get(response.status_code, "server_error"),
            )

        return response.json()

    # --- Public / health & demo identity list ---

    def get_health(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/health", authenticated=False)

    def list_demo_users(self) -> list[dict[str, Any]]:
        return self._request("GET", "/api/v1/users/demo", authenticated=False)

    # --- Authenticated identity ---

    def get_current_identity(self) -> dict[str, Any]:
        return self._request("GET", "/api/v1/users/me")

    # --- Documents & sections ---

    def list_documents(
        self,
        *,
        document_type: str | None = None,
        access_level: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/v1/documents",
            params={
                "document_type": document_type,
                "access_level": access_level,
                "limit": limit,
                "offset": offset,
            },
        )

    def get_document(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/documents/{document_id}")

    def list_sections(self, document_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/documents/{document_id}/sections")

    def get_section(self, document_id: str, section_ref: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/documents/{document_id}/sections/{section_ref}")

    # --- Obligation register & review ---

    def list_obligations(
        self,
        *,
        document_id: str | None = None,
        section_ref: str | None = None,
        obligation_type: str | None = None,
        review_status: str | None = None,
        confidence_level: str | None = None,
        review_required: bool | None = None,
        has_deadline: bool | None = None,
        deadline_type: str | None = None,
        access_level: str | None = None,
        sort_by: str = "obligation_id",
        sort_order: str = "asc",
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/v1/obligations",
            params={
                "document_id": document_id,
                "section_ref": section_ref,
                "obligation_type": obligation_type,
                "review_status": review_status,
                "confidence_level": confidence_level,
                "review_required": review_required,
                "has_deadline": has_deadline,
                "deadline_type": deadline_type,
                "access_level": access_level,
                "sort_by": sort_by,
                "sort_order": sort_order,
                "limit": limit,
                "offset": offset,
            },
        )

    def get_obligation(self, obligation_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/obligations/{obligation_id}")

    def submit_obligation_review(
        self,
        obligation_id: str,
        *,
        status: str,
        note: str | None = None,
    ) -> dict[str, Any]:
        return self._request(
            "POST",
            f"/api/v1/obligations/{obligation_id}/review",
            json_body={"status": status, "note": note},
        )

    # --- Search ---

    def search_sections(
        self,
        *,
        query: str,
        document_id: str | None = None,
        document_type: str | None = None,
        access_level: str | None = None,
        exact_phrase: bool = False,
        limit: int = 20,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/v1/search",
            params={
                "q": query,
                "document_id": document_id,
                "document_type": document_type,
                "access_level": access_level,
                "exact_phrase": exact_phrase,
                "limit": limit,
                "offset": offset,
            },
        )

    # --- Grounded Q&A ---

    def ask_question(self, question: str, *, max_results: int = 6) -> dict[str, Any]:
        return self._request(
            "POST",
            "/api/v1/questions",
            json_body={"question": question, "max_results": max_results},
        )

    def list_question_history(self, *, limit: int = 20, offset: int = 0) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/v1/questions",
            params={"limit": limit, "offset": offset},
        )

    def get_question(self, question_id: str) -> dict[str, Any]:
        return self._request("GET", f"/api/v1/questions/{question_id}")

    # --- Audit logs ---

    def list_audit_logs(
        self,
        *,
        action: str | None = None,
        status: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        return self._request(
            "GET",
            "/api/v1/audit-logs",
            params={
                "action": action,
                "status": status,
                "limit": limit,
                "offset": offset,
            },
        )
