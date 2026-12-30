"""Cleanroom & Redaction Glass design system for DataSentinel.

Preserves all Streamlit interactivity while presenting a restrained, precision
optical-laboratory aesthetic. All colors strictly follow the specified tokens.
"""

from __future__ import annotations

import streamlit as st

CLEANROOM_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:ital,opsz,wght@0,9..40,400;0,9..40,500;0,9..40,600;0,9..40,700&family=JetBrains+Mono:wght@400;500;600&display=swap');

:root {
    --ds-mist: #F6F8F8;
    --ds-white: #FFFFFF;
    --ds-hairline: #DCE4E4;
    --ds-obsidian: #0B1F23;
    --ds-slate-teal: #54686B;
    --ds-lab-teal: #0F766E;
    --ds-crimson: #BE123C;
    --ds-rust: #C2410C;
    --ds-amber: #B45309;
    --ds-neutral: #475569;
    --ds-ease: cubic-bezier(0.22, 1, 0.36, 1);
}

/* Base canvas and typography */
.stApp {
    background-color: var(--ds-mist);
    color: var(--ds-obsidian);
    font-family: "DM Sans", system-ui, -apple-system, "Segoe UI", sans-serif;
}

.stApp code, .stApp pre, .ds-mono {
    font-family: "JetBrains Mono", ui-monospace, SFMono-Regular, Consolas, monospace;
}

.ds-tabular {
    font-variant-numeric: tabular-nums;
}

/* Hide conventional Streamlit chrome once custom shell is active */
section[data-testid="stSidebar"],
button[data-testid="stSidebarCollapseButton"],
div[data-testid="stSidebarCollapsedControl"],
header[data-testid="stHeader"],
div[data-testid="stToolbar"],
#MainMenu,
footer {
    display: none !important;
    visibility: hidden !important;
}

/* Spacious working canvas with bottom clearance for floating dock */
.block-container {
    padding-top: 0.9rem !important;
    padding-bottom: 6.5rem !important;
    padding-left: 2rem !important;
    padding-right: 2rem !important;
    max-width: 1420px;
    animation: ds-fade-in 0.28s var(--ds-ease);
}

@keyframes ds-fade-in {
    from { opacity: 0.45; transform: translateY(4px); }
    to { opacity: 1; transform: translateY(0); }
}

/* Optical scan-line micro-interaction (only shown while an actual scan runs) */
@keyframes ds-scanline {
    0% { background-position: -200% 0; }
    100% { background-position: 200% 0; }
}
.ds-scanline {
    height: 2px;
    width: 100%;
    border-radius: 2px;
    margin: 0.45rem 0;
    background: linear-gradient(
        90deg,
        transparent 0%,
        var(--ds-lab-teal) 50%,
        transparent 100%
    );
    background-size: 50% 100%;
    animation: ds-scanline 1.6s linear infinite;
}

/* Top privacy telemetry rail */
.ds-telemetry-rail {
    background-color: var(--ds-white);
    border: 1px solid var(--ds-hairline);
    border-radius: 8px;
    padding: 0.52rem 0.95rem;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.65rem;
}
.ds-brand-inline {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    font-weight: 700;
    font-size: 0.92rem;
    color: var(--ds-obsidian);
    letter-spacing: -0.01em;
}
.ds-brand-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background-color: var(--ds-lab-teal);
    display: inline-block;
    flex-shrink: 0;
}
.ds-brand-dot-err {
    background-color: var(--ds-crimson);
}
.ds-telemetry-left {
    display: flex;
    align-items: center;
    gap: 0.9rem;
    flex-wrap: wrap;
}
.ds-telemetry-msg {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    color: var(--ds-lab-teal);
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
}
.ds-telemetry-right {
    display: flex;
    align-items: center;
    gap: 0.7rem;
    flex-wrap: wrap;
}
.ds-rail-chip {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.68rem;
    font-weight: 500;
    color: var(--ds-slate-teal);
    border: 1px solid var(--ds-hairline);
    background-color: var(--ds-mist);
    border-radius: 999px;
    padding: 0.16rem 0.6rem;
    white-space: nowrap;
}
.ds-rail-chip-ok {
    color: var(--ds-lab-teal);
    border-color: rgba(15, 118, 110, 0.35);
    background-color: rgba(15, 118, 110, 0.06);
}
.ds-rail-chip-err {
    color: var(--ds-crimson);
    border-color: rgba(190, 18, 60, 0.35);
    background-color: rgba(190, 18, 60, 0.06);
}
.ds-rail-chip-warn {
    color: var(--ds-amber);
    border: 1px dashed rgba(180, 83, 9, 0.55);
    background-color: rgba(180, 83, 9, 0.06);
}

