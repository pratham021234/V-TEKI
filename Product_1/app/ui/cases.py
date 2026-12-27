"""Enterprise Investigation Workflow & Case Management UI (Forensic Editorial)."""

from __future__ import annotations

import html

import pandas as pd
import plotly.express as px
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import (
    ANOMALY,
    CASE_STATUS_COLORS,
    CRITICAL,
    HIGH,
    INK,
    INK_MUTED,
    LOW,
    PRIO_COLORS,
    SLA_COLORS,
    apply_plotly_theme,
    kpi_card,
    page_header,
    section_heading,
)

CASE_STATUSES = ["OPEN", "IN_PROGRESS", "PENDING_INFORMATION", "ESCALATED", "PENDING_REVIEW", "RESOLVED", "CLOSED"]
CASE_PRIORITIES = ["CRITICAL", "HIGH", "MEDIUM", "LOW"]
CASE_TYPES = ["RISK_REVIEW", "ANOMALY_REVIEW", "ACCOUNT_TAKEOVER", "PAYMENT_VELOCITY", "SHARED_DEVICE", "POLICY_REVIEW", "OTHER"]
NOTE_TYPES = ["GENERAL", "OBSERVATION", "EVIDENCE_REVIEW", "RISK_ASSESSMENT", "CUSTOMER_CONTACT", "ESCALATION", "DECISION"]
EVIDENCE_TYPES = [
    "TRANSACTION_PATTERN", "LOGIN_ACTIVITY", "DEVICE_ACTIVITY", "SHARED_DEVICE",
    "RISK_RULE", "ANOMALY_RESULT", "FEATURE_SNAPSHOT", "ANALYST_OBSERVATION", "EXTERNAL_REFERENCE", "OTHER",
]
ALLOWED_DECISIONS = [
    "NO_ISSUE_IDENTIFIED", "SUSPICIOUS_ACTIVITY_IDENTIFIED", "CONFIRMED_POLICY_VIOLATION",
    "INCONCLUSIVE", "REFERRED_FOR_FURTHER_REVIEW",
]
CLOSURE_OUTCOMES = ALLOWED_DECISIONS + ["ADMINISTRATIVE_CLOSURE"]


def _esc(val: object) -> str:
    return html.escape("" if val is None else str(val))


def render(client: RiskRadarClient) -> None:
    page_header(
        "Case Management",
        "Controlled 7-state investigation lifecycle, immutable assessment snapshots, structured human decisions, SLA tracking, and audit trail.",
        kicker="ENTERPRISE CASE WORKFLOW · OPTIMISTIC LOCKING",
    )
    user = st.session_state.get("user", {})
    is_admin = user.get("role") == "admin"

    tab_dash, tab_queue, tab_ws, tab_create, tab_workload = st.tabs(
        ["Dashboard & SLA", "Case Queue", "Case Workspace", "Create Case", "Team Workload"]
    )

    with tab_dash:
        _render_dashboard(client)
    with tab_queue:
        _render_queue(client)
    with tab_ws:
        _render_workspace(client, user=user, is_admin=is_admin)
    with tab_create:
        _render_create(client, user=user, is_admin=is_admin)
    with tab_workload:
        _render_workload(client)


