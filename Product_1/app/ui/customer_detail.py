"""Screen 3 — Customer Investigation Detail (primary analyst workspace)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import CATEGORY_COLORS, badge_html, kpi_card, page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Customer Investigation",
        "Point-in-time risk explanation, event-level evidence, device relationships, and case decision workflow.",
    )

    try:
        cust_list_resp = client.customers(limit=300)
        all_ids = [c["customer_id"] for c in cust_list_resp.get("items", [])]
    except ApiError as exc:
        st.error(f"Could not load customers: {exc.message}")
        return

    if not all_ids:
        st.warning("No customers found in the database. Run ingestion from the Data Quality center first.")
        return

    default_cid = st.session_state.get("selected_customer_id", all_ids[0])
    if default_cid not in all_ids:
        default_cid = all_ids[0]

    sel_col1, sel_col2, sel_col3 = st.columns([2.5, 2.5, 1.5])
    customer_id = sel_col1.selectbox(
        "Customer ID",
        options=all_ids,
        index=all_ids.index(default_cid),
    )
    st.session_state["selected_customer_id"] = customer_id

    as_of_value = sel_col2.text_input(
        "Point-in-Time Cutoff (UTC ISO-8601)",
        value=st.session_state.get("selected_as_of") or "2026-10-31T23:59:59Z",
        help="Events at or after this UTC timestamp are strictly excluded.",
    )
    recompute = sel_col3.button("Score As-Of", use_container_width=True)

    if recompute:
        try:
            client.score_customer(customer_id, as_of_value.strip())
            st.success(f"Scored {customer_id} as of {as_of_value.strip()}.")
        except ApiError as exc:
            st.error(f"Scoring failed: {exc.message}")

    try:
        profile = client.customer_detail(customer_id)
        risk_resp = client.customer_risk(customer_id, as_of=as_of_value.strip() or None)
        activity = client.customer_activity(customer_id, as_of=as_of_value.strip() or None)
        devices_resp = client.customer_devices(customer_id, as_of=as_of_value.strip() or None)
        cases_resp = client.investigations(customer_id=customer_id)
    except ApiError as exc:
        st.error(f"Failed loading customer investigation view: {exc.message}")
        return

    current = risk_resp["current"]
    history = risk_resp.get("history", [])
    cat = current["category"]
    cat_color = CATEGORY_COLORS.get(cat, "#0F172A")

    # Top summary KPI row
    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Risk Score", f"{current['score']:.0f} / 100", f"Band: {cat.upper()} · {current['method_version']}", accent=cat_color)
    with k2:
        assess_label = current.get("assessment_status", "assessed").title()
        kpi_card("Assessment Status", assess_label, f"Feature snap #{current.get('feature_snapshot_id', '—')} · {current['feature_version']}")
    with k3:
        sc = profile["summary_counts"]
        kpi_card("Observed Activity", f"{activity['login_count'] + activity['transaction_count']}", f"{activity['login_count']} logins · {activity['transaction_count']} txns (< as_of)")
    with k4:
        lb_text = "Flagged (Unverified)" if profile["legacy_blocked"] else "Not Flagged"
        kpi_card("Legacy Blocked*", lb_text, "Contributes 0 risk points", accent="#64748B")

    st.markdown(
        f'<div class="rr-disclaimer"><b>Assessment cutoff:</b> <code>{current["as_of"]}</code> &nbsp;·&nbsp; '
        f'{badge_html(cat)} &nbsp;·&nbsp; Risk scores represent operational investigation priority, '
        f'<b>not</b> fraud probabilities. Post-period reviewed outcomes are never used as features.</div>',
        unsafe_allow_html=True,
    )

    if profile["legacy_blocked"]:
        st.markdown(
            '<div class="rr-warn"><b>Historical Context Notice:</b> This account carries <code>legacy_blocked=true</code>. '
            'This is an unverified operational flag from an older system — <b>not</b> confirmed fraud — and adds <b>0 points</b>.</div>',
            unsafe_allow_html=True,
        )

    tab_evidence, tab_timeline, tab_devices, tab_case = st.tabs(
        ["Risk Explanation & History", "Activity Timeline", "Device Analysis", "Investigation Case"]
    )

    with tab_evidence:
        left, right = st.columns([1.25, 1])
        with left:
            st.markdown("#### Rule Contribution Breakdown")
            reasons = current.get("reasons", [])
            if not reasons:
                if current.get("assessment_status") == "unassessed" or current["observation_status"] == "no_activity":
                    st.info("No events observed strictly before this cutoff (`unassessed` / `no_activity`). Score is 0 due to absence of observed activity, not proof of low risk.")
                else:
                    st.success("No risk rules triggered strictly before this cutoff.")
            else:
                contrib_df = pd.DataFrame([
                    {"Rule": f"{r.get('rule_id', r['code'])} · {r['label']}", "Points": r["points"]}
                    for r in reasons
                ])
                fig_c = px.bar(
                    contrib_df,
                    x="Points",
                    y="Rule",
                    orientation="h",
                    title="Points Contributed per Triggered Rule (Capped at 100)",
                    height=max(200, 48 * len(reasons) + 70),
                    color_discrete_sequence=[cat_color],
                )
                fig_c.update_layout(
                    yaxis={"categoryorder": "total ascending", "title": ""},
                    xaxis=dict(title="Points", range=[0, max(30, max(r["points"] for r in reasons) + 5)]),
                    plot_bgcolor="white",
                    paper_bgcolor="white",
                    margin=dict(l=10, r=10, t=35, b=10),
                )
                st.plotly_chart(fig_c, use_container_width=True)

                for r in reasons:
                    rid = r.get("rule_id", r["code"])
                    with st.expander(f"**+{r['points']:.0f} pts** · `{rid}` {r['label']} (`{r['code']}`)", expanded=True):
                        st.write(r["description"])
                        st.caption(
                            f"Severity: **{r['severity'].upper()}** · Observed: `{r.get('observed_value')}` · "
                            f"Threshold: `{r.get('threshold')}` · Window: `{r.get('observation_window', '')}`"
                        )
                        if r.get("next_verification_step"):
                            st.info(f"**Verify next:** {r['next_verification_step']}")
                        st.json(r.get("evidence", {}))

        with right:
            st.markdown("#### Point-in-Time Risk History")
            if history:
                h_df = pd.DataFrame(history)
                fig = go.Figure()
                fig.add_trace(go.Scatter(
                    x=h_df["as_of"],
                    y=h_df["score"],
                    mode="lines+markers",
                    line=dict(color="#1D4ED8", width=2.5),
                    marker=dict(size=8),
                    name="Risk Score",
                ))
                fig.update_layout(
                    yaxis=dict(range=[0, 105], title="Score (0–100)"),
                    xaxis=dict(title="As-Of Cutoff (UTC)"),
                    height=260,
                    margin=dict(l=10, r=10, t=15, b=10),
                    plot_bgcolor="white",
                    paper_bgcolor="white",
                )
                st.plotly_chart(fig, use_container_width=True)
            else:
                st.info("No historical snapshots yet.")

            st.markdown("#### Point-in-Time Feature Vector")
            feats = current.get("features", {})
            if feats:
                f_df = pd.DataFrame([{"Feature": k, "Value": str(v)} for k, v in feats.items()])
                st.dataframe(f_df, use_container_width=True, hide_index=True, height=310)
            if current.get("missing_data_flags"):
                st.warning(f"Missing data flags: {', '.join(current['missing_data_flags'])}")

    with tab_timeline:
        st.markdown(f"#### Activity Timeline (strictly `< {activity['as_of_filter']}`)")
        timeline = activity.get("timeline", [])
        if not timeline:
            st.info("No eligible login or transaction events occurred strictly before this cutoff.")
        else:
            t_df = pd.DataFrame(timeline)
            fig_t = px.scatter(
                t_df,
                x="timestamp",
                y="kind",
                color="status",
                hover_data=["event_id", "device_id", "detail"],
                height=240,
            )
            fig_t.update_layout(
                margin=dict(l=10, r=10, t=15, b=10),
                plot_bgcolor="white",
                paper_bgcolor="white",
                xaxis_title="Event Timestamp (UTC)",
                yaxis_title="",
            )
            st.plotly_chart(fig_t, use_container_width=True)
            display_cols = ["timestamp", "kind", "event_id", "device_id", "status", "detail"]
            st.dataframe(t_df[display_cols], use_container_width=True, hide_index=True)

    with tab_devices:
        st.markdown("#### Known Devices & Shared-Account Analysis")
        devs = devices_resp.get("devices", [])
        if not devs:
            st.warning("No devices registered for this customer strictly prior to the cutoff (`missing_device_info`).")
        else:
            for d in devs:
                emu_tag = " · EMULATOR" if d["is_emulator"] else ""
                shared_tag = f" · Shared with {d['shared_account_count']} other account(s)" if d["shared_account_count"] else ""
                with st.expander(f"`{d['device_id']}` — {d['device_type']} ({d['device_fingerprint']}){emu_tag}{shared_tag}", expanded=bool(d["shared_account_count"])):
                    st.write(f"**First seen:** `{d['first_seen_at']}` &nbsp;·&nbsp; **Last seen:** `{d['last_seen_at']}` &nbsp;·&nbsp; **Emulator:** `{d['is_emulator']}`")
                    st.caption(d["interpretation"])
                    if d["shared_accounts"]:
                        st.dataframe(pd.DataFrame(d["shared_accounts"]), use_container_width=True, hide_index=True)

    with tab_case:
        st.markdown("#### Investigation Case Management")
        if st.button("Open Full Enterprise Case in Case Management →", use_container_width=True):
            st.session_state["case_prefill_customer_id"] = customer_id
            st.session_state["case_prefill_risk_snapshot_id"] = current["snapshot_id"]
            st.session_state["case_prefill_source_type"] = "CUSTOMER_INVESTIGATION"
            st.session_state["active_page"] = "Case Management"
            st.rerun()
        st.caption("Legacy `/api/v1/investigations` panel preserved below for backward compatibility.")
        cases = cases_resp.get("items", [])
        user = st.session_state.get("user", {})

        if cases:
            active_case = cases[0]
            st.info(
                f"Case **#{active_case['id']}** · Status: **{active_case['status'].upper()}** · "
                f"Outcome: **{active_case['outcome'] or 'Pending'}** · Assigned to: **{active_case['assigned_to'] or 'Unassigned'}**"
            )
            with st.form(f"update_case_{active_case['id']}"):
                uc1, uc2, uc3 = st.columns(3)
                new_status = uc1.selectbox(
                    "Status",
                    options=["open", "under_review", "closed"],
                    index=["open", "under_review", "closed"].index(active_case["status"]),
                )
                outcome_opts = [None, "confirmed_fraud", "confirmed_legitimate", "inconclusive", "requires_follow_up"]
                cur_out_idx = outcome_opts.index(active_case["outcome"]) if active_case["outcome"] in outcome_opts else 0
                new_outcome = uc2.selectbox(
                    "Outcome",
                    options=outcome_opts,
                    index=cur_out_idx,
                    format_func=lambda x: "— Not decided —" if x is None else x.replace("_", " ").title(),
                )
                new_assignee = uc3.text_input("Assigned Analyst", value=active_case["assigned_to"] or user.get("username", "analyst"))
                new_notes = st.text_area("Analyst Notes", value=active_case["notes"] or "", height=110)
                if st.form_submit_button("Save Case Update", type="primary"):
                    try:
                        client.update_investigation(
                            active_case["id"],
                            {
                                "status": new_status,
                                "outcome": new_outcome,
                                "assigned_to": new_assignee,
                                "notes": new_notes,
                            },
                        )
                        st.success(f"Investigation #{active_case['id']} updated and logged to history.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(f"Update failed: {exc.message}")

            st.markdown("##### Decision History (Append-Only)")
            try:
                hist_resp = client.investigation_history(active_case["id"])
                st.dataframe(pd.DataFrame(hist_resp.get("history", [])), use_container_width=True, hide_index=True)
            except ApiError as exc:
                st.error(exc.message)
        else:
            st.write("No investigation case exists yet for this customer.")
            with st.form("create_case_form"):
                cc1, cc2, cc3 = st.columns(3)
                init_status = cc1.selectbox("Initial Status", options=["open", "under_review", "closed"])
                init_outcome = cc2.selectbox(
                    "Outcome (required if closing)",
                    options=[None, "confirmed_fraud", "confirmed_legitimate", "inconclusive", "requires_follow_up"],
                    format_func=lambda x: "— Pending —" if x is None else x.replace("_", " ").title(),
                )
                init_assignee = cc3.text_input("Assign To", value=user.get("username", "analyst"))
                init_notes = st.text_area("Investigation Notes", placeholder="Document observed evidence and rationale...", height=100)
                if st.form_submit_button("Open Investigation Case", type="primary"):
                    try:
                        created = client.create_investigation(
                            {
                                "customer_id": customer_id,
                                "risk_snapshot_id": current["snapshot_id"],
                                "status": init_status,
                                "outcome": init_outcome,
                                "assigned_to": init_assignee,
                                "notes": init_notes,
                            }
                        )
                        st.success(f"Opened Investigation #{created['id']} for {customer_id}.")
                        st.rerun()
                    except ApiError as exc:
                        st.error(f"Could not create case: {exc.message}")

        # Show post-period reviewed outcomes strictly as separate read-only retrospective context
        reviews = profile.get("post_period_reviewed_outcomes", [])
        if reviews:
            with st.expander("Separate Retrospective Reviewed Outcomes (Post-Period — Read-Only)", expanded=False):
                st.warning("These synthetic reviews occurred AFTER the Oct 31 2026 event cutoff. They are NEVER used as scoring features.")
                st.dataframe(pd.DataFrame(reviews), use_container_width=True, hide_index=True)