/* Sub-navigation strip and triage quick-filter rail (2px Obsidian Teal active underline) */
.st-key-ds_subnav,
.st-key-ds_triage_qfilters {
    border-bottom: 1px solid var(--ds-hairline);
    padding-bottom: 0.3rem;
    margin-bottom: 0.9rem;
}
.st-key-ds_subnav .stButton > button,
.st-key-ds_triage_qfilters .stButton > button {
    background: transparent !important;
    border: none !important;
    border-bottom: 2px solid transparent !important;
    border-radius: 0 !important;
    color: var(--ds-slate-teal) !important;
    font-size: 0.8rem !important;
    font-weight: 500 !important;
    padding: 0.32rem 0.2rem !important;
    box-shadow: none !important;
    transition: color 0.18s var(--ds-ease), border-color 0.18s var(--ds-ease);
}
.st-key-ds_subnav .stButton > button:hover,
.st-key-ds_triage_qfilters .stButton > button:hover {
    color: var(--ds-obsidian) !important;
    border-bottom-color: var(--ds-hairline) !important;
}
.st-key-ds_subnav .stButton > button[kind="primary"],
.st-key-ds_triage_qfilters .stButton > button[kind="primary"] {
    color: var(--ds-obsidian) !important;
    font-weight: 700 !important;
    border-bottom: 2px solid var(--ds-obsidian) !important;
}

/* Floating bottom optical navigation dock */
.st-key-ds_bottom_dock {
    position: fixed !important;
    bottom: 16px !important;
    left: 50% !important;
    transform: translateX(-50%) !important;
    z-index: 999 !important;
    background-color: rgba(11, 31, 35, 0.94) !important;
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    border: 1px solid rgba(220, 228, 228, 0.16);
    border-radius: 999px !important;
    padding: 0.38rem 0.55rem !important;
    width: min(760px, 94vw) !important;
    box-shadow: 0 10px 28px rgba(11, 31, 35, 0.20);
}
.st-key-ds_bottom_dock .stHorizontalBlock {
    gap: 0.3rem !important;
    align-items: center !important;
}
.st-key-ds_bottom_dock .stButton > button {
    background: transparent !important;
    color: rgba(246, 248, 248, 0.80) !important;
    border: 1px solid transparent !important;
    border-radius: 999px !important;
    font-size: 0.78rem !important;
    font-weight: 500 !important;
    padding: 0.42rem 0.6rem !important;
    min-height: 2.1rem !important;
    transition: background-color 0.18s var(--ds-ease), color 0.18s var(--ds-ease);
}
.st-key-ds_bottom_dock .stButton > button:hover {
    background: rgba(246, 248, 248, 0.10) !important;
    color: #FFFFFF !important;
}
.st-key-ds_bottom_dock .stButton > button[kind="primary"] {
    background: var(--ds-lab-teal) !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
    border-color: var(--ds-lab-teal) !important;
}
.st-key-ds_dock_scan .stButton > button {
    background: #FFFFFF !important;
    color: var(--ds-obsidian) !important;
    font-family: "JetBrains Mono", Consolas, monospace !important;
    font-size: 0.7rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.04em !important;
    border-radius: 999px !important;
}
.st-key-ds_dock_scan .stButton > button:hover {
    background: var(--ds-mist) !important;
}

/* Inline scope filter rail styling */
.st-key-ds_scope_bar [data-testid="stRadio"] > div {
    gap: 0.35rem;
}
.st-key-ds_scope_bar [data-testid="stRadio"] label {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.7rem;
    padding: 0.2rem 0.55rem;
    border-radius: 999px;
    border: 1px solid var(--ds-hairline);
    background-color: var(--ds-white);
    color: var(--ds-slate-teal);
}

