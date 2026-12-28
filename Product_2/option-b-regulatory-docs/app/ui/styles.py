"""Restrained enterprise compliance CSS theme for RegIntel."""

from __future__ import annotations

ENTERPRISE_CSS = """
<style>
/* App shell & typography */
.stApp {
    background-color: #F6F7F9;
    color: #0F172A;
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
}

/* Compact top workspace padding (clears Streamlit top header cleanly) */
.block-container {
    padding-top: 3.2rem !important;
    padding-bottom: 2.2rem !important;
    max-width: 1320px !important;
}

/* Deep navy / charcoal navigation rail */
section[data-testid="stSidebar"] {
    background-color: #0F172A !important;
    border-right: 1px solid #1E293B;
}
section[data-testid="stSidebar"] * {
    color: #E2E8F0;
}
section[data-testid="stSidebar"] hr {
    border-color: #1E293B !important;
    margin: 0.75rem 0 !important;
}
section[data-testid="stSidebar"] .stSelectbox div[data-baseweb="select"] > div {
    background-color: #1E293B !important;
    border-color: #334155 !important;
    color: #F8FAFC !important;
}
section[data-testid="stSidebar"] .stRadio label {
    padding: 0.35rem 0.5rem;
    border-radius: 4px;
    font-size: 0.90rem;
    transition: background-color 0.12s ease;
}
section[data-testid="stSidebar"] .stRadio label:hover {
    background-color: #1E293B;
}
section[data-testid="stSidebar"] code {
    background-color: #1E293B !important;
    color: #93C5FD !important;
    border: 1px solid #334155;
    padding: 0.1rem 0.32rem;
    border-radius: 3px;
}
section[data-testid="stSidebar"] .stButton > button {
    background-color: #1E293B;
    border: 1px solid #334155;
    color: #F8FAFC;
    border-radius: 4px;
    font-size: 0.85rem;
}

/* Brand mark */
.ri-brand {
    padding: 0.25rem 0 0.75rem 0;
    border-bottom: 1px solid #1E293B;
    margin-bottom: 0.75rem;
}
.ri-brand-title {
    font-size: 1.25rem;
    font-weight: 700;
    letter-spacing: 0.04em;
    color: #FFFFFF !important;
    line-height: 1.2;
}
.ri-brand-sub {
    font-size: 0.72rem;
    color: #94A3B8 !important;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    margin-top: 2px;
}

/* Page header bar */
.ri-header {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-left: 4px solid #0F4C81;
    border-radius: 4px;
    padding: 0.9rem 1.25rem;
    margin-bottom: 1rem;
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
}
.ri-header-title {
    font-size: 1.35rem;
    font-weight: 700;
    color: #0F172A;
    margin: 0;
}
.ri-header-subtitle {
    font-size: 0.84rem;
    color: #475569;
    margin: 0.15rem 0 0 0;
}
.ri-header-meta {
    text-align: right;
    font-size: 0.78rem;
    color: #334155;
    white-space: nowrap;
}

/* Subtle assessment notice banner */
.ri-notice {
    background: #F1F5F9;
    border: 1px solid #CBD5E1;
    border-radius: 4px;
    padding: 0.45rem 0.8rem;
    font-size: 0.78rem;
    color: #334155;
    margin-bottom: 1rem;
}

/* KPI tiles */
.ri-kpi {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    padding: 0.8rem 0.95rem;
    height: 100%;
}
.ri-kpi-label {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #64748B;
}
.ri-kpi-value {
    font-size: 1.55rem;
    font-weight: 700;
    color: #0F172A;
    margin-top: 0.15rem;
    line-height: 1.15;
}
.ri-kpi-sub {
    font-size: 0.74rem;
    color: #64748B;
    margin-top: 0.2rem;
}

/* Panels & cards */
.ri-panel {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    padding: 1rem 1.15rem;
    margin-bottom: 0.85rem;
}
.ri-panel-title {
    font-size: 0.80rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #334155;
    border-bottom: 1px solid #E2E8F0;
    padding-bottom: 0.40rem;
    margin-bottom: 0.65rem;
}
.ri-section-heading {
    font-size: 0.78rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #334155;
    border-bottom: 2px solid #CBD5E1;
    padding: 0.55rem 0 0.32rem 0;
    margin: 0.65rem 0 0.65rem 0;
}

/* Source text & exact quotes */
.ri-source-box {
    background: #FAFBFC;
    border: 1px solid #CBD5E1;
    border-left: 3px solid #0F4C81;
    border-radius: 3px;
    padding: 0.75rem 0.95rem;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 0.84rem;
    line-height: 1.5;
    color: #0F172A;
    white-space: pre-wrap;
    word-break: break-word;
}

/* Answer boxes */
.ri-answer-ok {
    background: #FFFFFF;
    border: 1px solid #CBD5E1;
    border-left: 4px solid #0F766E;
    border-radius: 4px;
    padding: 1rem 1.15rem;
    margin: 0.65rem 0 0.85rem 0;
}
.ri-answer-insufficient {
    background: #FFFBEB;
    border: 1px solid #FCD34D;
    border-left: 4px solid #B45309;
    border-radius: 4px;
    padding: 1rem 1.15rem;
    margin: 0.65rem 0 0.85rem 0;
}

/* Citation card */
.ri-citation {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    padding: 0.75rem 0.95rem;
    margin-bottom: 0.55rem;
}
.ri-citation-meta {
    font-size: 0.78rem;
    color: #475569;
    margin-bottom: 0.35rem;
    display: flex;
    justify-content: space-between;
    gap: 0.5rem;
}
.ri-citation-quote {
    font-size: 0.86rem;
    color: #0F172A;
    border-left: 3px solid #0F4C81;
    padding: 0.25rem 0 0.25rem 0.7rem;
    margin: 0.25rem 0;
    background: #F8FAFC;
}

/* Status pills */
.ri-badge {
    display: inline-block;
    padding: 0.14rem 0.48rem;
    border-radius: 3px;
    font-size: 0.70rem;
    font-weight: 600;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    border: 1px solid transparent;
    white-space: nowrap;
}
.ri-badge-public { background: #ECFDF5; color: #065F46; border-color: #A7F3D0; }
.ri-badge-internal { background: #EFF6FF; color: #1E40AF; border-color: #BFDBFE; }
.ri-badge-restricted { background: #FEF2F2; color: #991B1B; border-color: #FECACA; }
.ri-badge-req { background: #F1F5F9; color: #0F172A; border-color: #CBD5E1; }
.ri-badge-pro { background: #FEF2F2; color: #7F1D1D; border-color: #FECACA; }
.ri-badge-approved { background: #ECFDF5; color: #065F46; border-color: #A7F3D0; }
.ri-badge-rejected { background: #FEF2F2; color: #991B1B; border-color: #FECACA; }
.ri-badge-pending { background: #F1F5F9; color: #334155; border-color: #CBD5E1; }
.ri-badge-clarify { background: #FFFBEB; color: #92400E; border-color: #FDE68A; }
.ri-badge-high { background: #ECFDF5; color: #065F46; border-color: #A7F3D0; }
.ri-badge-medium { background: #EFF6FF; color: #1E40AF; border-color: #BFDBFE; }
.ri-badge-low { background: #FFFBEB; color: #92400E; border-color: #FDE68A; }
.ri-badge-neutral { background: #F8FAFC; color: #475569; border-color: #E2E8F0; }

/* Primary workspace buttons */
.stButton > button[kind="primary"] {
    background-color: #0F4C81;
    border-color: #0F4C81;
    border-radius: 4px;
    font-weight: 600;
}
.stButton > button {
    border-radius: 4px;
}

/* Compact dataframe container */
div[data-testid="stDataFrame"] {
    border: 1px solid #E2E8F0;
    border-radius: 4px;
    background: #FFFFFF;
}

/* Sidebar scope box */
.ri-scope-box {
    background: #1E293B;
    border: 1px solid #334155;
    border-radius: 4px;
    padding: 0.6rem 0.7rem;
    font-size: 0.76rem;
    margin-top: 0.45rem;
}
.ri-health-ok { color: #34D399 !important; font-weight: 600; }
.ri-health-err { color: #F87171 !important; font-weight: 600; }
</style>
"""
