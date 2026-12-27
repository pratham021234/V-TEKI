"""Forensic Editorial design system & shared presentation helpers for RiskRadar.

Pure presentation layer — zero backend, scoring, ML, or database logic.
"""

from __future__ import annotations

import html
from typing import Any, Sequence

import plotly.graph_objects as go
import streamlit as st

# ── Exact Forensic Editorial Color Tokens ─────────────────────────────────────
CANVAS = "#F7F6F2"       # Archival Bone
PAPER = "#FFFFFF"        # Crisp Paper
HAIRLINE = "#E2DFD7"     # Structural Hairline
HAIRLINE_STRONG = "#CBC6BA"
INK = "#141413"          # Primary Ink
INK_MUTED = "#63615B"    # Secondary Ink

CRITICAL = "#D9381E"     # Critical Risk
HIGH = "#C86D1F"         # High Risk
MEDIUM = "#B59410"       # Medium Risk
LOW = "#4A6B5D"          # Low Risk
ANOMALY = "#1D4ED8"      # Anomaly Cobalt (Isolation Forest)
QUARANTINE = "#9D174D"   # Quarantine / Invalid Records
UNASSESSED = "#9A968E"   # Neutral Archival Slate (Unassessed)

SURFACE_SUBTLE = "#F0EEE8"
SURFACE_WARM = "#FBF9F4"

CATEGORY_COLORS = {
    "critical": CRITICAL,
    "high": HIGH,
    "medium": MEDIUM,
    "low": LOW,
    "unassessed": UNASSESSED,
}

CATEGORY_BG = {
    "critical": "#FCECE8",
    "high": "#FBF1E6",
    "medium": "#F9F4E0",
    "low": "#EBF0EE",
    "unassessed": "#EFECE6",
}

PRIO_COLORS = {
    "CRITICAL": CRITICAL,
    "HIGH": HIGH,
    "MEDIUM": MEDIUM,
    "LOW": LOW,
}

SLA_COLORS = {
    "ON_TRACK": LOW,
    "AT_RISK": HIGH,
    "OVERDUE": CRITICAL,
    "MET": LOW,
    "CLOSED_LATE": QUARANTINE,
}

CASE_STATUS_COLORS = {
    "OPEN": ANOMALY,
    "IN_PROGRESS": "#2B59A2",
    "PENDING_INFORMATION": MEDIUM,
    "ESCALATED": CRITICAL,
    "PENDING_REVIEW": "#6B4E71",
    "RESOLVED": LOW,
    "CLOSED": INK_MUTED,
}

FONT_SANS = "'Plus Jakarta Sans', 'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif"
FONT_MONO = "'JetBrains Mono', 'IBM Plex Mono', ui-monospace, 'Cascadia Mono', Consolas, monospace"


def _esc(value: Any) -> str:
    return html.escape("" if value is None else str(value))


