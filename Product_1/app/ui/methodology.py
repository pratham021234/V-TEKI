"""Screen 7 — Methodology & Limitations (loaded dynamically from /api/v1/risk/methodology)."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from app.ui.api_client import ApiError, RiskRadarClient
from app.ui.theme import kpi_card, page_header


def render(client: RiskRadarClient) -> None:
    page_header(
        "Methodology & Responsible-Use Limitations",
        "Live specification of RiskRadar's actual scoring rules, point-in-time feature windows, anomaly detection setup, and known limitations.",
    )

    try:
        m = client.methodology()
    except ApiError as exc:
        st.error(f"Failed to load methodology from backend: {exc.message}")
        return

    k1, k2, k3 = st.columns(3)
    with k1:
        kpi_card("Risk Method Version", m["risk_method_version"], m["formula"])
    with k2:
        kpi_card("Feature Version", m["feature_version"], f"{len(m['features'])} point-in-time features")
    with k3:
        kpi_card("Anomaly Model", m["anomaly_model_version"], "Unsupervised Isolation Forest")

    st.markdown("#### Risk Priority Bands")
    st.dataframe(pd.DataFrame(m["risk_bands"]), use_container_width=True, hide_index=True)

    st.markdown("#### Versioned Reason Codes & Scoring Weights")
    st.dataframe(
        pd.DataFrame(m["reason_codes"])[["code", "label", "points", "severity", "rule_condition", "description"]],
        use_container_width=True,
        hide_index=True,
    )

    st.markdown("#### Point-in-Time Feature Dictionary")
    st.dataframe(pd.DataFrame(m["features"]), use_container_width=True, hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("#### Responsible-Use Safeguards")
        for s in m["safeguards"]:
            st.success(f"✓ {s}")
    with c2:
        st.markdown("#### Known Limitations")
        for lim in m["limitations"]:
            st.warning(f"⚠ {lim}")

    st.markdown("#### Isolation Forest Configuration")
    st.json(m["anomaly_detection"])
