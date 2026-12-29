"""WorkFlowGuard — Tactile Switchboard Operational Dashboard (UI Shell).

Run from ``option-c-agentic-workforce``:
    streamlit run app/ui/dashboard.py
"""

from __future__ import annotations

import html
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
from app.ui.styles import SWITCHBOARD_CSS


def main() -> None:
    st.set_page_config(
        page_title="WorkFlowGuard — Tactile Switchboard",
        page_icon="▪",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(SWITCHBOARD_CSS, unsafe_allow_html=True)

    settings = load_dashboard_settings()
    employees = get_seeded_dev_employees()
    by_id = {e["employee_id"]: e for e in employees}
    default_emp_id = "EMP-005" if "EMP-005" in by_id else employees[0]["employee_id"]

    init_session_state(st.session_state, default_emp_id)

    current_emp_id = st.session_state.get(KEY_EMPLOYEE_ID, default_emp_id)
    if current_emp_id not in by_id:
        current_emp_id = default_emp_id
    current_emp = by_id[current_emp_id]

    client = WorkFlowGuardAPIClient(settings=settings, employee_id=current_emp["employee_id"])
    try:
        # Probe actual backend health before rendering the Operator Keycard Rail.
        try:
            health = client.get_health()
            db_info = health.get("database") or {}
            db_ok = bool(db_info.get("connected"))
            tables_n = db_info.get("tables_count")
            if db_ok:
                dot_color = "#059669"
                status_lbl = f"API ONLINE · {db_info.get('dialect', 'db').upper()}" + (
                    f" {tables_n} TBL" if tables_n is not None else ""
                )
            else:
                dot_color = "#D97706"
                status_lbl = "API DEGRADED · DB OFFLINE"
            meta_txt = f"{settings.api_base_url} · v{health.get('version', '—')}"
        except ApiClientError:
            dot_color = "#DC2626"
            status_lbl = "API UNREACHABLE"
            meta_txt = f"{settings.api_base_url} · CHECK BACKEND"

        # ── A. Operator Keycard Rail (top structural bar, replaces sidebar) ──
        with st.container(key="wfg_operator_rail"):
            col_brand, col_picker, col_card, col_tel = st.columns([2.1, 2.35, 1.8, 1.85], vertical_alignment="center")
            with col_brand:
                st.markdown(
                    '<div class="wfg-rail-brand">'
                    '<div class="wfg-rail-mark"><span class="wfg-rail-mark-pip"></span></div>'
                    '<div>'
                    '<div class="wfg-rail-wordmark">WorkFlowGuard</div>'
                    '<div class="wfg-rail-desc">Policy-Governed Workforce Automation</div>'
                    '</div></div>',
                    unsafe_allow_html=True,
                )
            with col_picker:
                emp_ids = list(by_id.keys())
                chosen_emp_id = st.selectbox(
                    "Operator Keycard (X-Employee-Id)",
                    options=emp_ids,
                    index=emp_ids.index(current_emp_id),
                    format_func=lambda eid: get_employee_label(by_id[eid]),
                    key="wfg_sidebar_emp_picker",
                )
                if switch_employee_identity(st.session_state, chosen_emp_id):
                    st.rerun()
            with col_card:
                st.markdown(
                    f'<div class="wfg-keycard-badge">'
                    f'<span><strong>{html.escape(current_emp["employee_id"])}</strong> · {html.escape(format_role(current_emp["role"]))}</span>'
                    f'<span class="wfg-keycard-sub">{html.escape(current_emp["department"])} · DEV IDENTITY</span>'
                    f"</div>",
                    unsafe_allow_html=True,
                )
            with col_tel:
                st.markdown(
                    f'<div class="wfg-telemetry-box">'
                    f'<span class="wfg-status-pill">'
                    f'<span class="wfg-status-dot" style="background:{dot_color};"></span>'
                    f"{html.escape(status_lbl)}</span>"
                    f'<span class="wfg-telemetry-meta">{html.escape(meta_txt)}</span>'
                    f"</div>",
                    unsafe_allow_html=True,
                )

        render_dev_identity_notice()

        # ── B. Floating Bottom Control Console (segmented switch navigation) ─
        pending_page = st.session_state.pop(KEY_PENDING_PAGE, None)
        if pending_page in NAV_PAGES:
            st.session_state["wfg_console_nav_radio"] = pending_page
        elif "wfg_console_nav_radio" not in st.session_state:
            st.session_state["wfg_console_nav_radio"] = st.session_state.get(KEY_ACTIVE_PAGE, "Overview")

        with st.container(key="wfg_console_dock"):
            nav_choice = st.radio(
                "Navigation",
                options=NAV_PAGES,
                horizontal=True,
                label_visibility="collapsed",
                key="wfg_console_nav_radio",
            )
        st.session_state[KEY_ACTIVE_PAGE] = nav_choice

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
