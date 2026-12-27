"""Screen 6 — Case History & System Audit Log Viewer."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Investigation History & Audit Viewer",
        "Complete traceability of analyst case decisions and append-only system audit logs.",
    )

    tab_cases, tab_audit = st.tabs(["Analyst Investigations", "System Audit Logs (Admin)"])

    with tab_cases:
        fc1, fc2 = st.columns(2)
        status_f = fc1.selectbox("Filter Status", options=["", "open", "under_review", "closed"], format_func=lambda x: "All" if x == "" else x.replace("_", " ").title())
        outcome_f = fc2.selectbox(
            "Filter Outcome",
            options=["", "confirmed_fraud", "confirmed_legitimate", "inconclusive", "requires_follow_up"],
            format_func=lambda x: "All" if x == "" else x.replace("_", " ").title(),
        )
        try:
            resp = client.investigations(status=status_f or None, outcome=outcome_f or None)
            cases = resp.get("items", [])
        except ApiError as exc:
            st.error(f"Could not load investigations: {exc.message}")
            cases = []

        if not cases:
            st.info("No investigations match the selected filters yet. Open one from the Customer Investigation screen.")
        else:
            st.dataframe(pd.DataFrame(cases), use_container_width=True, hide_index=True)
            st.markdown("##### Expand Append-Only Decision History")
            selected_case_id = st.selectbox(
                "Select Case ID",
                options=[c["id"] for c in cases],
                format_func=lambda cid: next(
                    f"Case #{c['id']} — {c['customer_id']} ({c['status'].upper()})" for c in cases if c["id"] == cid
                ),
            )
            try:
                hist_resp = client.investigation_history(int(selected_case_id))
                st.dataframe(pd.DataFrame(hist_resp.get("history", [])), use_container_width=True, hide_index=True)
            except ApiError as exc:
                st.error(exc.message)

    with tab_audit:
        ac1, ac2 = st.columns(2)
        action_f = ac1.text_input("Action filter", placeholder="e.g. ingestion_completed, investigation_updated")
        actor_f = ac2.text_input("Actor filter", placeholder="e.g. admin, analyst")
        try:
            audit_resp = client.audit_logs(action=action_f.strip() or None, actor=actor_f.strip() or None, limit=150)
            items = audit_resp.get("items", [])
            if not items:
                st.info("No audit entries match the current filter.")
            else:
                a_df = pd.DataFrame(
                    [
                        {
                            "ID": a["id"],
                            "Timestamp": a["created_at"],
                            "Action": a["action"],
                            "Actor": a["actor"],
                            "Role": a["actor_role"],
                            "Entity": f"{a['entity_type']}:{a['entity_id'] or '-'}",
                            "Status": a["status"],
                            "Details": str(a["details"]),
                        }
                        for a in items
                    ]
                )
                st.dataframe(a_df, use_container_width=True, hide_index=True)
        except ApiError as exc:
            if exc.status_code == 403:
                st.warning(f"Audit log access restricted by backend RBAC (HTTP 403): {exc.message}")
            else:
                st.error(f"Could not load audit logs: {exc.message}")
