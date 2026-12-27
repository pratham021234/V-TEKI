"""Screen 6 — Consolidated Case History & System Audit Viewer."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Investigation History & Audit Viewer",
        "Consolidated traceability across Prompt 07 enterprise cases, full immutable history, and Admin-protected system audit logs.",
    )

    tab_cases, tab_audit, tab_legacy = st.tabs(
        ["Enterprise Case History", "System Audit Logs (Admin)", "Legacy Investigations"]
    )

    with tab_cases:
        try:
            resp = client.cases_list(queue="all", limit=100)
            cases = resp.get("items", [])
        except ApiError as exc:
            st.error(f"Could not load cases: {exc.message}")
            cases = []

        if not cases:
            st.info("No enterprise cases recorded yet. Open one from **Case Management**, **Investigation Queue**, or **Customer Investigation**.")
        else:
            st.dataframe(
                pd.DataFrame([
                    {
                        "Reference": c["case_reference"],
                        "Customer": c["customer_id"],
                        "Status": c["status"],
                        "Priority": c["priority"],
                        "Assignee": c["assigned_to"] or "UNASSIGNED",
                        "SLA": c["sla"]["sla_status"],
                        "Created": c["created_at"],
                        "Last Activity": c["last_activity_at"],
                        "Reopens": c["reopen_count"],
                    }
                    for c in cases
                ]),
                use_container_width=True,
                hide_index=True,
            )
            sel_id = st.selectbox(
                "Inspect Full Case History",
                options=[c["id"] for c in cases],
                format_func=lambda cid: next(f"{c['case_reference']} — {c['customer_id']} ({c['status']})" for c in cases if c["id"] == cid),
            )
            if st.button("Open Full Case Workspace →", type="primary"):
                st.session_state["selected_case_id"] = int(sel_id)
                st.session_state["active_page"] = "Case Management"
                st.rerun()
            try:
                tl = client.case_timeline(int(sel_id), limit=100)
                st.markdown("##### Unified Chronological Timeline")
                st.dataframe(pd.DataFrame(tl.get("items", [])), use_container_width=True, hide_index=True)
                decs = client.case_decisions(int(sel_id)).get("items", [])
                if decs:
                    st.markdown("##### Human Decisions (Append-Only)")
                    st.dataframe(pd.DataFrame(decs), use_container_width=True, hide_index=True)
                ev = client.case_evidence(int(sel_id)).get("items", [])
                if ev:
                    st.markdown("##### Evidence Records (RBAC-Redacted if Sensitive)")
                    st.dataframe(pd.DataFrame([{"Ref": e["evidence_reference"], "Type": e["evidence_type"], "Title": e["title"], "Sensitive": e["is_sensitive"]} for e in ev]), use_container_width=True, hide_index=True)
            except ApiError as exc:
                st.error(exc.message)

    with tab_audit:
        ac1, ac2 = st.columns(2)
        action_f = ac1.text_input("Action filter", placeholder="e.g. CASE_CREATED, ingestion_completed")
        actor_f = ac2.text_input("Actor filter", placeholder="e.g. admin, analyst")
        try:
            audit_resp = client.audit_logs(action=action_f.strip() or None, actor=actor_f.strip() or None, limit=150)
            items = audit_resp.get("items", [])
            if not items:
                st.info("No audit entries match the current filter.")
            else:
                st.dataframe(
                    pd.DataFrame([
                        {
                            "ID": a["id"],
                            "Timestamp": a["created_at"],
                            "Action": a["action"],
                            "Actor": a["actor"],
                            "Role": a["actor_role"],
                            "Entity": f"{a['entity_type']}:{a['entity_id'] or '-'}",
                            "Status": a["status"],
                        }
                        for a in items
                    ]),
                    use_container_width=True,
                    hide_index=True,
                )
        except ApiError as exc:
            if exc.status_code == 403:
                st.warning(f"Audit log access restricted by backend RBAC (HTTP 403): {exc.message}")
            else:
                st.error(f"Could not load audit logs: {exc.message}")

    with tab_legacy:
        try:
            leg = client.investigations().get("items", [])
            if leg:
                st.dataframe(pd.DataFrame(leg), use_container_width=True, hide_index=True)
            else:
                st.info("No legacy `/api/v1/investigations` records exist.")
        except ApiError as exc:
            st.error(exc.message)
