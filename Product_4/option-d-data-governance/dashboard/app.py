"""DataSentinel — Cleanroom & Redaction Glass Governance Dashboard.

Launch from ``option-d-data-governance``:
    .\\.venv\\Scripts\\python.exe -m streamlit run dashboard/app.py --server.port 8501
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# Ensure project root is importable when launched via `streamlit run dashboard/app.py`.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st

from dashboard.api_client import APIError, DataSentinelAPIClient
from dashboard.components.ui import (
    render_api_error,
    render_callout,
    render_footer_disclaimer,
    render_telemetry_rail,
)
from dashboard.config import get_dashboard_config
from dashboard.pages.audit import render_audit_page
from dashboard.pages.classification import render_classification_page
from dashboard.pages.findings import render_findings_page
from dashboard.pages.overview import render_overview_page
from dashboard.pages.policies import render_policies_page
from dashboard.pages.remediations import render_remediations_page
from dashboard.pages.reviews import render_reviews_page
from dashboard.pages.sources import render_sources_page
from dashboard.styles.theme import inject_theme

# Four workspace lenses mapping cleanly to all eight original pages.
WORKSPACE_LENSES: dict[str, tuple[str, ...]] = {
    "Overview": ("Overview",),
    "Sources": ("Data Sources", "Data Classification"),
    "Findings": ("Governance Findings", "Human Reviews", "Remediation", "Policy Library"),
    "Audit": ("Audit History",),
}

NAV_ITEMS: tuple[str, ...] = tuple(
    page for pages in WORKSPACE_LENSES.values() for page in pages
)

_PAGE_TO_LENS: dict[str, str] = {
    page: lens for lens, pages in WORKSPACE_LENSES.items() for page in pages
}


def _short_scope_label(source: dict[str, Any]) -> str:
    """Derive a concise scope chip label from real source metadata."""
    name_l = str(source.get("source_name", "")).lower()
    if "crm" in name_l or "customer" in name_l:
        return "CRM"
    if "hr" in name_l or "employee" in name_l:
        return "HR"
    if "order" in name_l or "commerce" in name_l:
        return "ORDERS"
    if "log" in name_l:
        return "LOGS"
    return str(source.get("source_id", "SRC"))


def _compute_metadata_health(sources: list[dict[str, Any]]) -> tuple[int | None, int | None]:
    """Compute real populated/total metadata fields across registered sources."""
    if not sources:
        return None, None
    total = len(sources) * 3
    populated = sum(
        (1 if (s.get("owner") or "").strip() else 0)
        + (1 if (s.get("description") or "").strip() else 0)
        + (1 if (s.get("business_purpose") or "").strip() else 0)
        for s in sources
    )
    return populated, total


def _navigate(page_name: str) -> None:
    if page_name in NAV_ITEMS:
        st.session_state["nav_page"] = page_name
        st.rerun()


def _render_bulk_scan_panel(client: DataSentinelAPIClient, sources: list[dict[str, Any]]) -> None:
    """Explicit confirmation-gated bulk scan calling existing per-source API."""
    with st.container(border=True):
        c_title, c_close = st.columns([6, 1])
        with c_title:
            st.markdown("**Bulk Source Scan — In-Memory Profiling Only**")
        with c_close:
            if st.button("Close", key="close_bulk_scan", width="stretch"):
                st.session_state["show_bulk_scan_panel"] = False
                st.rerun()

        if not sources:
            st.info("No registered data sources are available to scan.")
            return

        render_callout(
            f"This action will sequentially invoke POST /api/sources/{{id}}/scan for all {len(sources)} "
            "registered source(s). Raw CSV values are processed in memory only and never persisted."
        )
        confirm = st.checkbox(
            f"Confirm scanning all {len(sources)} registered sources now.",
            key="confirm_bulk_scan",
        )
        if st.button("Execute Bulk Scan", type="primary", disabled=not confirm, key="exec_bulk_scan"):
            st.markdown('<div class="ds-scanline"></div>', unsafe_allow_html=True)
            bar = st.progress(0.0, text="Starting bulk scan...")
            results: list[tuple[str, str, str]] = []
            for idx, src in enumerate(sources, start=1):
                sid = src["source_id"]
                sname = src["source_name"]
                bar.progress((idx - 1) / len(sources), text=f"Scanning {sid} ({sname})...")
                try:
                    res = client.scan_source(sid)
                    results.append(
                        (
                            sid,
                            res["status"],
                            f"{res['rows_processed']} rows · {res['columns_discovered']} cols ({res['scan_id']})",
                        )
                    )
                except APIError as exc:
                    results.append((sid, "FAILED", exc.message))
            bar.progress(1.0, text="Bulk scan finished.")
            st.session_state["last_bulk_scan_results"] = results
            for sid, status_lbl, detail in results:
                if status_lbl == "COMPLETED":
                    st.success(f"`{sid}` COMPLETED — {detail}")
                else:
                    st.error(f"`{sid}` FAILED — {detail}")


def main() -> None:
    cfg = get_dashboard_config()
    st.set_page_config(
        page_title=f"{cfg.app_title} — {cfg.app_subtitle}",
        page_icon="◐",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    inject_theme()

    client = DataSentinelAPIClient(
        base_url=cfg.api_base_url,
        timeout_seconds=cfg.request_timeout_seconds,
    )

    api_connected = False
    sources: list[dict[str, Any]] = []
    try:
        health = client.get_health()
        api_connected = health.get("status") == "ok"
        if api_connected:
            sources = client.list_sources()
    except APIError:
        api_connected = False

    meta_pop, meta_tot = _compute_metadata_health(sources)

    if "nav_page" not in st.session_state or st.session_state["nav_page"] not in NAV_ITEMS:
        st.session_state["nav_page"] = NAV_ITEMS[0]
    if "source_scope_id" not in st.session_state:
        st.session_state["source_scope_id"] = None
    if "show_bulk_scan_panel" not in st.session_state:
        st.session_state["show_bulk_scan_panel"] = False

    # 1. Top privacy-safe telemetry rail
    render_telemetry_rail(
        connected=api_connected,
        api_url=cfg.api_base_url,
        metadata_populated=meta_pop,
        metadata_total=meta_tot,
    )

    # Compact inline source scope selector (display-only filter; never mutates backend)
    scope_options: dict[str, str | None] = {"ALL SOURCES": None}
    for s in sources:
        lbl = _short_scope_label(s)
        if lbl in scope_options:
            lbl = s["source_id"]
        scope_options[lbl] = s["source_id"]

    current_scope_id = st.session_state["source_scope_id"]
    current_scope_label = next(
        (lbl for lbl, sid in scope_options.items() if sid == current_scope_id),
        "ALL SOURCES",
    )
    if current_scope_label == "ALL SOURCES" and current_scope_id is not None:
        st.session_state["source_scope_id"] = None

    with st.container(key="ds_scope_bar"):
        sc_left, sc_right = st.columns([1.4, 4.6])
        with sc_left:
            st.markdown(
                '<div class="ds-mono" style="font-size:0.68rem;color:#54686B;padding-top:0.35rem;letter-spacing:0.06em;">'
                "SOURCE SCOPE (DISPLAY FILTER)"
                "</div>",
                unsafe_allow_html=True,
            )
        with sc_right:
            chosen_scope_lbl = st.radio(
                "Source Scope",
                options=list(scope_options.keys()),
                index=list(scope_options.keys()).index(current_scope_label),
                horizontal=True,
                label_visibility="collapsed",
                key="scope_selector_radio",
            )
            st.session_state["source_scope_id"] = scope_options[chosen_scope_lbl]

    active_scope_id: str | None = st.session_state["source_scope_id"]
    selected_page: str = st.session_state["nav_page"]
    active_lens: str = _PAGE_TO_LENS[selected_page]
    lens_pages = WORKSPACE_LENSES[active_lens]

    if not api_connected:
        render_api_error(
            f"Backend unavailable at {cfg.api_base_url}. Start FastAPI on port 8004 to load live governance data."
        )

    # Optional bulk scan panel toggled from the floating dock
    if st.session_state["show_bulk_scan_panel"]:
        _render_bulk_scan_panel(client, sources)

    # 2. Sub-navigation strip when a lens contains multiple original pages
    if len(lens_pages) > 1:
        with st.container(key="ds_subnav"):
            sub_cols = st.columns(len(lens_pages) + 1)
            for idx, page in enumerate(lens_pages):
                with sub_cols[idx]:
                    is_active = page == selected_page
                    if st.button(
                        page,
                        key=f"subnav_{page}",
                        type="primary" if is_active else "secondary",
                        width="stretch",
                    ):
                        _navigate(page)

    # 3. Main working canvas (all 8 original pages preserved)
    if selected_page == "Overview":
        render_overview_page(client, _navigate, scope_source_id=active_scope_id)
    elif selected_page == "Data Sources":
        render_sources_page(client, scope_source_id=active_scope_id)
    elif selected_page == "Data Classification":
        render_classification_page(client, scope_source_id=active_scope_id)
    elif selected_page == "Governance Findings":
        render_findings_page(client, scope_source_id=active_scope_id)
    elif selected_page == "Human Reviews":
        render_reviews_page(client, scope_source_id=active_scope_id)
    elif selected_page == "Remediation":
        render_remediations_page(client, scope_source_id=active_scope_id)
    elif selected_page == "Policy Library":
        render_policies_page(client)
    elif selected_page == "Audit History":
        render_audit_page(client, scope_source_id=active_scope_id)

    render_footer_disclaimer()

    # 4. Floating bottom optical navigation dock (4 workspace lenses + SCAN SOURCES)
    with st.container(key="ds_bottom_dock"):
        d1, d2, d3, d4, d5 = st.columns([1, 1, 1, 1, 1.35])
        lens_labels = [
            ("Overview", "◉ Overview", d1),
            ("Sources", "◫ Sources", d2),
            ("Findings", "◈ Findings", d3),
            ("Audit", "≡ Audit", d4),
        ]
        for lens_key, display_lbl, col in lens_labels:
            with col:
                is_current = active_lens == lens_key
                if st.button(
                    display_lbl,
                    key=f"dock_{lens_key}",
                    type="primary" if is_current else "secondary",
                    width="stretch",
                ):
                    target = WORKSPACE_LENSES[lens_key][0]
                    st.session_state["show_bulk_scan_panel"] = False
                    _navigate(target)
        with d5:
            with st.container(key="ds_dock_scan"):
                if st.button(
                    "SCAN SOURCES",
                    key="dock_scan_btn",
                    width="stretch",
                    disabled=not api_connected,
                ):
                    st.session_state["show_bulk_scan_panel"] = not st.session_state["show_bulk_scan_panel"]
                    st.rerun()


if __name__ == "__main__":
    main()