def inject_theme() -> None:
    """Inject the Forensic Editorial stylesheet with accessible states and reduced-motion support."""
    st.markdown(
        f"""
        <style>
        @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;600;700&family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');

        :root {{
            --rr-canvas: {CANVAS};
            --rr-paper: {PAPER};
            --rr-hairline: {HAIRLINE};
            --rr-hairline-strong: {HAIRLINE_STRONG};
            --rr-ink: {INK};
            --rr-muted: {INK_MUTED};
            --rr-subtle: {SURFACE_SUBTLE};
            --rr-critical: {CRITICAL};
            --rr-high: {HIGH};
            --rr-medium: {MEDIUM};
            --rr-low: {LOW};
            --rr-anomaly: {ANOMALY};
            --rr-quarantine: {QUARANTINE};
            --rr-unassessed: {UNASSESSED};
            --rr-sans: {FONT_SANS};
            --rr-mono: {FONT_MONO};
            --rr-ease: cubic-bezier(0.22, 1, 0.36, 1);
        }}

        /* ── Global Canvas & Typography ───────────────────────────── */
        html, body, .stApp {{
            background-color: var(--rr-canvas) !important;
            color: var(--rr-ink) !important;
            font-family: var(--rr-sans) !important;
            -webkit-font-smoothing: antialiased;
        }}
        .stApp p, .stApp li, .stApp label, .stApp span, .stApp div {{
            font-family: var(--rr-sans);
        }}
        code, pre, kbd, .rr-mono {{
            font-family: var(--rr-mono) !important;
            font-variant-numeric: tabular-nums;
        }}
        .stApp code {{
            background: var(--rr-subtle);
            color: var(--rr-ink);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
            padding: 0.08rem 0.32rem;
            font-size: 0.84em;
        }}

        /* Hide oversized default sidebar & Streamlit header chrome cleanly */
        [data-testid="stSidebar"],
        [data-testid="collapsedControl"],
        [data-testid="stHeader"],
        footer,
        #MainMenu {{
            display: none !important;
        }}

        .block-container {{
            padding: 1rem 2rem 3rem 2rem !important;
            max-width: 1440px !important;
            animation: rr-fade-in 180ms var(--rr-ease);
        }}

        @keyframes rr-fade-in {{
            from {{ opacity: 0.92; transform: translateY(3px); }}
            to {{ opacity: 1; transform: translateY(0); }}
        }}

        /* Focus visibility & keyboard accessibility */
        button:focus-visible, input:focus-visible, textarea:focus-visible,
        select:focus-visible, [tabindex]:focus-visible {{
            outline: 2px solid var(--rr-ink) !important;
            outline-offset: 2px !important;
        }}

        /* ── Temporal Context Rail & Top Utility Bar ──────────────── */
        .rr-temporal-rail {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            justify-content: space-between;
            gap: 0.5rem 1.2rem;
            background: var(--rr-ink);
            color: #F7F6F2;
            padding: 0.48rem 0.95rem;
            border-radius: 2px;
            margin-bottom: 0.55rem;
            font-family: var(--rr-mono);
            font-size: 0.72rem;
            letter-spacing: 0.04em;
            font-variant-numeric: tabular-nums;
        }}
        .rr-temporal-rail span {{
            font-family: var(--rr-mono) !important;
        }}
        .rr-tr-group {{
            display: flex;
            flex-wrap: wrap;
            align-items: center;
            gap: 0.75rem;
        }}
        .rr-tr-dot {{
            display: inline-block;
            width: 7px;
            height: 7px;
            border-radius: 50%;
            margin-right: 0.35rem;
            vertical-align: middle;
        }}
        .rr-tr-chip {{
            display: inline-flex;
            align-items: center;
            gap: 0.3rem;
            padding: 0.14rem 0.46rem;
            border: 1px solid rgba(247, 246, 242, 0.24);
            border-radius: 2px;
            background: rgba(255, 255, 255, 0.06);
            font-size: 0.68rem;
            text-transform: uppercase;
            white-space: nowrap;
        }}
        .rr-tr-excluded {{
            border-color: rgba(217, 56, 30, 0.55);
            color: #FFD7D0;
            background: rgba(217, 56, 30, 0.16);
        }}

        /* ── Brand Masthead Row ───────────────────────────────────── */
        .rr-wordmark {{
            display: flex;
            align-items: baseline;
            gap: 0.6rem;
            padding: 0.18rem 0;
        }}
        .rr-wordmark-title {{
            font-family: var(--rr-sans) !important;
            font-size: 1.05rem;
            font-weight: 800;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: var(--rr-ink);
        }}
        .rr-wordmark-sub {{
            font-family: var(--rr-mono) !important;
            font-size: 0.68rem;
            letter-spacing: 0.04em;
            color: var(--rr-muted);
            text-transform: uppercase;
        }}

        /* ── Workspace Navigation Dock ────────────────────────────── */
        .rr-dock-rule {{
            border-top: 1px solid var(--rr-hairline);
            border-bottom: 1px solid var(--rr-hairline-strong);
            padding: 0.25rem 0;
            margin: 0.15rem 0 1.05rem 0;
        }}
        .rr-dock-marker {{
            height: 1px;
            background: transparent;
            margin-bottom: -0.45rem;
        }}

        /* Global Button Styling — Swiss-Tactical hairline buttons */
        .stButton > button,
        .stFormSubmitButton > button,
        [data-testid="stPopover"] > button {{
            border-radius: 2px !important;
            border: 1px solid var(--rr-hairline-strong) !important;
            background-color: var(--rr-paper) !important;
            color: var(--rr-ink) !important;
            font-family: var(--rr-sans) !important;
            font-size: 0.79rem !important;
            font-weight: 600 !important;
            letter-spacing: 0.02em !important;
            padding: 0.38rem 0.75rem !important;
            box-shadow: none !important;
            transition: background-color 120ms var(--rr-ease),
                        border-color 120ms var(--rr-ease),
                        color 120ms var(--rr-ease),
                        transform 80ms var(--rr-ease) !important;
        }}
        .stButton > button:hover,
        .stFormSubmitButton > button:hover,
        [data-testid="stPopover"] > button:hover {{
            background-color: var(--rr-subtle) !important;
            border-color: var(--rr-ink) !important;
        }}
        .stButton > button:active,
        .stFormSubmitButton > button:active {{
            transform: translateY(1px);
        }}
        .stButton > button[kind="primary"],
        .stFormSubmitButton > button[kind="primary"] {{
            background-color: var(--rr-ink) !important;
            border-color: var(--rr-ink) !important;
            color: #F7F6F2 !important;
        }}
        .stButton > button[kind="primary"]:hover,
        .stFormSubmitButton > button[kind="primary"]:hover {{
            background-color: #2A2926 !important;
            border-color: #2A2926 !important;
        }}
        .stButton > button:disabled {{
            opacity: 0.45 !important;
        }}

        /* ── Editorial Page Header ────────────────────────────────── */
        .rr-header {{
            display: flex;
            flex-wrap: wrap;
            align-items: flex-end;
            justify-content: space-between;
            gap: 0.5rem 1.5rem;
            padding: 0.15rem 0 0.9rem 0;
            border-bottom: 1.5px solid var(--rr-ink);
            margin-bottom: 1.15rem;
        }}
        .rr-kicker {{
            font-family: var(--rr-mono) !important;
            font-size: 0.68rem;
            font-weight: 600;
            letter-spacing: 0.12em;
            text-transform: uppercase;
            color: var(--rr-muted);
            margin-bottom: 0.22rem;
        }}
        .rr-title {{
            font-family: var(--rr-sans) !important;
            font-size: 1.85rem;
            font-weight: 700;
            letter-spacing: -0.025em;
            line-height: 1.12;
            color: var(--rr-ink);
            margin: 0;
        }}
        .rr-subtitle {{
            font-size: 0.9rem;
            color: var(--rr-muted);
            margin-top: 0.28rem;
            max-width: 78ch;
            line-height: 1.45;
        }}
        .rr-header-meta {{
            font-family: var(--rr-mono) !important;
            font-size: 0.72rem;
            color: var(--rr-muted);
            text-align: right;
            font-variant-numeric: tabular-nums;
        }}

        /* ── Section Heading ──────────────────────────────────────── */
        .rr-section-head {{
            display: flex;
            align-items: baseline;
            justify-content: space-between;
            gap: 1rem;
            border-bottom: 1px solid var(--rr-hairline-strong);
            padding-bottom: 0.34rem;
            margin: 1.1rem 0 0.75rem 0;
        }}
        .rr-section-title {{
            font-family: var(--rr-sans) !important;
            font-size: 0.88rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            color: var(--rr-ink);
        }}
        .rr-section-meta {{
            font-family: var(--rr-mono) !important;
            font-size: 0.7rem;
            color: var(--rr-muted);
            font-variant-numeric: tabular-nums;
        }}

        /* ── Flat Archival Cards & Hero Metrics ───────────────────── */
        .rr-card {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-top: 2px solid var(--rr-ink);
            border-radius: 2px;
            padding: 0.82rem 0.95rem;
            margin-bottom: 0.75rem;
            transition: border-color 120ms var(--rr-ease);
        }}
        .rr-card:hover {{
            border-color: var(--rr-hairline-strong);
        }}
        .rr-kpi-label {{
            font-family: var(--rr-mono) !important;
            font-size: 0.67rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.08em;
            color: var(--rr-muted);
            margin-bottom: 0.3rem;
        }}
        .rr-kpi-value {{
            font-family: var(--rr-mono) !important;
            font-size: 1.68rem;
            font-weight: 700;
            color: var(--rr-ink);
            line-height: 1.08;
            letter-spacing: -0.03em;
            font-variant-numeric: tabular-nums;
        }}
        .rr-kpi-meta {{
            font-family: var(--rr-sans) !important;
            font-size: 0.75rem;
            color: var(--rr-muted);
            margin-top: 0.3rem;
        }}
        .rr-hero {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-top: 3px solid var(--rr-ink);
            border-radius: 2px;
            padding: 1.05rem 1.2rem;
            height: 100%;
        }}
        .rr-hero-value {{
            font-family: var(--rr-mono) !important;
            font-size: 3.1rem;
            font-weight: 700;
            line-height: 1.0;
            letter-spacing: -0.04em;
            font-variant-numeric: tabular-nums;
            margin: 0.25rem 0 0.35rem 0;
        }}
        .rr-hero-value.sm {{
            font-size: 2.15rem;
        }}

        /* ── Proportional Stacked Risk Bar ────────────────────────── */
        .rr-prop-wrap {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
            padding: 0.9rem 1rem;
            margin: 0.5rem 0 0.9rem 0;
        }}
        .rr-prop-bar {{
            display: flex;
            width: 100%;
            height: 22px;
            border-radius: 2px;
            overflow: hidden;
            border: 1px solid var(--rr-hairline);
            margin: 0.55rem 0 0.65rem 0;
        }}
        .rr-prop-seg {{
            height: 100%;
            transition: opacity 120ms var(--rr-ease);
        }}
        .rr-prop-seg:hover {{
            opacity: 0.82;
        }}
        .rr-prop-legend {{
            display: flex;
            flex-wrap: wrap;
            gap: 0.5rem 1.3rem;
            font-family: var(--rr-mono) !important;
            font-size: 0.74rem;
            font-variant-numeric: tabular-nums;
        }}
        .rr-prop-item {{
            display: inline-flex;
            align-items: center;
            gap: 0.4rem;
            color: var(--rr-ink);
        }}
        .rr-prop-swatch {{
            display: inline-block;
            width: 9px;
            height: 9px;
            border-radius: 1px;
        }}

        /* ── Archival Badges & Score Micro-Gauge ──────────────────── */
        .rr-badge {{
            display: inline-flex;
            align-items: center;
            gap: 0.32rem;
            padding: 0.14rem 0.48rem;
            border-radius: 2px;
            border: 1px solid currentColor;
            font-family: var(--rr-mono) !important;
            font-size: 0.68rem;
            font-weight: 700;
            letter-spacing: 0.06em;
            text-transform: uppercase;
            white-space: nowrap;
        }}
        .rr-gauge-wrap {{
            display: inline-flex;
            align-items: center;
            gap: 0.55rem;
            font-family: var(--rr-mono) !important;
            font-size: 0.8rem;
            font-weight: 700;
            font-variant-numeric: tabular-nums;
        }}
        .rr-gauge-track {{
            width: 72px;
            height: 6px;
            background: var(--rr-subtle);
            border: 1px solid var(--rr-hairline);
            border-radius: 1px;
            overflow: hidden;
        }}
        .rr-gauge-fill {{
            height: 100%;
        }}

        /* ── Callouts / Disclaimers / Quarantine Hatched Banner ──── */
        .rr-disclaimer {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-left: 3px solid var(--rr-ink);
            padding: 0.62rem 0.88rem;
            border-radius: 2px;
            font-size: 0.81rem;
            color: var(--rr-ink);
            margin: 0.55rem 0 0.8rem 0;
            line-height: 1.45;
        }}
        .rr-warn {{
            background: #FBF8EE;
            border: 1px solid #E8DEC0;
            border-left: 3px solid var(--rr-high);
            padding: 0.62rem 0.88rem;
            border-radius: 2px;
            font-size: 0.81rem;
            color: #4A3214;
            margin: 0.55rem 0 0.8rem 0;
            line-height: 1.45;
        }}
        .rr-quarantine-band {{
            background: repeating-linear-gradient(
                -45deg,
                #FDF6F9,
                #FDF6F9 8px,
                #F8EBF1 8px,
                #F8EBF1 16px
            );
            border: 1px solid #DFC3CF;
            border-left: 4px solid var(--rr-quarantine);
            padding: 0.68rem 0.95rem;
            border-radius: 2px;
            font-size: 0.82rem;
            color: #5B1030;
            margin: 0.6rem 0 0.85rem 0;
        }}
        .rr-excluded-tag {{
            display: inline-block;
            font-family: var(--rr-mono) !important;
            font-size: 0.65rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            color: var(--rr-critical);
            background: #FCECE8;
            border: 1px solid #E9B9AF;
            padding: 0.1rem 0.42rem;
            border-radius: 2px;
            text-transform: uppercase;
        }}

        /* ── Dossier Masthead & Ledger Rows ───────────────────────── */
        .rr-dossier-head {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline-strong);
            border-left: 5px solid var(--rr-ink);
            border-radius: 2px;
            padding: 1rem 1.25rem;
            margin-bottom: 0.9rem;
            display: flex;
            flex-wrap: wrap;
            justify-content: space-between;
            align-items: center;
            gap: 1rem;
        }}
        .rr-dossier-id {{
            font-family: var(--rr-mono) !important;
            font-size: 1.55rem;
            font-weight: 700;
            color: var(--rr-ink);
            letter-spacing: -0.02em;
        }}
        .rr-ledger {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
            overflow-x: auto;
        }}
        .rr-ledger-row {{
            display: grid;
            grid-template-columns: 52px 118px 136px 96px minmax(180px, 1fr) 128px 168px;
            gap: 0.65rem;
            align-items: center;
            min-height: 58px;
            padding: 0.48rem 0.85rem;
            border-bottom: 1px solid var(--rr-hairline);
            border-left: 3px solid transparent;
            transition: background-color 110ms var(--rr-ease);
            font-size: 0.82rem;
        }}
        .rr-ledger-row:last-child {{
            border-bottom: none;
        }}
        .rr-ledger-row:hover {{
            background: var(--rr-subtle);
        }}
        .rr-ledger-header {{
            min-height: 36px;
            background: var(--rr-subtle);
            font-family: var(--rr-mono) !important;
            font-size: 0.66rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            color: var(--rr-muted);
            border-bottom: 1px solid var(--rr-hairline-strong);
        }}
        .rr-ledger-header:hover {{
            background: var(--rr-subtle);
        }}

        /* ── Activity Feed & Timeline Spine ───────────────────────── */
        .rr-feed {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
        }}
        .rr-feed-row {{
            display: grid;
            grid-template-columns: 148px 110px 1fr 74px;
            gap: 0.6rem;
            align-items: baseline;
            padding: 0.48rem 0.78rem;
            border-bottom: 1px solid var(--rr-hairline);
            font-size: 0.77rem;
            transition: background-color 100ms var(--rr-ease);
        }}
        .rr-feed-row:last-child {{ border-bottom: none; }}
        .rr-feed-row:hover {{ background: var(--rr-subtle); }}
        .rr-spine {{
            position: relative;
            border-left: 2px solid var(--rr-hairline-strong);
            padding-left: 1.05rem;
            margin: 0.4rem 0 0.8rem 0.4rem;
        }}
        .rr-spine-item {{
            position: relative;
            padding: 0.48rem 0.72rem;
            margin-bottom: 0.45rem;
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
        }}
        .rr-spine-dot {{
            position: absolute;
            left: -1.42rem;
            top: 0.78rem;
            width: 9px;
            height: 9px;
            border-radius: 50%;
            border: 2px solid var(--rr-canvas);
        }}

        /* ── Airlock Ingestion Pipeline ───────────────────────────── */
        .rr-pipeline {{
            display: grid;
            grid-template-columns: 1fr auto 1fr auto 1fr;
            gap: 0.55rem;
            align-items: stretch;
            margin: 0.5rem 0 0.95rem 0;
        }}
        .rr-pipe-stage {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-top: 3px solid var(--rr-ink);
            border-radius: 2px;
            padding: 0.8rem 0.95rem;
        }}
        .rr-pipe-arrow {{
            display: flex;
            align-items: center;
            justify-content: center;
            font-family: var(--rr-mono) !important;
            font-size: 1.15rem;
            color: var(--rr-muted);
        }}

        /* ── Decision Footer Panel ────────────────────────────────── */
        .rr-decision-header {{
            background: var(--rr-ink);
            color: #F7F6F2;
            padding: 0.62rem 0.95rem;
            border-radius: 2px 2px 0 0;
            font-family: var(--rr-mono) !important;
            font-size: 0.74rem;
            font-weight: 700;
            letter-spacing: 0.08em;
            text-transform: uppercase;
            margin-top: 0.75rem;
        }}

        /* ── Streamlit Widget Overrides (Restrained & Stable) ─────── */
        [data-testid="stMetric"] {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
            padding: 0.65rem 0.82rem;
        }}
        [data-testid="stMetricLabel"] p {{
            font-family: var(--rr-mono) !important;
            font-size: 0.67rem !important;
            font-weight: 600 !important;
            letter-spacing: 0.08em !important;
            text-transform: uppercase !important;
            color: var(--rr-muted) !important;
        }}
        [data-testid="stMetricValue"] {{
            font-family: var(--rr-mono) !important;
            font-size: 1.38rem !important;
            font-weight: 700 !important;
            color: var(--rr-ink) !important;
            font-variant-numeric: tabular-nums !important;
        }}

        /* Editorial Tabs */
        [data-baseweb="tab-list"] {{
            gap: 0.35rem !important;
            border-bottom: 1px solid var(--rr-hairline-strong) !important;
            padding-bottom: 0 !important;
        }}
        [data-baseweb="tab"] {{
            background: transparent !important;
            border: none !important;
            border-bottom: 2px solid transparent !important;
            border-radius: 0 !important;
            padding: 0.5rem 0.85rem !important;
            font-family: var(--rr-mono) !important;
            font-size: 0.74rem !important;
            font-weight: 600 !important;
            letter-spacing: 0.04em !important;
            text-transform: uppercase !important;
            color: var(--rr-muted) !important;
            transition: color 120ms var(--rr-ease), border-color 120ms var(--rr-ease);
        }}
        [data-baseweb="tab"]:hover {{
            color: var(--rr-ink) !important;
        }}
        [aria-selected="true"][data-baseweb="tab"] {{
            color: var(--rr-ink) !important;
            border-bottom-color: var(--rr-ink) !important;
            background: var(--rr-paper) !important;
        }}
        [data-baseweb="tab-highlight"] {{
            background-color: var(--rr-ink) !important;
        }}

        /* Forms & Expanders */
        [data-testid="stForm"] {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
            padding: 0.95rem 1.05rem;
        }}
        [data-testid="stExpander"] {{
            background: var(--rr-paper);
            border: 1px solid var(--rr-hairline) !important;
            border-radius: 2px !important;
        }}
        [data-testid="stExpander"] summary {{
            font-family: var(--rr-sans) !important;
            font-weight: 600 !important;
            font-size: 0.84rem !important;
            color: var(--rr-ink) !important;
        }}

        /* Dataframes & Inputs */
        [data-testid="stDataFrame"] {{
            border: 1px solid var(--rr-hairline);
            border-radius: 2px;
            background: var(--rr-paper);
        }}
        .stTextInput input, .stTextArea textarea, .stNumberInput input {{
            background: var(--rr-paper) !important;
            border: 1px solid var(--rr-hairline-strong) !important;
            border-radius: 2px !important;
            color: var(--rr-ink) !important;
            font-family: var(--rr-sans) !important;
        }}
        [data-baseweb="select"] > div {{
            background: var(--rr-paper) !important;
            border-color: var(--rr-hairline-strong) !important;
            border-radius: 2px !important;
        }}

        /* Active nav-pill highlight inside the workspace dock */
        .rr-nav-active {{
            border-bottom: 2.5px solid var(--rr-ink);
            margin-top: -0.35rem;
            height: 2px;
        }}

        /* ── Responsive Breakpoints ───────────────────────────────── */
        @media (max-width: 1180px) {{
            .block-container {{
                padding: 0.8rem 1.15rem 2.5rem 1.15rem !important;
            }}
            .rr-hero-value {{
                font-size: 2.4rem;
            }}
            .rr-ledger-row {{
                grid-template-columns: 44px 104px 124px 86px minmax(150px, 1fr) 110px 140px;
                font-size: 0.78rem;
            }}
        }}
        @media (max-width: 900px) {{
            .rr-pipeline {{
                grid-template-columns: 1fr;
            }}
            .rr-pipe-arrow {{
                transform: rotate(90deg);
                padding: 0.15rem 0;
            }}
            .rr-feed-row {{
                grid-template-columns: 1fr 1fr;
            }}
            .rr-title {{
                font-size: 1.45rem;
            }}
        }}

        /* ── Reduced Motion ───────────────────────────────────────── */
        @media (prefers-reduced-motion: reduce) {{
            *, *::before, *::after {{
                animation-duration: 0.01ms !important;
                animation-iteration-count: 1 !important;
                transition-duration: 0.01ms !important;
            }}
        }}
        </style>
        """,
        unsafe_allow_html=True,
    )