def _render_dashboard(client: RiskRadarClient) -> None:
    try:
        dash = client.case_dashboard()
    except ApiError as exc:
        st.error(f"Could not load case dashboard: {exc.message}")
        return

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    with c1:
        kpi_card("Open", dash["open_cases"], f"Total: {dash['total_cases']}", accent=INK)
    with c2:
        kpi_card("In Progress", dash["in_progress_cases"], f"Pending info: {dash['pending_information_cases']}", accent=ANOMALY)
    with c3:
        kpi_card("Critical / High", dash["critical_high_active_cases"], "Active priority load", accent=CRITICAL)
    with c4:
        kpi_card("Overdue", dash["overdue_cases"], "Elapsed calendar hrs", accent=CRITICAL if dash["overdue_cases"] else LOW)
    with c5:
        kpi_card("Unassigned", dash["unassigned_active_cases"], "Needs owner", accent=HIGH)
    with c6:
        kpi_card("Pending Review", dash["pending_review_cases"], f"Escalated: {dash['escalated_cases']}", accent=INK_MUTED)

    ch1, ch2, ch3 = st.columns(3)
    with ch1:
        s_df = pd.DataFrame([{"Status": k, "Count": v} for k, v in dash["status_distribution"].items()])
        fig_s = px.bar(s_df, x="Status", y="Count", color="Status", color_discrete_map=CASE_STATUS_COLORS)
        apply_plotly_theme(fig_s, title="Case Status Distribution", height=290, xaxis_title="", yaxis_title="Cases", show_legend=False)
        st.plotly_chart(fig_s, use_container_width=True)
    with ch2:
        p_df = pd.DataFrame([{"Priority": k, "Count": v} for k, v in dash["priority_distribution"].items()])
        fig_p = px.pie(p_df, names="Priority", values="Count", hole=0.56, color="Priority", color_discrete_map=PRIO_COLORS)
        apply_plotly_theme(fig_p, title="Priority Distribution", height=290)
        st.plotly_chart(fig_p, use_container_width=True)
    with ch3:
        sla_df = pd.DataFrame([{"SLA": k, "Count": v} for k, v in dash["sla_distribution"].items()])
        fig_sla = px.bar(sla_df, x="SLA", y="Count", color="SLA", color_discrete_map=SLA_COLORS)
        apply_plotly_theme(fig_sla, title="SLA Status (Calendar-Hour UTC)", height=290, xaxis_title="", yaxis_title="Cases", show_legend=False)
        st.plotly_chart(fig_sla, use_container_width=True)

    st.caption(f"SLA Targets (elapsed calendar hours UTC): {dash['sla_targets_hours']}")
    recent = dash.get("recently_updated", [])
    section_heading("Recently Updated Cases")
    if not recent:
        st.info("No investigation cases exist yet. Open one from the **Create Case** tab, **Investigation Queue**, or **Customer Investigation**.")
    else:
        st.dataframe(
            pd.DataFrame([
                {
                    "Reference": r["case_reference"],
                    "Customer": r["customer_id"],
                    "Title": r["title"],
                    "Priority": r["priority"],
                    "Status": r["status"],
                    "Assignee": r["assigned_to"] or "UNASSIGNED",
                    "SLA": r["sla"]["sla_status"],
                    "Updated": r["last_activity_at"],
                }
                for r in recent
            ]),
            use_container_width=True,
            hide_index=True,
        )


