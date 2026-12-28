"""RegIntel Enterprise Streamlit Interface entrypoint (Phase 8).

Run locally (with FastAPI already running on port 8000):
    streamlit run app/ui/dashboard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Ensure `app` package resolves when launched via `streamlit run app/ui/dashboard.py`.
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from app.ui.api_client import RegIntelAPIClient, RegIntelAPIError
from app.ui.components.header import render_api_error, render_page_header
from app.ui.components.navigation import render_sidebar
from app.ui.pages.audit_trail import render_audit_trail
from app.ui.pages.document_reader import render_document_reader
from app.ui.pages.documents import render_documents
from app.ui.pages.methodology import render_methodology
from app.ui.pages.obligation_detail import render_obligation_detail
from app.ui.pages.obligation_register import render_obligation_register
from app.ui.pages.overview import render_overview
from app.ui.pages.regulatory_assistant import render_regulatory_assistant
from app.ui.pages.security_center import render_security_center
from app.ui.styles import ENTERPRISE_CSS


def main() -> None:
    st.set_page_config(
        page_title="RegIntel — Regulatory Obligation Intelligence",
        page_icon="§",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(ENTERPRISE_CSS, unsafe_allow_html=True)

    bootstrap_client = RegIntelAPIClient()
    health = None
    demo_users = []
    bootstrap_error: RegIntelAPIError | None = None

    try:
        health = bootstrap_client.get_health()
        demo_users = bootstrap_client.list_demo_users()
    except RegIntelAPIError as exc:
        bootstrap_error = exc

    selected_user_id = render_sidebar(health, demo_users, bootstrap_error)

    if bootstrap_error is not None or not demo_users or not selected_user_id:
        render_page_header(
            "Backend API Unavailable",
            "RegIntel requires the FastAPI backend; the UI never accesses SQLite directly.",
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

    api_client = RegIntelAPIClient(user_id=selected_user_id)
    try:
        identity = api_client.get_current_identity()
        st.session_state["current_identity"] = identity
    except RegIntelAPIError as exc:
        render_page_header("Identity Verification Failed", "Backend rejected active demo identity.")
        render_api_error(exc.message, status_code=exc.status_code)
        return

    active_page = st.session_state.get("active_page", "Overview")

    if active_page == "Overview":
        render_overview(api_client, identity, health)
    elif active_page == "Documents":
        render_documents(api_client, identity)
    elif active_page == "Document Reader":
        render_document_reader(api_client, identity)
    elif active_page == "Obligation Register":
        render_obligation_register(api_client, identity)
    elif active_page == "Obligation Detail":
        render_obligation_detail(api_client, identity)
    elif active_page == "Regulatory Assistant":
        render_regulatory_assistant(api_client, identity)
    elif active_page == "Security & Access":
        render_security_center(api_client, identity, demo_users, health)
    elif active_page == "Audit Trail":
        render_audit_trail(api_client, identity)
    elif active_page == "Methodology":
        render_methodology(identity)
    else:
        render_overview(api_client, identity, health)


if __name__ == "__main__":
    main()
