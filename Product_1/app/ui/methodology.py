"""Screen 7 — Methodology & Responsible-Use Transparency (live from /api/v1/analytics/methodology)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import kpi_card, page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Methodology & Responsible-Use Transparency",
        "Live specification sourced directly from backend registries and persisted Isolation Forest metadata.",
    )

    try:
        m = client.analytics_methodology()
    except ApiError as exc:
        st.error(f"Failed to load methodology from backend: {exc.message}")
        return

    st.markdown(
        '<div class="rr-warn"><b>Responsible-Use Statement:</b> RiskRadar prioritizes investigations. '
        'It does <b>not</b> declare customers fraudulent, does <b>not</b> automatically block accounts, '
        'and never uses post-period reviewed outcomes to compute historical features or scores. '
        'Shared-device usage alone and <code>legacy_blocked</code> flags contribute <b>0 risk points</b>.</div>',
        unsafe_allow_html=True,
    )

    k1, k2, k3 = st.columns(3)
    with k1:
        kpi_card("Risk Method Version", m["risk_method_version"], m["formula"])
    with k2:
        kpi_card("Feature Version", m["feature_version"], f"{len(m['features'])} point-in-time features")
    with k3:
        kpi_card("Anomaly Model", m["anomaly_model_version"], "Unsupervised Isolation Forest")

    st.markdown("#### 1. Risk Scoring Methodology & Bands (0–100 Integer Cap)")
    st.dataframe(pd.DataFrame(m["risk_bands"]), use_container_width=True, hide_index=True)

    rc_rows = m.get("reason_codes", [])
    if rc_rows:
        st.markdown("#### Active Rules (`R01`–`R06` from Central Registry)")
        st.dataframe(
            pd.DataFrame([
                {
                    "Rule": r.get("rule_id", r["code"]),
                    "Code": r["code"],
                    "Label": r["label"],
                    "Trigger Condition": r.get("trigger_definition", r.get("rule_condition", "")),
                    "Points": r["points"],
                    "Window": r.get("observation_window", ""),
                    "Explanation": r["description"],
                }
                for r in rc_rows
            ]),
            use_container_width=True,
            hide_index=True,
        )

    st.markdown(f"#### 2. Point-in-Time Feature Methodology (`{m.get('temporal_rule', '< as_of UTC')}`)")
    f_df = pd.DataFrame(m["features"])
    cols = [c for c in ["name", "data_type", "lookback_window", "description", "missing_data_behavior"] if c in f_df.columns]
    st.dataframe(f_df[cols] if cols else f_df, use_container_width=True, hide_index=True)

    st.markdown("#### 3. Isolation Forest Anomaly Detection & In-Sample Disclosure")
    ad = m.get("anomaly_detection", {})
    if ad.get("evaluation_disclosure"):
        st.warning(ad["evaluation_disclosure"])
    a1, a2, a3, a4 = st.columns(4)
    a1.metric("Training Cutoff", str(ad.get("training_cutoff", "N/A"))[:10])
    a2.metric("Training Population", str(ad.get("training_population_size", "N/A")))
    a3.metric("Features Used", str(ad.get("feature_count", len(ad.get("features_used", [])))))
    a4.metric("Random Seed", str(ad.get("parameters", {}).get("random_state", "N/A")))
    st.json(ad)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Responsible-Use Safeguards")
        for s in m.get("safeguards", []):
            st.success(f"✓ {s}")
    with c2:
        st.markdown("#### Known Limitations")
        for lim in m.get("limitations", []):
            st.warning(f"⚠ {lim}")
