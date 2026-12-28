"""Session-state helpers with strict stale-data clearing on identity switches."""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any

# Every role-scoped session key MUST be listed here so switching down from
# Compliance Officer -> Analyst/Viewer can NEVER display stale restricted data.
SCOPED_SESSION_KEYS: tuple[str, ...] = (
    "current_identity",
    "selected_document_id",
    "selected_section_ref",
    "selected_obligation_id",
    "last_qa_response",
    "last_qa_question",
    "review_feedback",
    "obl_page_offset",
    "doc_page_offset",
    "audit_page_offset",
    "cached_documents",
    "cached_obligations",
    "cached_history",
    "cached_audit_logs",
    "doc_search_query",
    "qa_draft_question",
)

NAV_PAGES: tuple[str, ...] = (
    "Overview",
    "Documents",
    "Obligation Register",
    "Regulatory Assistant",
    "Security & Access",
    "Audit Trail",
    "Methodology",
)

DETAIL_PAGES: frozenset[str] = frozenset({"Document Reader", "Obligation Detail"})


def clear_scoped_session_state(state: MutableMapping[str, Any]) -> None:
    """Purge all role-scoped selections, caches, and previous answers from session state."""
    for key in SCOPED_SESSION_KEYS:
        if key in state:
            del state[key]
    if state.get("active_page") in DETAIL_PAGES:
        state["active_page"] = "Overview"


def apply_identity_switch(
    state: MutableMapping[str, Any],
    new_user_id: str,
) -> bool:
    """Update active demo identity and wipe all stale scoped state when it changes.

    Returns True if the identity changed and state was cleared.
    """
    previous = state.get("active_user_id")
    if previous == new_user_id:
        return False
    clear_scoped_session_state(state)
    state["active_user_id"] = new_user_id
    return True


def navigate_to(
    state: MutableMapping[str, Any],
    page: str,
    *,
    document_id: str | None = None,
    section_ref: str | None = None,
    obligation_id: str | None = None,
) -> None:
    """Transition to a target page with optional contextual resource identifiers."""
    state["active_page"] = page
    if document_id is not None:
        state["selected_document_id"] = document_id
    if section_ref is not None:
        state["selected_section_ref"] = section_ref
    if obligation_id is not None:
        state["selected_obligation_id"] = obligation_id