/* Page header */
.ds-page-header {
    padding: 0.35rem 0 0.75rem 0;
    margin-bottom: 1rem;
    border-bottom: 1px solid var(--ds-hairline);
}
.ds-page-kicker {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--ds-lab-teal);
    margin-bottom: 0.22rem;
}
.ds-page-title {
    font-size: 1.68rem;
    font-weight: 700;
    color: var(--ds-obsidian);
    margin: 0;
    letter-spacing: -0.02em;
    line-height: 1.18;
}
.ds-page-sub {
    font-size: 0.89rem;
    color: var(--ds-slate-teal);
    margin: 0.3rem 0 0 0;
}

/* Laboratory surfaces */
.ds-card {
    background-color: var(--ds-white);
    border: 1px solid var(--ds-hairline);
    border-radius: 8px;
    padding: 1rem 1.15rem;
    margin-bottom: 0.75rem;
    transition: border-color 0.18s var(--ds-ease);
}
.ds-card:hover {
    border-color: #B8C7C7;
}
.ds-card-dashed-amber {
    border: 1px dashed var(--ds-amber);
    background-color: rgba(180, 83, 9, 0.03);
}
.ds-card-active {
    border: 1.5px solid var(--ds-obsidian);
}

/* Asymmetric ledger metric row */
.ds-ledger-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.75rem;
    margin-bottom: 0.9rem;
}
.ds-ledger-cell {
    background-color: var(--ds-white);
    border: 1px solid var(--ds-hairline);
    border-radius: 8px;
    padding: 0.9rem 1.05rem;
}
.ds-ledger-label {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.67rem;
    font-weight: 600;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--ds-slate-teal);
}
.ds-ledger-value {
    font-size: 2.05rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    letter-spacing: -0.025em;
    color: var(--ds-obsidian);
    line-height: 1.12;
    margin: 0.25rem 0 0.2rem 0;
}
.ds-ledger-note {
    font-size: 0.76rem;
    color: var(--ds-slate-teal);
}
.ds-accent-teal { color: var(--ds-lab-teal); }
.ds-accent-crimson { color: var(--ds-crimson); }
.ds-accent-rust { color: var(--ds-rust); }
.ds-accent-amber { color: var(--ds-amber); }

/* KPI card (compatible helper) */
.ds-kpi {
    background-color: var(--ds-white);
    border: 1px solid var(--ds-hairline);
    border-radius: 8px;
    padding: 0.85rem 1rem;
    height: 100%;
}
.ds-kpi-label {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.66rem;
    font-weight: 600;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--ds-slate-teal);
}
.ds-kpi-value {
    font-size: 1.65rem;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
    color: var(--ds-obsidian);
    margin: 0.22rem 0 0.14rem 0;
    line-height: 1.15;
}
.ds-kpi-note {
    font-size: 0.74rem;
    color: var(--ds-slate-teal);
}
.ds-kpi-accent-teal { border-top: 2px solid var(--ds-lab-teal); }
.ds-kpi-accent-amber { border-top: 2px solid var(--ds-amber); }
.ds-kpi-accent-red { border-top: 2px solid var(--ds-crimson); }
.ds-kpi-accent-slate { border-top: 2px solid var(--ds-obsidian); }

/* Section headers */
.ds-section-title {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.72rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ds-slate-teal);
    margin: 1rem 0 0.55rem 0;
    padding-bottom: 0.32rem;
    border-bottom: 1px solid var(--ds-hairline);
}

/* Badges — exact palette tokens, never relying on colour alone */
.ds-badge {
    display: inline-block;
    font-family: "JetBrains Mono", Consolas, monospace;
    padding: 0.15rem 0.5rem;
    border-radius: 4px;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.03em;
    border: 1px solid transparent;
    white-space: nowrap;
}
.ds-badge-crimson {
    color: var(--ds-crimson);
    background: rgba(190, 18, 60, 0.07);
    border-color: rgba(190, 18, 60, 0.32);
}
.ds-badge-rust {
    color: var(--ds-rust);
    background: rgba(194, 65, 12, 0.07);
    border-color: rgba(194, 65, 12, 0.32);
}
.ds-badge-amber {
    color: var(--ds-amber);
    background: rgba(180, 83, 9, 0.07);
    border: 1px dashed rgba(180, 83, 9, 0.55);
}
.ds-badge-teal {
    color: var(--ds-lab-teal);
    background: rgba(15, 118, 110, 0.07);
    border-color: rgba(15, 118, 110, 0.32);
}
.ds-badge-slate {
    color: var(--ds-neutral);
    background: rgba(71, 85, 105, 0.07);
    border-color: rgba(71, 85, 105, 0.28);
}