def apply_plotly_theme(
    fig: go.Figure,
    *,
    title: str | None = None,
    height: int = 300,
    xaxis_title: str | None = None,
    yaxis_title: str | None = None,
    show_legend: bool = True,
) -> go.Figure:
    """Apply consistent Forensic Editorial styling to any Plotly figure."""
    layout_kwargs: dict[str, Any] = {
        "height": height,
        "paper_bgcolor": PAPER,
        "plot_bgcolor": PAPER,
        "font": {"family": FONT_SANS, "color": INK, "size": 12},
        "margin": {"l": 14, "r": 14, "t": 44 if title else 20, "b": 14},
        "showlegend": show_legend,
        "legend": {
            "font": {"family": FONT_MONO, "size": 10.5, "color": INK_MUTED},
            "bgcolor": "rgba(255,255,255,0)",
            "orientation": "h",
            "yanchor": "bottom",
            "y": 1.02,
            "xanchor": "right",
            "x": 1,
        },
        "hoverlabel": {
            "bgcolor": INK,
            "font": {"family": FONT_MONO, "color": CANVAS, "size": 11},
            "bordercolor": INK,
        },
        "xaxis": {
            "gridcolor": HAIRLINE,
            "linecolor": HAIRLINE_STRONG,
            "tickfont": {"family": FONT_MONO, "size": 10.5, "color": INK_MUTED},
            "title_font": {"family": FONT_MONO, "size": 10.5, "color": INK_MUTED},
            "zeroline": False,
        },
        "yaxis": {
            "gridcolor": HAIRLINE,
            "linecolor": HAIRLINE_STRONG,
            "tickfont": {"family": FONT_MONO, "size": 10.5, "color": INK_MUTED},
            "title_font": {"family": FONT_MONO, "size": 10.5, "color": INK_MUTED},
            "zeroline": False,
        },
    }
    if title is not None:
        layout_kwargs["title"] = {
            "text": title,
            "font": {"family": FONT_SANS, "size": 13, "color": INK, "weight": 700},
            "x": 0.0,
            "xanchor": "left",
        }
    if xaxis_title is not None:
        layout_kwargs["xaxis"]["title"] = xaxis_title
    if yaxis_title is not None:
        layout_kwargs["yaxis"]["title"] = yaxis_title
    fig.update_layout(**layout_kwargs)
    return fig


