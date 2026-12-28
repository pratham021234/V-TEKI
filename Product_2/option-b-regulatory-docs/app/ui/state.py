"""Session-state helpers with strict stale-data clearing on identity switches.

All role-scoped selections, caches, highlight targets, and previous answers MUST
be listed in `SCOPED_SESSION_KEYS` so downgrading from Compliance Officer to
Analyst or Viewer can never retain stale restricted content.
"""

from __future__ import annotations

from collections.abc import MutableMapping
from typing import Any

SCOPED_SESSION_KEYS: tuple[str, ...] = (
    "current_identity",
    "selected_document_id",
    "selected_section_ref",
    "selected_obligation_id",
    "highlight_obligation_id",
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
    "register_tab",
    "codex_show_raw",
    "audit_subview",
)

NAV_PAGES: tuple[str, ...] = (
    "Overview",
    "Codex",
    "Register",
    "Audit",
    "Regulatory Assistant",
    "Methodology",
)

# Back-compat mapping from earlier page names to Chancery & Ink lenses.
PAGE_ALIAS: dict[str, str] = {
    "Documents": "Codex",
    "Document Reader": "Codex",
    "Obligation Register": "Register",
    "Obligation Detail": "Obligation Detail",
    "Security & Access": "Audit",
    "Audit Trail": "Audit",
}

DETAIL_PAGES: frozenset[str] = frozenset({"Document Reader", "Obligation Detail"})


def normalize_page_name(page: str | None) -> str:
    if not page:
        return "Overview"
    if page in NAV_PAGES or page == "Obligation Detail":
        return page
    return PAGE_ALIAS.get(page, "Overview")


def clear_scoped_session_state(state: MutableMapping[str, Any]) -> None:
    """Purge all role-scoped selections, caches, and previous answers from session state."""
    for key in SCOPED_SESSION_KEYS:
        if key in state:
            del state[key]
    if state.get("active_page") in DETAIL_PAGES or state.get("active_page") in {"Codex"}:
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
    state["clearance_transition"] = True
    return True


def navigate_to(
    state: MutableMapping[str, Any],
    page: str,
    *,
    document_id: str | None = None,
    section_ref: str | None = None,
    obligation_id: str | None = None,
    highlight_obligation_id: str | None = None,
    audit_subview: str | None = None,
) -> None:
    """Transition to a target lens or contextual detail view with resource identifiers."""
    state["active_page"] = normalize_page_name(page)
    if document_id is not None:
        state["selected_document_id"] = document_id
    if section_ref is not None:
        state["selected_section_ref"] = section_ref
    if obligation_id is not None:
        state["selected_obligation_id"] = obligation_id
    if highlight_obligation_id is not None:
        state["highlight_obligation_id"] = highlight_obligation_id
    elif page in {"Documents", "Codex"} and obligation_id is None:
        state.pop("highlight_obligation_id", None)
    if audit_subview is not None:
        state["audit_subview"] = audit_subview
