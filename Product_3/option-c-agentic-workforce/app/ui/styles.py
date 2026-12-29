"""Restrained enterprise SaaS styling for the WorkFlowGuard Streamlit dashboard."""

ENTERPRISE_CSS = """
<style>
  /* Clean canvas and typography hierarchy */
  .stApp {
    background-color: #F8FAFC;
    color: #0F172A;
  }

  .block-container {
    padding-top: 1.5rem;
    padding-bottom: 2.5rem;
    max-width: 1360px;
  }

  /* Sidebar styling */
  [data-testid="stSidebar"] {
    background-color: #FFFFFF;
    border-right: 1px solid #E2E8F0;
  }

  [data-testid="stSidebar"] .block-container {
    padding-top: 1.25rem;
  }

  .wfg-brand {
    font-size: 1.15rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #0F172A;
    margin: 0;
  }

  .wfg-brand-sub {
    font-size: 0.72rem;
    font-weight: 500;
    color: #64748B;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    margin: 0.1rem 0 0.75rem 0;
  }

  /* Page header */
  .wfg-page-title {
    font-size: 1.45rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: #0F172A;
    margin: 0 0 0.15rem 0;
    line-height: 1.25;
  }

  .wfg-page-subtitle {
    font-size: 0.875rem;
    color: #475569;
    margin: 0 0 1rem 0;
  }

  /* KPI cards */
  .wfg-kpi-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.5rem;
  }

  .wfg-kpi-label {
    font-size: 0.72rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: #64748B;
    margin-bottom: 0.25rem;
  }

  .wfg-kpi-value {
    font-size: 1.4rem;
    font-weight: 700;
    color: #0F172A;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
  }

  .wfg-kpi-help {
    font-size: 0.72rem;
    color: #64748B;
    margin-top: 0.2rem;
  }

  /* Status badges */
  .wfg-badge {
    display: inline-block;
    padding: 0.18rem 0.55rem;
    border-radius: 9999px;
    font-size: 0.72rem;
    font-weight: 600;
    line-height: 1.3;
    white-space: nowrap;
  }

  /* Notice & disclaimer bars */
  .wfg-notice {
    background: #EFF6FF;
    border: 1px solid #BFDBFE;
    border-left: 3px solid #1D4ED8;
    border-radius: 6px;
    padding: 0.55rem 0.85rem;
    font-size: 0.78rem;
    color: #1E3A8A;
    margin: 0.4rem 0 0.85rem 0;
  }

  .wfg-sim-bar {
    background: #FFFBEB;
    border: 1px solid #FDE68A;
    border-left: 3px solid #D97706;
    border-radius: 6px;
    padding: 0.55rem 0.85rem;
    font-size: 0.78rem;
    color: #92400E;
    margin: 0.4rem 0 0.85rem 0;
  }

  .wfg-identity-card {
    background: #F8FAFC;
    border: 1px solid #E2E8F0;
    border-radius: 6px;
    padding: 0.6rem 0.75rem;
    margin-top: 0.4rem;
    font-size: 0.78rem;
    color: #334155;
  }

  .wfg-section-label {
    font-size: 0.82rem;
    font-weight: 600;
    color: #0F172A;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    border-bottom: 1px solid #E2E8F0;
    padding-bottom: 0.3rem;
    margin: 1rem 0 0.65rem 0;
  }

  .wfg-detail-card {
    background: #FFFFFF;
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    padding: 0.9rem 1.05rem;
    margin-bottom: 0.75rem;
  }

  .wfg-mono {
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    font-size: 0.8rem;
  }

  /* Compact buttons */
  .stButton > button {
    border-radius: 6px;
    font-weight: 600;
    font-size: 0.82rem;
  }

  /* Clean dataframes */
  [data-testid="stDataFrame"] {
    border: 1px solid #E2E8F0;
    border-radius: 8px;
    background: #FFFFFF;
  }
</style>
"""
