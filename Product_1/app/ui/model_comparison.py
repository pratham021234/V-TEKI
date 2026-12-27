"""Screen 5 — Model Comparison (Deterministic Rules vs Isolation Forest)."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import kpi_card, page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Model Comparison — Rules vs Isolation Forest",
        "Compare deterministic explainable risk scoring against unsupervised Isolation Forest anomaly ranking trained strictly at the as-of cutoff.",
    )

    c1, c2, c3, c4 = st.columns([2.4, 1.3, 1.8, 1.2])
    as_of = c1.text_input("Training & Comparison Cutoff (UTC)", value=st.session_state.get("selected_as_of") or "2026-10-31T23:59:59Z")
    top_k = c2.number_input("Top-K Overlap", min_value=5, max_value=50, value=20, step=5)
    include_retro = c3.checkbox("Include post-period review check", value=True)
    run_btn = c4.button("Run Comparison", type="primary", use_container_width=True)

    if run_btn or "last_comparison" not in st.session_state:
        try:
            st.session_state["last_comparison"] = client.compare_models(as_of.strip(), int(top_k), include_retro)
        except ApiError as exc:
            st.error(f"Comparison failed: {exc.message}")
            return

    comp = st.session_state["last_comparison"]
    if comp.get("status") != "available":
        st.warning(
            f"**Isolation Forest comparison unavailable:** {comp.get('reason')}\n\n"
            f"Required min samples: `{comp.get('required_min_samples')}` · Actual samples: `{comp.get('actual_samples')}`"
        )
        return

    metrics = comp["metrics"]
    agree = comp["agreement_distribution"]

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Customers Compared", comp["customers_compared"], f"Excluded no-activity: {comp['excluded_no_activity_customers']}")
    with k2:
        kpi_card(f"Top-{metrics['top_k']} Overlap", f"{metrics['top_k_overlap_count']} / {metrics['top_k']}", f"{metrics['top_k_overlap_pct']:.1f}% · Jaccard {metrics['top_k_jaccard']:.2f}")
    with k3:
        kpi_card("Spearman Correlation", f"{metrics['spearman_rank_correlation']:.3f}", f"p-value = {metrics['spearman_p_value']:.2e}")
    with k4:
        kpi_card("Disagreements", agree["rules_only"] + agree["anomaly_only"], f"{agree['anomaly_only']} IF-only · {agree['rules_only']} rules-only")

    st.markdown(
        f'<div class="rr-disclaimer">{comp["disclaimer"]} &nbsp;·&nbsp; '
        f'Training cutoff: <code>{comp["training_cutoff"]}</code> &nbsp;·&nbsp; '
        f'Models: <code>{comp["rule_method_version"]}</code> vs <code>{comp["anomaly_model_version"]}</code></div>',
        unsafe_allow_html=True,
    )

    df = pd.DataFrame(comp["comparisons"])
    left, right = st.columns([1.45, 1])
    with left:
        fig = px.scatter(
            df,
            x="rule_score",
            y="anomaly_score",
            color="agreement_group",
            hover_data=["customer_id", "rule_category", "interpretation"],
            color_discrete_map={
                "both_flagged": "#B91C1C",
                "rules_only": "#D97706",
                "anomaly_only": "#2563EB",
                "neither": "#94A3B8",
            },
            title="Rule Score vs Relative Anomaly Score (0–100)",
            height=380,
        )
        fig.update_layout(
            plot_bgcolor="white",
            paper_bgcolor="white",
            xaxis_title="Deterministic Rule Score (0–100)",
            yaxis_title="Isolation Forest Anomaly Score (0–100)",
            margin=dict(l=10, r=10, t=40, b=10),
        )
        st.plotly_chart(fig, use_container_width=True)

    with right:
        a_df = pd.DataFrame([{"Group": k.replace("_", " ").title(), "Customers": v} for k, v in agree.items()])
        fig_a = px.bar(
            a_df,
            x="Group",
            y="Customers",
            color="Group",
            title="Agreement & Disagreement Breakdown",
            height=380,
            color_discrete_map={
                "Both Flagged": "#B91C1C",
                "Rules Only": "#D97706",
                "Anomaly Only": "#2563EB",
                "Neither": "#94A3B8",
            },
        )
        fig_a.update_layout(showlegend=False, plot_bgcolor="white", paper_bgcolor="white", margin=dict(l=10, r=10, t=40, b=10))
        st.plotly_chart(fig_a, use_container_width=True)

    st.markdown("#### Customer-Level Ranking & Disagreement Analysis")
    grp_filter = st.multiselect(
        "Filter by Agreement Group",
        options=["both_flagged", "anomaly_only", "rules_only", "neither"],
        default=["both_flagged", "anomaly_only", "rules_only"],
    )
    filtered = df[df["agreement_group"].isin(grp_filter)] if grp_filter else df
    st.dataframe(
        filtered[["customer_id", "rule_score", "rule_category", "anomaly_score", "agreement_group", "interpretation"]].head(60),
        use_container_width=True,
        hide_index=True,
    )

    retro = comp.get("retrospective_analysis")
    if retro:
        st.markdown("#### Limited Retrospective Review Check")
        st.markdown(f'<div class="rr-warn"><b>Label Limitation Notice:</b> {retro["limitation_warning"]}</div>', unsafe_allow_html=True)
        if retro.get("by_outcome"):
            st.dataframe(pd.DataFrame(retro["by_outcome"]), use_container_width=True, hide_index=True)
