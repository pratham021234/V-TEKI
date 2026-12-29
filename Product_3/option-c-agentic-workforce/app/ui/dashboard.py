"""WorkFlowGuard Streamlit Operational Dashboard (Stage 9).

Run from ``option-c-agentic-workforce``:
    streamlit run app/ui/dashboard.py
"""

from __future__ import annotations

import sys
from pathlib import Path

# Allow `streamlit run app/ui/dashboard.py` directly from project root on Windows CMD.
PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from app.ui.api_client import ApiClientError, WorkFlowGuardAPIClient
from app.ui.components import render_dev_identity_notice
from app.ui.config import (
    get_employee_label,
    get_seeded_dev_employees,
    load_dashboard_settings,
)
from app.ui.formatting import format_role
from app.ui.pages import approvals, audit, executions, new_request, overview, requests
from app.ui.state import (
    KEY_ACTIVE_PAGE,
    KEY_EMPLOYEE_ID,
    KEY_PENDING_PAGE,
    NAV_PAGES,
    init_session_state,
    switch_employee_identity,
)
from app.ui.styles import ENTERPRISE_CSS


def main() -> None:
    st.set_page_config(
        page_title="WorkFlowGuard — Operations Control Centre",
        page_icon="🛡️",
        layout="wide",
        initial_sidebar_state="expanded",
    )
    st.markdown(ENTERPRISE_CSS, unsafe_allow_html=True)

    settings = load_dashboard_settings()
    employees = get_seeded_dev_employees()
    by_id = {e["employee_id"]: e for e in employees}
    default_emp_id = "EMP-005" if "EMP-005" in by_id else employees[0]["employee_id"]

    init_session_state(st.session_state, default_emp_id)

    with st.sidebar:
        st.markdown('<div class="wfg-brand">WorkFlowGuard</div>', unsafe_allow_html=True)
        st.markdown('<div class="wfg-brand-sub">Operations Control Centre</div>', unsafe_allow_html=True)

        # Development identity selector (strictly simulated via X-Employee-Id header)
        emp_ids = list(by_id.keys())
        current_emp_id = st.session_state.get(KEY_EMPLOYEE_ID, default_emp_id)
        if current_emp_id not in emp_ids:
            current_emp_id = default_emp_id

        chosen_emp_id = st.selectbox(
            "Development Identity (X-Employee-Id)",
            options=emp_ids,
            index=emp_ids.index(current_emp_id),
            format_func=lambda eid: get_employee_label(by_id[eid]),
            key="wfg_sidebar_emp_picker",
        )
        if switch_employee_identity(st.session_state, chosen_emp_id):
            st.rerun()

        current_emp = by_id[chosen_emp_id]
        st.markdown(
            f'<div class="wfg-identity-card">'
            f'<strong>{current_emp["full_name"]}</strong><br>'
            f'ID: <code>{current_emp["employee_id"]}</code> · Role: <strong>{format_role(current_emp["role"])}</strong><br>'
            f'Dept: {current_emp["department"]}'
            f"</div>",
            unsafe_allow_html=True,
        )
        st.caption("Simulated dev identity only — not production authentication.")

        st.divider()

        # Apply programmatic redirects (navigate_to) WITHOUT ever overriding manual radio clicks!
        pending_page = st.session_state.pop(KEY_PENDING_PAGE, None)
        if pending_page in NAV_PAGES:
            st.session_state["wfg_sidebar_nav_radio"] = pending_page
        elif "wfg_sidebar_nav_radio" not in st.session_state:
            st.session_state["wfg_sidebar_nav_radio"] = st.session_state.get(KEY_ACTIVE_PAGE, "Overview")
        nav_choice = st.radio(
            "Navigation",
            options=NAV_PAGES,
            key="wfg_sidebar_nav_radio",
        )
        st.session_state[KEY_ACTIVE_PAGE] = nav_choice

        st.divider()

        # Subtle live backend health indicator
        client = WorkFlowGuardAPIClient(settings=settings, employee_id=current_emp["employee_id"])
    try:
        try:
            health = client.get_health()
            db_ok = bool((health.get("database") or {}).get("connected"))
            if db_ok:
                st.sidebar.caption(f"● API Connected · `{settings.api_base_url}`")
            else:
                st.sidebar.caption(f"◐ API Degraded (DB offline) · `{settings.api_base_url}`")
        except ApiClientError:
            st.sidebar.caption(f"○ API Unreachable · `{settings.api_base_url}`")

        render_dev_identity_notice()

        active_page = st.session_state.get(KEY_ACTIVE_PAGE, "Overview")
        page_map = {
            "Overview": overview.render,
            "Requests": requests.render,
            "New Request": new_request.render,
            "My Approvals": approvals.render,
            "Execution Monitor": executions.render,
            "Audit Explorer": audit.render,
        }
        page_map[active_page](client, current_emp)
    finally:
        client.close()


if __name__ == "__main__":
    main()