def _render_queue(client: RiskRadarClient) -> None:
    f1, f2, f3, f4, f5 = st.columns([1.4, 1.5, 1.4, 1.5, 1.2])
    queue_type = f1.selectbox("Queue", options=["team", "my", "unassigned", "all"], format_func=lambda q: {"team": "Team Queue", "my": "My Cases", "unassigned": "Unassigned", "all": "All Permitted"}[q])
    status_sel = f2.multiselect("Status", options=CASE_STATUSES, default=[])
    prio_sel = f3.multiselect("Priority", options=CASE_PRIORITIES, default=[])
    sort_by = f4.selectbox("Sort", options=["priority_due", "latest_activity", "created_desc", "due_asc"])
    overdue_only = f5.checkbox("Overdue only", value=False)

    s1, s2 = st.columns([2, 1.5])
    search_q = s1.text_input("Search (case ref, customer ID, title)", placeholder="RR-CASE- or CUST-")
    cust_filter = s2.text_input("Exact Customer ID filter (optional)", placeholder="CUST-1001")

    page_num = int(st.session_state.get("case_queue_page", 0))
    page_size = 20
    try:
        resp = client.cases_list(
            queue="all" if cust_filter.strip() else queue_type,
            status=",".join(status_sel) if status_sel else None,
            priority=",".join(prio_sel) if prio_sel else None,
            customer_id=cust_filter.strip() or None,
            overdue_only=overdue_only,
            search=search_q.strip() or None,
            sort_by=sort_by,
            offset=page_num * page_size,
            limit=page_size,
        )
    except ApiError as exc:
        st.error(f"Could not load case queue: {exc.message}")
        return

    items = resp.get("items", [])
    total = resp.get("total", 0)
    if not items:
        st.info("No cases match the current filters.")
        return

    section_heading("Case Ledger", f"SHOWING {len(items)} OF {total}")
    st.dataframe(
        pd.DataFrame([
            {
                "ID": r["id"],
                "Ref": r["case_reference"],
                "Customer": r["customer_id"],
                "Priority": r["priority"],
                "Status": r["status"],
                "Assignee": r["assigned_to"] or "UNASSIGNED",
                "SLA": r["sla"]["sla_status"],
                "Due (UTC)": r["due_at"],
                "Risk": r["assessment_summary"]["risk_score"],
                "Anomaly": r["assessment_summary"]["anomaly_score"],
                "Title": r["title"],
            }
            for r in items
        ]),
        use_container_width=True,
        hide_index=True,
    )

    oc1, oc2 = st.columns([3, 1])
    sel_id = oc1.selectbox(
        "Open case in Workspace",
        options=[r["id"] for r in items],
        format_func=lambda cid: next(f"{r['case_reference']} — {r['customer_id']} ({r['status']} / {r['priority']})" for r in items if r["id"] == cid),
    )
    if oc2.button("Load in Workspace", type="primary", use_container_width=True):
        st.session_state["selected_case_id"] = int(sel_id)
        st.success(f"Loaded case #{sel_id}. Open the **Case Workspace** tab above.")

    total_pages = max(1, (total + page_size - 1) // page_size)
    p1, p2, p3 = st.columns([1, 2, 1])
    if p1.button("← Prev Cases", disabled=page_num <= 0, use_container_width=True):
        st.session_state["case_queue_page"] = max(0, page_num - 1)
        st.rerun()
    p2.markdown(
        f'<div class="rr-mono" style="text-align:center;padding-top:0.4rem;font-size:0.74rem;color:{INK_MUTED};">'
        f'PAGE {page_num + 1} / {total_pages}</div>',
        unsafe_allow_html=True,
    )
    if p3.button("Next Cases →", disabled=page_num + 1 >= total_pages, use_container_width=True):
        st.session_state["case_queue_page"] = min(total_pages - 1, page_num + 1)
        st.rerun()


def _render_workspace(client: RiskRadarClient, *, user: dict, is_admin: bool) -> None:
    try:
        all_cases = client.cases_list(queue="all", limit=100).get("items", [])
    except ApiError as exc:
        st.error(f"Could not load cases: {exc.message}")
        return
    if not all_cases:
        st.info("No accessible cases exist yet. Create one in the **Create Case** tab.")
        return

    ids = [c["id"] for c in all_cases]
    cur_id = st.session_state.get("selected_case_id", ids[0])
    if cur_id not in ids:
        cur_id = ids[0]
    chosen_id = st.selectbox(
        "Active Case",
        options=ids,
        index=ids.index(cur_id),
        format_func=lambda cid: next(f"{c['case_reference']} — {c['customer_id']} | {c['status']} | {c['priority']} | {c['title']}" for c in all_cases if c["id"] == cid),
    )
    st.session_state["selected_case_id"] = int(chosen_id)

    try:
        detail = client.case_detail(int(chosen_id))
        users_list = client.case_users().get("items", [])
    except ApiError as exc:
        st.error(f"Could not open case workspace: {exc.message}")
        return

    prio_color = PRIO_COLORS.get(detail["priority"], INK)
    sla_color = SLA_COLORS.get(detail["sla"]["sla_status"], INK_MUTED)
    st.markdown(
        f'<div class="rr-dossier-head" style="border-left-color:{prio_color};padding:0.78rem 1.05rem;">'
        f'  <div>'
        f'    <div class="rr-kpi-label">CASE FILE · V{_esc(detail["version_number"])} · REOPENS {_esc(detail["reopen_count"])}</div>'
        f'    <div style="display:flex;align-items:center;gap:0.75rem;flex-wrap:wrap;margin-top:0.15rem;">'
        f'      <span class="rr-dossier-id" style="font-size:1.25rem;">{_esc(detail["case_reference"])}</span>'
        f'      <span class="rr-mono" style="font-size:0.85rem;font-weight:700;">{_esc(detail["customer_id"])}</span>'
        f'      <span class="rr-mono" style="font-size:0.72rem;border:1px solid {INK};padding:0.1rem 0.42rem;">{_esc(detail["status"])}</span>'
        f'    </div>'
        f'  </div>'
        f'  <div class="rr-mono" style="text-align:right;font-size:0.74rem;">'
        f'    <span style="color:{prio_color};font-weight:700;">{_esc(detail["priority"])}</span> · '
        f'    <span style="color:{sla_color};font-weight:700;">SLA: {_esc(detail["sla"]["sla_status"])}</span>'
        f'  </div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    t_ov, t_ctx, t_ev, t_notes, t_tl, t_dec, t_asg = st.tabs(
        ["Overview", "Customer & Assessment", "Evidence", "Notes", "Timeline", "Decisions", "Assignment & SLA"]
    )

    with t_ov:
        st.write(detail["description"])
        if detail["status"] != "CLOSED":
            with st.form(f"upd_case_{detail['id']}"):
                uc1, uc2, uc3 = st.columns([2, 1, 1])
                nt = uc1.text_input("Title", value=detail["title"])
                npr = uc2.selectbox("Priority", options=CASE_PRIORITIES, index=CASE_PRIORITIES.index(detail["priority"]))
                nct = uc3.selectbox("Case Type", options=CASE_TYPES, index=CASE_TYPES.index(detail["case_type"]) if detail["case_type"] in CASE_TYPES else 0)
                nd = st.text_area("Description", value=detail["description"], height=80)
                if st.form_submit_button("Update Case Details"):
                    try:
                        client.case_update(detail["id"], {"title": nt, "description": nd, "priority": npr, "case_type": nct, "expected_version": detail["version_number"]})
                        st.success("Case updated.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(exc.message)

        allowed_next = detail.get("allowed_next_statuses", [])
        if not is_admin and detail["status"] == "OPEN":
            allowed_next = [s for s in allowed_next if s != "CLOSED"]
        if allowed_next:
            section_heading("Lifecycle Transition")
            with st.form(f"trans_case_{detail['id']}"):
                tr1, tr2 = st.columns(2)
                target_st = tr1.selectbox("Next Status", options=allowed_next)
                tr_reason = tr2.text_input("Transition Reason (required)")
                tr_note = st.text_input("Optional Transition Note")
                cl_out = None
                cl_sum = None
                if "CLOSED" in allowed_next:
                    cc1, cc2 = st.columns(2)
                    cl_out = cc1.selectbox("Closure Outcome (for CLOSED)", options=CLOSURE_OUTCOMES)
                    cl_sum = cc2.text_input("Closure Summary (for CLOSED)")
                if st.form_submit_button("Execute Transition", type="primary"):
                    payload = {"new_status": target_st, "reason": tr_reason, "note": tr_note or None, "expected_version": detail["version_number"]}
                    if target_st == "CLOSED":
                        payload["closure_outcome"] = cl_out
                        payload["closure_summary"] = cl_sum
                    try:
                        client.case_transition(detail["id"], payload)
                        st.success(f"Transitioned to {target_st}.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(exc.message)

        if detail["status"] in ("RESOLVED", "CLOSED"):
            if is_admin:
                section_heading("Controlled Reopen", "ADMIN ONLY")
                with st.form(f"reopen_{detail['id']}"):
                    rr = st.text_input("Reopen Reason (required)")
                    rn = st.text_input("Optional Note")
                    if st.form_submit_button("Reopen Case"):
                        try:
                            client.case_reopen(detail["id"], {"reason": rr, "note": rn or None, "expected_version": detail["version_number"]})
                            st.success("Case reopened to IN_PROGRESS.")
                            st.rerun()
                        except ApiError as exc:
                            st.error(exc.message)
            else:
                st.caption("Reopening a RESOLVED or CLOSED case requires Administrator authorization.")

    with t_ctx:
        ctx = detail["customer_context"]
        evw = detail["evidence_workspace"]
        st.write(f"**Account Status:** `{ctx['account_status']}` · **Country:** `{ctx['country']}` · **Total Cases for Customer:** `{ctx['total_cases_for_customer']}` · **Legacy Blocked:** `{ctx['legacy_blocked']}` (0 risk pts)")
        r_ev = evw["rule_based_evidence"]
        a_ev = evw["anomaly_evidence"]
        b_ev = evw["behavioural_evidence"]
        c_left, c_right = st.columns(2)
        with c_left:
            section_heading("Rule-Based Assessment", "IMMUTABLE SNAPSHOT")
            if r_ev["available"]:
                st.write(f"Score: **`{r_ev['score']}/100`** (`{r_ev['band']}`) · Status: `{r_ev['assessment_status']}` · Method: `{r_ev['method_version']}` · As-of: `{r_ev['as_of']}`")
                if r_ev["reasons"]:
                    st.dataframe(pd.DataFrame([{"Rule": r["rule_id"], "Label": r["label"], "Pts": r["points"], "Observed": r["observed_value"], "Threshold": r["threshold"]} for r in r_ev["reasons"]]), use_container_width=True, hide_index=True)
                else:
                    st.info("No rule thresholds triggered on this snapshot.")
            else:
                st.warning("No rule snapshot attached to this case.")
        with c_right:
            section_heading("Isolation Forest Context", "IMMUTABLE SNAPSHOT")
            if a_ev["available"]:
                st.write(f"Anomaly Score: **`{a_ev['anomaly_score']}/100`** · Flag: `{a_ev['anomaly_flag']}` · Rank: `#{a_ev['anomaly_rank']}` · Model: `{a_ev['model_version']}`")
                st.caption(a_ev["limitation"])
                if a_ev["feature_deviations"]:
                    st.dataframe(pd.DataFrame(a_ev["feature_deviations"]), use_container_width=True, hide_index=True)
            else:
                st.warning("No anomaly result attached to this case.")
        section_heading("Behavioural Feature Snapshot")
        if b_ev["available"] and b_ev["features"]:
            st.caption(f"Observation status: `{b_ev['observation_status']}` · Version: `{b_ev['feature_version']}` · As-of: `{b_ev['as_of']}`")
            st.dataframe(pd.DataFrame([{"Feature": k, "Value": str(v)} for k, v in b_ev["features"].items()]), use_container_width=True, hide_index=True)
        else:
            st.warning(f"Feature snapshot unavailable ({b_ev['missing_data_flags']}). Missing data is never treated as zero activity.")

    with t_ev:
        try:
            ev_items = client.case_evidence(detail["id"]).get("items", [])
        except ApiError as exc:
            st.error(exc.message)
            ev_items = []
        if ev_items:
            st.dataframe(pd.DataFrame([{"Ref": e["evidence_reference"], "Type": e["evidence_type"], "Title": e["title"], "Source": f"{e['source_type']}:{e['source_reference']}", "Sensitive": e["is_sensitive"], "SHA256": e["integrity_hash"][:12]} for e in ev_items]), use_container_width=True, hide_index=True)
        else:
            st.info("No evidence items recorded yet.")
        with st.form(f"add_ev_{detail['id']}"):
            st.markdown("##### Attach Structured Evidence")
            ec1, ec2, ec3 = st.columns(3)
            ev_type = ec1.selectbox("Evidence Type", options=EVIDENCE_TYPES)
            ev_stype = ec2.text_input("Source Type", value="transactions")
            ev_sref = ec3.text_input("Source Reference", placeholder="e.g. TXN-10001 or EVT-10001")
            ev_title = st.text_input("Title", placeholder="Concise evidence summary")
            ev_desc = st.text_area("Description", height=70)
            ev_sens = st.checkbox("Mark as Sensitive", value=False)
            if st.form_submit_button("Attach Evidence"):
                try:
                    client.case_add_evidence(detail["id"], {"evidence_type": ev_type, "title": ev_title, "description": ev_desc, "source_type": ev_stype, "source_reference": ev_sref, "is_sensitive": ev_sens})
                    st.success("Evidence attached with SHA-256 integrity hash.")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)

    with t_notes:
        try:
            notes = client.case_notes(detail["id"]).get("items", [])
        except ApiError as exc:
            st.error(exc.message)
            notes = []
        for n in notes:
            edited = f" (corrected {len(n['revisions'])}x)" if n["is_edited"] else ""
            sens = " [SENSITIVE]" if n["is_sensitive"] else ""
            with st.expander(f"Note #{n['id']} · {n['note_type']}{sens}{edited} · by {n['author_id']} ({n['created_at']})"):
                st.write(n["content"])
                if n["revisions"]:
                    st.caption(f"Original: {n['original_content']}")
                    st.dataframe(pd.DataFrame(n["revisions"]), use_container_width=True, hide_index=True)
                with st.form(f"corr_note_{n['id']}"):
                    nc = st.text_area("Corrected Content", value=n["content"], height=70)
                    cr = st.text_input("Correction Reason (required)")
                    if st.form_submit_button("Record Correction Revision"):
                        try:
                            client.case_correct_note(detail["id"], n["id"], {"new_content": nc, "correction_reason": cr})
                            st.success("Correction recorded without overwriting original history.")
                            st.rerun()
                        except ApiError as exc:
                            st.error(exc.message)
        with st.form(f"add_note_{detail['id']}"):
            st.markdown("##### Add Investigation Note")
            nc1, nc2 = st.columns([2, 1])
            nt_sel = nc1.selectbox("Note Type", options=NOTE_TYPES)
            ns_chk = nc2.checkbox("Sensitive Note", value=False)
            n_body = st.text_area("Note Content", height=90)
            if st.form_submit_button("Add Note", type="primary"):
                try:
                    client.case_add_note(detail["id"], {"note_type": nt_sel, "content": n_body, "is_sensitive": ns_chk})
                    st.success("Note added.")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)

    with t_tl:
        et_filter = st.selectbox("Filter Event Type", options=["", "CASE_CREATED", "STATUS_CHANGE", "ESCALATION", "ASSIGNMENT", "NOTE", "NOTE_CORRECTION", "EVIDENCE", "DECISION", "RESOLUTION", "CLOSURE", "REOPEN"])
        try:
            tl = client.case_timeline(detail["id"], event_type=et_filter or None, limit=100)
            if tl["items"]:
                st.dataframe(pd.DataFrame(tl["items"]), use_container_width=True, hide_index=True)
            else:
                st.info("No timeline events match the filter.")
        except ApiError as exc:
            st.error(exc.message)

    with t_dec:
        try:
            decs = client.case_decisions(detail["id"]).get("items", [])
            ev_refs = [e["evidence_reference"] for e in client.case_evidence(detail["id"]).get("items", [])]
        except ApiError as exc:
            st.error(exc.message)
            decs, ev_refs = [], []
        if decs:
            section_heading("Recorded Human Decisions", "APPEND-ONLY")
            st.dataframe(pd.DataFrame(decs), use_container_width=True, hide_index=True)
        st.markdown('<div class="rr-decision-header">RECORD NEW HUMAN DECISION · ACCOUNTABLE AUDIT ENTRY</div>', unsafe_allow_html=True)
        with st.form(f"dec_{detail['id']}"):
            dc1, dc2 = st.columns(2)
            dec_val = dc1.selectbox("Decision", options=ALLOWED_DECISIONS)
            req_fu = dc2.checkbox("Requires Follow-Up", value=False)
            d_find = st.text_area("Findings (required)", height=70)
            d_rat = st.text_area("Rationale (required)", height=70)
            d_refs = st.multiselect("Supporting Evidence References", options=ev_refs)
            d_noev = st.text_input("Or explain why no evidence is attached")
            d_fu = st.text_input("Follow-Up Summary (required if follow-up checked)")
            if st.form_submit_button("Record Decision", type="primary"):
                try:
                    client.case_add_decision(detail["id"], {
                        "decision": dec_val,
                        "findings": d_find,
                        "rationale": d_rat,
                        "supporting_evidence_references": d_refs,
                        "no_evidence_reason": d_noev or None,
                        "requires_follow_up": req_fu,
                        "follow_up_summary": d_fu or None,
                    })
                    st.success("Human decision recorded.")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)

    with t_asg:
        sla = detail["sla"]
        sc1, sc2, sc3, sc4 = st.columns(4)
        sc1.metric("SLA Status", sla["sla_status"])
        sc2.metric("Due (UTC)", sla["due_at"][:16].replace("T", " "))
        sc3.metric("Remaining (hrs)", f"{sla['time_remaining_hours']:.1f}")
        sc4.metric("Age (hrs)", f"{sla['case_age_hours']:.1f}")
        usernames = [u["username"] for u in users_list]
        with st.form(f"assign_{detail['id']}"):
            ac1, ac2 = st.columns(2)
            target_u = ac1.selectbox("Assign / Reassign To", options=usernames)
            as_reason = ac2.text_input("Assignment Reason (required)")
            b1, b2 = st.columns(2)
            if b1.form_submit_button("Assign Case"):
                try:
                    client.case_assign(detail["id"], {"assignee": target_u, "reason": as_reason, "expected_version": detail["version_number"]})
                    st.success(f"Assigned to {target_u}.")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)
            if b2.form_submit_button("Unassign Case"):
                try:
                    client.case_unassign(detail["id"], {"reason": as_reason or "Returned to unassigned queue", "expected_version": detail["version_number"]})
                    st.success("Case unassigned.")
                    st.rerun()
                except ApiError as exc:
                    st.error(exc.message)
        try:
            ah = client.case_assignments(detail["id"]).get("items", [])
            if ah:
                section_heading("Assignment History")
                st.dataframe(pd.DataFrame(ah), use_container_width=True, hide_index=True)
        except ApiError as exc:
            st.error(exc.message)


