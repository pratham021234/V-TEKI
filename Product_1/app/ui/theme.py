"""Executive financial-operations styling and shared UI helpers for RiskRadar."""

from __future__ import annotations

import streamlit as st


CATEGORY_COLORS = {
    "critical": "#B91C1C",
    "high": "#D97706",
    "medium": "#2563EB",
    "low": "#059669",
}

CATEGORY_BG = {
    "critical": "#FEE2E2",
    "high": "#FEF3C7",
    "medium": "#DBEAFE",
    "low": "#D1FAE5",
}


def inject_theme() -> None:
    st.markdown(
        """
        <style>
        /* Clean executive slate palette */
        .stApp {
            background-color: #F6F8FB;
            color: #0F172A;
        }
        [data-testid="stSidebar"] {
            background-color: #0F172A;
            color: #E2E8F0;
        }
        [data-testid="stSidebar"] * {
            color: #E2E8F0;
        }
        [data-testid="stSidebar"] input {
            color: #0F172A !important;
            background-color: #FFFFFF !important;
        }
        [data-testid="stSidebar"] [data-baseweb="select"] div {
            color: #0F172A !important;
        }
        [data-testid="stSidebar"] .stButton button {
            background-color: #1E293B;
            color: #F8FAFC;
            border: 1px solid #334155;
            border-radius: 6px;
        }
        [data-testid="stSidebar"] .stButton button:hover {
            background-color: #334155;
            border-color: #60A5FA;
        }
        .rr-header {
            padding: 0.4rem 0 0.8rem 0;
            border-bottom: 1px solid #E2E8F0;
            margin-bottom: 1.1rem;
        }
        .rr-title {
            font-size: 1.75rem;
            font-weight: 700;
            letter-spacing: -0.02em;
            color: #0F172A;
            margin: 0;
        }
        .rr-subtitle {
            font-size: 0.92rem;
            color: #475569;
            margin-top: 0.2rem;
        }
        .rr-card {
            background: #FFFFFF;
            border: 1px solid #E2E8F0;
            border-radius: 10px;
            padding: 1rem 1.15rem;
            box-shadow: 0 1px 2px rgba(15, 23, 42, 0.04);
            margin-bottom: 0.8rem;
        }
        .rr-kpi-label {
            font-size: 0.78rem;
            font-weight: 600;
            text-transform: uppercase;
            letter-spacing: 0.04em;
            color: #64748B;
            margin-bottom: 0.25rem;
        }
        .rr-kpi-value {
            font-size: 1.85rem;
            font-weight: 700;
            color: #0F172A;
            line-height: 1.1;
        }
        .rr-kpi-meta {
            font-size: 0.78rem;
            color: #64748B;
            margin-top: 0.25rem;
        }
        .rr-badge {
            display: inline-block;
            padding: 0.18rem 0.58rem;
            border-radius: 999px;
            font-size: 0.75rem;
            font-weight: 700;
            letter-spacing: 0.02em;
            text-transform: uppercase;
        }
        .rr-disclaimer {
            background: #F1F5F9;
            border-left: 3px solid #3B82F6;
            padding: 0.65rem 0.9rem;
            border-radius: 4px;
            font-size: 0.83rem;
            color: #334155;
            margin: 0.6rem 0;
        }
        .rr-warn {
            background: #FFFBEB;
            border-left: 3px solid #D97706;
            padding: 0.65rem 0.9rem;
            border-radius: 4px;
            font-size: 0.83rem;
            color: #78350F;
            margin: 0.6rem 0;
        }
        .block-container {
            padding-top: 1.5rem;
            padding-bottom: 2rem;
            max-width: 1380px;
        }
        </style>
        """,
        unsafe_allow_html=True,
    )


def page_header(title: str, subtitle: str) -> None:
    st.markdown(
        f'<div class="rr-header"><div class="rr-title">{title}</div>'
        f'<div class="rr-subtitle">{subtitle}</div></div>',
        unsafe_allow_html=True,
    )


def kpi_card(label: str, value: str | int, meta: str = "", accent: str = "#0F172A") -> None:
    st.markdown(
        f'<div class="rr-card">'
        f'<div class="rr-kpi-label">{label}</div>'
        f'<div class="rr-kpi-value" style="color:{accent};">{value}</div>'
        f'<div class="rr-kpi-meta">{meta}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def badge_html(category: str) -> str:
    cat = (category or "low").lower()
    fg = CATEGORY_COLORS.get(cat, "#334155")
    bg = CATEGORY_BG.get(cat, "#E2E8F0")
    return f'<span class="rr-badge" style="color:{fg};background:{bg};">{cat}</span>'