/* Frosted-glass evidence pills */
.ds-pill-row {
    display: flex;
    flex-wrap: wrap;
    gap: 0.45rem;
    margin: 0.45rem 0 0.65rem 0;
}
.ds-evidence-pill {
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.66rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    color: var(--ds-obsidian);
    background: rgba(255, 255, 255, 0.72);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    border: 1px solid var(--ds-hairline);
    border-radius: 999px;
    padding: 0.2rem 0.65rem;
    transition: border-color 0.18s var(--ds-ease), transform 0.18s var(--ds-ease);
}
.ds-evidence-pill:hover {
    border-color: var(--ds-lab-teal);
    transform: translateY(-1px);
}
.ds-evidence-pill-teal {
    color: var(--ds-lab-teal);
    border-color: rgba(15, 118, 110, 0.32);
}

/* Callouts */
.ds-callout {
    background-color: var(--ds-white);
    border: 1px solid var(--ds-hairline);
    border-left: 3px solid var(--ds-lab-teal);
    border-radius: 6px;
    padding: 0.62rem 0.9rem;
    font-size: 0.82rem;
    color: var(--ds-obsidian);
    margin: 0.45rem 0 0.85rem 0;
}
.ds-callout-warn {
    border-color: rgba(180, 83, 9, 0.45);
    border-left: 3px solid var(--ds-amber);
    border-style: dashed dashed dashed solid;
    background-color: rgba(180, 83, 9, 0.04);
    color: var(--ds-obsidian);
}

/* Context vs Regex spotlight comparison */
.ds-compare-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 0.85rem;
}
.ds-compare-card {
    background-color: var(--ds-white);
    border: 1px solid var(--ds-hairline);
    border-radius: 8px;
    padding: 1rem 1.15rem;
}
.ds-compare-card-restricted {
    border-left: 3px solid var(--ds-crimson);
}
.ds-compare-card-internal {
    border-left: 3px solid var(--ds-neutral);
}

/* Audit hygiene tag */
.ds-audit-tag {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    font-family: "JetBrains Mono", Consolas, monospace;
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    color: var(--ds-lab-teal);
    border: 1px solid rgba(15, 118, 110, 0.35);
    background-color: rgba(15, 118, 110, 0.06);
    border-radius: 4px;
    padding: 0.18rem 0.55rem;
}

/* Clean buttons */
.stButton > button[kind="primary"] {
    background-color: var(--ds-obsidian);
    border-color: var(--ds-obsidian);
    color: #FFFFFF;
    transition: background-color 0.18s var(--ds-ease), transform 0.12s var(--ds-ease);
}
.stButton > button[kind="primary"]:hover {
    background-color: var(--ds-lab-teal);
    border-color: var(--ds-lab-teal);
}
.stButton > button:active {
    transform: translateY(1px);
}

/* Subtle footer */
.ds-footer {
    margin-top: 2rem;
    padding-top: 0.8rem;
    border-top: 1px solid var(--ds-hairline);
    font-size: 0.74rem;
    color: var(--ds-slate-teal);
}

/* Responsive adjustments */
@media (max-width: 1180px) {
    .block-container {
        padding-left: 1.1rem !important;
        padding-right: 1.1rem !important;
    }
    .ds-ledger-value {
        font-size: 1.7rem;
    }
}
@media (max-width: 820px) {
    .ds-compare-grid,
    .ds-ledger-grid {
        grid-template-columns: 1fr;
    }
    .ds-telemetry-rail {
        flex-direction: column;
        align-items: flex-start;
    }
    .st-key-ds_bottom_dock {
        width: 96vw !important;
        bottom: 10px !important;
    }
}
</style>
"""


def inject_theme() -> None:
    """Inject the Cleanroom & Redaction Glass design system CSS."""
    st.markdown(CLEANROOM_CSS, unsafe_allow_html=True)