def _render_create(client: RiskRadarClient, *, user: dict, is_admin: bool) -> None:
    try:
        custs = [c["customer_id"] for c in client.customers(limit=300).get("items", [])]
        users = [u["username"] for u in client.case_users().get("items", [])]
    except ApiError as exc:
        st.error(exc.message)
        return
    if not custs:
        st.warning("No customers available.")
        return

    prefill_cid = st.session_state.get("case_prefill_customer_id", custs[0])
    if prefill_cid not in custs:
        prefill_cid = custs[0]
    prefill_risk_id = st.session_state.get("case_prefill_risk_snapshot_id")
    prefill_source = st.session_state.get("case_prefill_source_type", "MANUAL")

    with st.form("create_enterprise_case"):
        c1, c2, c3 = st.columns(3)
        cid = c1.selectbox("Customer ID", options=custs, index=custs.index(prefill_cid))
        prio = c2.selectbox("Priority (SLA)", options=CASE_PRIORITIES, index=1)
        ctype = c3.selectbox("Case Type", options=CASE_TYPES)
        title = st.text_input("Case Title", placeholder="e.g. Review rapid top-up and failed login sequence")
        desc = st.text_area("Case Description", height=80)
        rat = st.text_area("Initial Rationale (required)", height=70)
        ac1, ac2, ac3 = st.columns(3)
        assign_opts = [""] + (users if is_admin else [user.get("username", "analyst")])
        assign_to = ac1.selectbox("Initial Assignee", options=assign_opts, format_func=lambda x: "Leave unassigned" if x == "" else x)
        risk_id_str = ac2.text_input("Risk Snapshot ID (optional)", value=str(prefill_risk_id) if prefill_risk_id else "")
        anom_id_str = ac3.text_input("Anomaly Result ID (optional)", value="")
        allow_dup = st.checkbox("Allow duplicate active case (override warning)", value=False)
        dup_reason = st.text_input("Duplicate Override Reason (required if overriding)")
        if st.form_submit_button("Create Investigation Case", type="primary"):
            payload = {
                "customer_id": cid,
                "title": title,
                "description": desc,
                "case_type": ctype,
                "priority": prio,
                "initial_rationale": rat,
                "source_type": prefill_source,
                "assigned_to": assign_to or None,
                "risk_snapshot_id": int(risk_id_str) if risk_id_str.strip().isdigit() else None,
                "anomaly_result_id": int(anom_id_str) if anom_id_str.strip().isdigit() else None,
                "allow_duplicate": allow_dup,
                "duplicate_override_reason": dup_reason or None,
            }
            try:
                created = client.case_create(payload)
                st.session_state["selected_case_id"] = created["id"]
                st.session_state.pop("case_prefill_risk_snapshot_id", None)
                st.success(f"Created **{created['case_reference']}** (due `{created['due_at']}`). Switch to **Case Workspace** to investigate.")
            except ApiError as exc:
                st.error(f"{exc.message}")
                if exc.details and isinstance(exc.details, dict) and exc.details.get("existing_cases"):
                    st.dataframe(pd.DataFrame(exc.details["existing_cases"]), use_container_width=True, hide_index=True)


def _render_workload(client: RiskRadarClient) -> None:
    try:
        wl = client.case_workload()
    except ApiError as exc:
        st.error(exc.message)
        return
    u = wl["unassigned"]
    kpi_card("Unassigned Active Cases", u["total_active"], f"Overdue: {u['overdue']}", accent=HIGH if u["total_active"] else LOW)
    if wl["assignees"]:
        section_heading("Active Assignee Load")
        st.dataframe(pd.DataFrame(wl["assignees"]), use_container_width=True, hide_index=True)
    else:
        st.info("No active assignees to display.")