def temporal_rail_html(
    as_of: str | None,
    *,
    window_label: str = "SEP 01 – OCT 31, 2026",
    api_ok: bool = True,
    customer_count: int | None = None,
    role_label: str | None = None,
    show_excluded_tag: bool = True,
) -> str:
    dot_color = "#4ADE80" if api_ok else CRITICAL
    api_txt = f"API LIVE · {customer_count} ACCTS" if (api_ok and customer_count is not None) else ("API LIVE" if api_ok else "API OFFLINE")
    cutoff_txt = _esc((as_of or "LATEST CUTOFF").replace("T", " ").replace("Z", " UTC"))
    excluded_html = (
        '<span class="rr-tr-chip rr-tr-excluded">EXCLUDED · POST-CUTOFF</span>'
        if show_excluded_tag and as_of
        else ""
    )
    role_html = f'<span class="rr-tr-chip">{_esc(role_label)}</span>' if role_label else ""
    return (
        f'<div class="rr-temporal-rail">'
        f'  <div class="rr-tr-group">'
        f'    <span><span class="rr-tr-dot" style="background:{dot_color};"></span>{_esc(api_txt)}</span>'
        f'    <span class="rr-tr-chip">WINDOW · {_esc(window_label)}</span>'
        f'    <span class="rr-tr-chip">AS OF · {cutoff_txt}</span>'
        f'    {excluded_html}'
        f'  </div>'
        f'  <div class="rr-tr-group">{role_html}</div>'
        f'</div>'
    )


