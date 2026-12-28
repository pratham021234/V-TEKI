"""RegIntel — CHANCERY & INK Streamlit workspace entrypoint.

Run locally (with FastAPI running):
    streamlit run app/ui/dashboard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.navigation import render_clearance_rail, render_command_dock
from app.ui.pages.audit_trail import render_audit_ledger
from app.ui.pages.documents import render_codex
from app.ui.pages.methodology import render_methodology
from app.ui.pages.obligation_detail import render_obligation_detail
from app.ui.pages.obligation_register import render_obligation_register
from app.ui.pages.overview import render_overview
from app.ui.pages.regulatory_assistant import render_regulatory_assistant
from app.ui.state import normalize_page_name
from app.ui.styles import ENTERPRISE_CSS


def main() -> None:
    st.set_page_config(
        page_title="RegIntel — Chancery & Ink",
        page_icon="§",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(ENTERPRISE_CSS, unsafe_allow_html=True)

    bootstrap_client = RegIntelAPIClient()
    health = None
    demo_users: list[dict] = []
    bootstrap_error: RegIntelAPIError | None = None

    try:
        health = bootstrap_client.get_health()
        demo_users = bootstrap_client.list_demo_users()
    except RegIntelAPIError as exc:
        bootstrap_error = exc

    # Resolve active demo user ID first (without exposing any data if backend is down).
    if bootstrap_error is not None or not demo_users:
        render_clearance_rail(health, demo_users, bootstrap_error, accessible_doc_count=None)
        render_page_header(
            "Backend API Unavailable",
            "RegIntel requires the FastAPI backend; the UI never accesses SQLite directly.",
            kicker="REGINTEL · SERVICE CONNECTION",
        )
        if bootstrap_error is not None:
            render_api_error(bootstrap_error.message, status_code=bootstrap_error.status_code)
        st.info(
            "Start the backend in a terminal with:\n\n"
            "```powershell\n"
            ".\\.venv\\Scripts\\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000\n"
            "```"
        )
        if st.button("Retry Connection", type="primary"):
            st.rerun()
        return

    # Fetch real active identity & authorized doc count for the Clearance Rail.
    active_uid = st.session_state.get("active_user_id")
    valid_ids = [u["user_id"] for u in demo_users]
    if active_uid not in valid_ids:
        active_uid = valid_ids[0]
        st.session_state["active_user_id"] = active_uid

    api_client = RegIntelAPIClient(user_id=active_uid)
    accessible_doc_count: int | None = None
    identity = None
    identity_error: RegIntelAPIError | None = None
    try:
        identity = api_client.get_current_identity()
        st.session_state["current_identity"] = identity
        docs_meta = api_client.list_documents(limit=1, offset=0)
        accessible_doc_count = int(docs_meta.get("total", 0))
    except RegIntelAPIError as exc:
        identity_error = exc

    # Top Clearance Rail (role switcher + live scope)
    selected_user_id = render_clearance_rail(
        health,
        demo_users,
        bootstrap_error,
        accessible_doc_count=accessible_doc_count,
    )
    if selected_user_id and selected_user_id != active_uid:
        # `render_clearance_rail` already calls `st.rerun()` on change; guard fallback.
        st.rerun()

    if identity_error is not None or identity is None:
        render_page_header(
            "Identity Verification Failed",
            "The backend rejected the active demo identity.",
            kicker="REGINTEL · AUTHORIZATION",
        )
        if identity_error is not None:
            render_api_error(identity_error.message, status_code=identity_error.status_code)
        render_command_dock()
        return

    active_page = normalize_page_name(st.session_state.get("active_page", "Overview"))
    st.session_state["active_page"] = active_page

    if active_page == "Overview":
        render_overview(api_client, identity, health)
    elif active_page == "Codex":
        render_codex(api_client, identity)
    elif active_page == "Register":
        render_obligation_register(api_client, identity)
    elif active_page == "Obligation Detail":
        render_obligation_detail(api_client, identity)
    elif active_page == "Regulatory Assistant":
        render_regulatory_assistant(api_client, identity)
    elif active_page == "Audit":
        render_audit_ledger(api_client, identity, demo_users, health)
    elif active_page == "Methodology":
        render_methodology(identity)
    else:
        render_overview(api_client, identity, health)

    # Floating bottom Command Dock across all authorized views
    render_command_dock()


if __name__ == "__main__":
    main()
