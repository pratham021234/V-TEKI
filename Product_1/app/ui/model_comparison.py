"""Model Comparison — Deterministic Rules vs Persisted Isolation Forest."""

from __future__ import annotations

import pandas as pd
import plotly.express as px
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import (
    ANOMALY,
    CRITICAL,
    HIGH,
    INK,
    UNASSESSED,
    apply_plotly_theme,
    kpi_card,
    page_header,
    section_heading,
)


def render(client: RiskRadarClient) -> None:
    page_header(
        "Rules vs Isolation Forest",
        "Analytical comparison of persisted deterministic scoring (R01–R06) against persisted unsupervised Isolation Forest ranking on the identical customer population and cutoff.",
        kicker="LENS 05 · MODEL COMPARISON LAB",
    )

    c1, c2, c3, c4 = st.columns([2.4, 1.3, 1.8, 1.2])
    as_of = c1.text_input("Comparison Cutoff (UTC)", value=st.session_state.get("selected_as_of") or "2026-10-31T23:59:59Z")
    top_k = c2.number_input("Top-K Overlap", min_value=5, max_value=50, value=20, step=5)
    include_retro = c3.checkbox("Include post-period review check", value=True)
    run_btn = c4.button("Load Comparison", type="primary", use_container_width=True)

    if run_btn or "last_p06_comparison" not in st.session_state:
        try:
            st.session_state["last_p06_comparison"] = client.anomaly_comparison(as_of.strip(), int(top_k), include_retro)
        except ApiError:
            try:
                st.session_state["last_p06_comparison"] = client.compare_models(as_of.strip(), int(top_k), include_retro)
            except ApiError as exc:
                st.error(f"Comparison failed: {exc.message}")
                return

    comp = st.session_state["last_p06_comparison"]
    if comp.get("status") != "available":
        st.warning(f"Isolation Forest comparison unavailable: {comp.get('reason')}")
        return

    meta = comp.get("model_metadata")
    if meta:
        with st.expander(f"Active Model Metadata — {meta['model_version']} (trained on {meta['training_population_size']} customers)", expanded=False):
            mc1, mc2, mc3, mc4 = st.columns(4)
            mc1.metric("Feature Version", meta["feature_version"])
            mc2.metric("Training Cutoff", meta["training_cutoff"][:10])
            mc3.metric("Contamination", f"{meta['contamination']:.2f}")
            mc4.metric("Estimators", str(meta["n_estimators"]))
            st.caption(f"Trained at: `{meta['trained_at']}` · Preprocessing: `{meta['preprocessing_version']}` · SHA-256: `{meta['artifact_sha256'][:16]}...`")

    metrics = comp["metrics"]
    agree = comp["agreement_distribution"]
    overlap_count = metrics.get("intersection_count", metrics.get("top_k_overlap_count", 0))
    overlap_pct = metrics.get("overlap_percentage", metrics.get("top_k_overlap_pct", 0.0))
    union_count = metrics.get("union_count", metrics["top_k"])
    eligible_count = comp.get("eligible_customers", comp.get("customers_compared", 0))
    corr_val = metrics.get("spearman_rank_correlation")
    corr_txt = f"{corr_val:.4f}" if corr_val is not None else "N/A"

    k1, k2, k3, k4 = st.columns(4)
    with k1:
        kpi_card("Eligible Customers", eligible_count, f"Cutoff: {comp['as_of'][:10]}", accent=INK)
    with k2:
        kpi_card(f"Top-{metrics['top_k']} Overlap", f"{overlap_count} / {union_count}", f"{overlap_pct:.1f}% (|A∩B| / |A∪B|)", accent=CRITICAL)
    with k3:
        kpi_card("Spearman Rho", corr_txt, f"p = {metrics.get('spearman_p_value', 'N/A')}", accent=ANOMALY)
    with k4:
        r_only = agree.get("rule_only", agree.get("rules_only", 0))
        a_only = agree.get("anomaly_only", 0)
        kpi_card("Disagreements", r_only + a_only, f"{a_only} anomaly-only · {r_only} rule-only", accent=HIGH)

    st.markdown(
        '<div class="rr-disclaimer"><b>Methodology Notice:</b> Isolation Forest identifies statistically unusual behavior '
        'relative to its training population. It does <b>not</b> estimate fraud probability or establish wrongdoing. '
        'Cobalt indicates anomaly-only signals; warm tones reflect rule-based risk categories.</div>',
        unsafe_allow_html=True,
    )

    df = pd.DataFrame(comp["comparisons"])
    if "rule_band" not in df.columns and "rule_category" in df.columns:
        df["rule_band"] = df["rule_category"]

    color_map = {
        "agreement": CRITICAL,
        "both_flagged": CRITICAL,
        "rule_only": HIGH,
        "rules_only": HIGH,
        "anomaly_only": ANOMALY,
        "neither": UNASSESSED,
    }

    c_left, c_mid, c_right = st.columns([1.45, 0.95, 0.95])
    with c_left:
        fig = px.scatter(
            df,
            x="rule_score",
            y="anomaly_score",
            color="agreement_group",
            hover_data=["customer_id", "rule_band", "interpretation"],
            color_discrete_map=color_map,
        )
        fig.update_traces(marker=dict(size=7, opacity=0.85, line=dict(width=0.6, color="#FFFFFF")))
        apply_plotly_theme(fig, title="Rule Score vs Isolation Forest Score", height=350, xaxis_title="Rule Score (0–100)", yaxis_title="Anomaly Score (0–100)")
        st.plotly_chart(fig, use_container_width=True)

    with c_mid:
        a_df = pd.DataFrame([{"Group": k.replace("_", " ").title(), "key": k, "Customers": v} for k, v in agree.items()])
        fig_a = px.bar(a_df, x="Group", y="Customers", color="key", color_discrete_map=color_map)
        apply_plotly_theme(fig_a, title="Agreement Matrix", height=350, xaxis_title="", yaxis_title="Customers", show_legend=False)
        st.plotly_chart(fig_a, use_container_width=True)

    with c_right:
        fig_h = px.histogram(df, x="anomaly_score", nbins=20, color_discrete_sequence=[ANOMALY])
        apply_plotly_theme(fig_h, title="Anomaly Distribution", height=350, xaxis_title="Anomaly Score", yaxis_title="Count", show_legend=False)
        st.plotly_chart(fig_h, use_container_width=True)

    # Disagreement investigation table + side-by-side inspector
    section_heading("Side-by-Side Disagreement Inspector", "COBALT = ANOMALY · WARM = RULE ENGINE")
    grp_opts = list(agree.keys())
    default_grps = [g for g in grp_opts if g != "neither"]
    grp_filter = st.multiselect("Filter Agreement Group", options=grp_opts, default=default_grps)
    filtered = df[df["agreement_group"].isin(grp_filter)] if grp_filter else df
    st.dataframe(
        filtered[["customer_id", "rule_score", "rule_band", "anomaly_score", "agreement_group", "interpretation"]].head(60),
        use_container_width=True,
        hide_index=True,
    )

    if not filtered.empty and meta:
        sel_cid = st.selectbox("Inspect Customer Side-by-Side", options=filtered["customer_id"].head(60).tolist())
        left_p, right_p = st.columns(2)
        with left_p:
            section_heading("Rule-Based Explanation", "PROMPT 05")
            try:
                rexp = client.risk_explanation(sel_cid, as_of.strip())
                st.write(f"**Score:** `{rexp['score']}/100` (`{rexp['band'].upper()}`) · Status: `{rexp['assessment_status']}`")
                if rexp.get("reasons"):
                    for r in rexp["reasons"]:
                        st.write(f"- **+{r['points']} pts** `{r['rule_id']}` {r['title']} (`{r.get('observed_value')}` vs `{r.get('threshold')}`)")
                else:
                    st.info("No rule thresholds triggered.")
            except ApiError as exc:
                st.warning(exc.message)
        with right_p:
            section_heading("Isolation Forest Explanation", "PROMPT 06")
            try:
                aexp = client.anomaly_explanation(sel_cid, as_of.strip())
                st.write(f"**Anomaly Score:** `{aexp['anomaly_score']:.2f}/100` · Flag: `{aexp['anomaly_flag']}` · Rank: `#{aexp['anomaly_rank']}`")
                devs = aexp.get("feature_deviations", [])
                if devs:
                    st.dataframe(pd.DataFrame(devs), use_container_width=True, hide_index=True)
                else:
                    st.caption("No strong standardized feature deviations (|z| >= 0.75).")
            except ApiError as exc:
                st.warning(exc.message)

    retro = comp.get("retrospective_analysis")
    if retro:
        section_heading("Limited Retrospective Review Check", "POST-PERIOD LABELS")
        st.markdown(f'<div class="rr-warn"><span class="rr-excluded-tag">EXCLUDED · POST-CUTOFF</span> <b>Label Limitation Notice:</b> {retro["limitation_warning"]}</div>', unsafe_allow_html=True)
        if retro.get("by_outcome"):
            st.dataframe(pd.DataFrame(retro["by_outcome"]), use_container_width=True, hide_index=True)