def page_header(title: str, subtitle: str, kicker: str | None = None, meta: str | None = None) -> None:
    kicker_html = f'<div class="rr-kicker">{_esc(kicker)}</div>' if kicker else ""
    meta_html = f'<div class="rr-header-meta">{_esc(meta)}</div>' if meta else ""
    st.markdown(
        f'<div class="rr-header">'
        f'  <div>{kicker_html}<div class="rr-title">{_esc(title)}</div>'
        f'  <div class="rr-subtitle">{_esc(subtitle)}</div></div>'
        f'  {meta_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def section_heading(title: str, meta: str = "") -> None:
    meta_html = f'<span class="rr-section-meta">{_esc(meta)}</span>' if meta else ""
    st.markdown(
        f'<div class="rr-section-head">'
        f'  <span class="rr-section-title">{_esc(title)}</span>'
        f'  {meta_html}'
        f'</div>',
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str | int, meta: str = "", accent: str = INK) -> None:
    st.markdown(
        f'<div class="rr-card" style="border-top-color:{_esc(accent)};">'
        f'  <div class="rr-kpi-label">{_esc(label)}</div>'
        f'  <div class="rr-kpi-value" style="color:{_esc(accent)};">{_esc(value)}</div>'
        f'  <div class="rr-kpi-meta">{_esc(meta)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def hero_metric(label: str, value: str | int, meta: str = "", accent: str = INK, compact: bool = False) -> None:
    cls = "rr-hero-value sm" if compact else "rr-hero-value"
    st.markdown(
        f'<div class="rr-hero" style="border-top-color:{_esc(accent)};">'
        f'  <div class="rr-kpi-label">{_esc(label)}</div>'
        f'  <div class="{cls}" style="color:{_esc(accent)};">{_esc(value)}</div>'
        f'  <div class="rr-kpi-meta">{_esc(meta)}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )


def badge_html(category: str) -> str:
    cat = (category or "low").lower()
    fg = CATEGORY_COLORS.get(cat, INK_MUTED)
    bg = CATEGORY_BG.get(cat, SURFACE_SUBTLE)
    return (
        f'<span class="rr-badge" style="color:{fg};background:{bg};border-color:{fg};">'
        f'<span style="width:6px;height:6px;border-radius:1px;background:{fg};display:inline-block;"></span>'
        f'{_esc(cat)}</span>'
    )


def score_gauge_html(score: float | int, category: str) -> str:
    cat = (category or "low").lower()
    color = CATEGORY_COLORS.get(cat, INK)
    pct = max(0.0, min(100.0, float(score)))
    return (
        f'<span class="rr-gauge-wrap" style="color:{INK};">'
        f'  <span class="rr-gauge-track"><span class="rr-gauge-fill" style="display:block;width:{pct:.0f}%;background:{color};"></span></span>'
        f'  <span>{pct:.0f}<span style="color:{INK_MUTED};font-weight:400;"> / 100</span></span>'
        f'</span>'
    )


def proportional_bar_html(distribution: dict[str, int], title: str = "Population Risk Stratification") -> str:
    order = [
        ("critical", "Critical", CRITICAL),
        ("high", "High", HIGH),
        ("medium", "Medium", MEDIUM),
        ("low", "Low", LOW),
        ("unassessed", "Unassessed", UNASSESSED),
    ]
    total = max(1, sum(int(distribution.get(k, 0)) for k, _, _ in order))
    raw_total = sum(int(distribution.get(k, 0)) for k, _, _ in order)
    segs = []
    legend = []
    for key, label, color in order:
        cnt = int(distribution.get(key, 0))
        pct = (cnt / total) * 100.0
        if cnt > 0:
            segs.append(
                f'<div class="rr-prop-seg" style="width:{pct:.3f}%;background:{color};" '
                f'title="{_esc(label)}: {cnt} ({pct:.1f}%)"></div>'
            )
        legend.append(
            f'<span class="rr-prop-item">'
            f'  <span class="rr-prop-swatch" style="background:{color};"></span>'
            f'  <span>{_esc(label.upper())}</span>'
            f'  <span style="font-weight:700;">{cnt}</span>'
            f'  <span style="color:{INK_MUTED};">({pct:.1f}%)</span>'
            f'</span>'
        )
    return (
        f'<div class="rr-prop-wrap">'
        f'  <div style="display:flex;justify-content:space-between;align-items:baseline;">'
        f'    <span class="rr-kpi-label" style="margin:0;">{_esc(title)}</span>'
        f'    <span class="rr-mono" style="font-size:0.72rem;color:{INK_MUTED};">N = {raw_total}</span>'
        f'  </div>'
        f'  <div class="rr-prop-bar">{"".join(segs)}</div>'
        f'  <div class="rr-prop-legend">{"".join(legend)}</div>'
        f'</div>'
    )


def pipeline_html(stages: Sequence[dict[str, str]]) -> str:
    parts = []
    for idx, s in enumerate(stages):
        accent = _esc(s.get("accent", INK))
        parts.append(
            f'<div class="rr-pipe-stage" style="border-top-color:{accent};">'
            f'  <div class="rr-kpi-label">{_esc(s["label"])}</div>'
            f'  <div class="rr-kpi-value" style="color:{accent};font-size:1.55rem;">{_esc(s["value"])}</div>'
            f'  <div class="rr-kpi-meta">{_esc(s.get("meta", ""))}</div>'
            f'</div>'
        )
        if idx < len(stages) - 1:
            parts.append('<div class="rr-pipe-arrow">→</div>')
    return f'<div class="rr-pipeline">{"".join(parts)}</div>'


def activity_feed_html(events: Sequence[dict[str, Any]]) -> str:
    rows = []
    for ev in events[:12]:
        ts = _esc(str(ev.get("created_at", "")).replace("T", " ").replace("Z", "Z"))
        actor = _esc(ev.get("actor", "—"))
        action = _esc(ev.get("action", "—"))
        ent = _esc(ev.get("entity_id") or "")
        status = str(ev.get("status", "")).lower()
        st_color = LOW if status in ("success", "ok", "completed") else (CRITICAL if status in ("denied", "failed", "error") else INK_MUTED)
        ent_html = (
            f' <span class="rr-mono" style="color:{INK_MUTED};font-size:0.71rem;">· {ent}</span>'
            if ent
            else ""
        )
        rows.append(
            f'<div class="rr-feed-row">'
            f'  <span class="rr-mono" style="color:{INK_MUTED};font-size:0.7rem;">{ts}</span>'
            f'  <span class="rr-mono" style="color:{INK};font-weight:600;font-size:0.72rem;">{actor}</span>'
            f'  <span><span class="rr-mono" style="font-size:0.74rem;font-weight:600;">{action}</span>{ent_html}</span>'
            f'  <span class="rr-mono" style="color:{st_color};font-size:0.68rem;font-weight:700;text-transform:uppercase;text-align:right;">{_esc(status or "—")}</span>'
            f'</div>'
        )
    return f'<div class="rr-feed">{"".join(rows)}</div>'
