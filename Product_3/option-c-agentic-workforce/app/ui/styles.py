"""Tactile Switchboard — Industrial Operations Design System for WorkFlowGuard.

Inspired by Dieter Rams industrial design and Teenage Engineering hardware consoles:
matte warm-aluminum canvas, hairline 1px structural borders, monospace telemetry,
dashed-indigo untrusted extraction frames, solid-graphite policy frames, and
physical keycard / floating control console navigation.
"""

SWITCHBOARD_CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&family=Inter:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&display=swap');

  :root {
    --wfg-canvas: #EFEFEA;
    --wfg-surface: #FAFAF8;
    --wfg-inset: #E7E6DF;
    --wfg-border: #D4D3CC;
    --wfg-border-strong: #A8A79F;
    --wfg-ink: #18181B;
    --wfg-ink-2: #6B6A65;
    --wfg-indigo: #4F46E5;
    --wfg-amber: #D97706;
    --wfg-emerald: #059669;
    --wfg-teal: #0D9488;
    --wfg-crimson: #DC2626;
    --wfg-ease: cubic-bezier(0.2, 0.8, 0.2, 1);
    --wfg-font-display: 'Space Grotesk', 'Inter', system-ui, sans-serif;
    --wfg-font-body: 'Inter', system-ui, -apple-system, sans-serif;
    --wfg-font-mono: 'IBM Plex Mono', ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  }

  /* ── Canvas & chrome suppression ───────────────────────────────────────── */
  .stApp {
    background-color: var(--wfg-canvas);
    background-image: radial-gradient(rgba(24, 24, 27, 0.035) 1px, transparent 0);
    background-size: 20px 20px;
    color: var(--wfg-ink);
    font-family: var(--wfg-font-body);
  }

  /* Keep the app completely free of the default left sidebar */
  [data-testid="stSidebar"],
  [data-testid="collapsedControl"],
  [data-testid="stSidebarCollapsedControl"] {
    display: none !important;
  }

  /* Subtle top Streamlit header clearance without blocking toolbar */
  header[data-testid="stHeader"] {
    background: transparent !important;
    height: 0.75rem !important;
    min-height: 0 !important;
    pointer-events: none;
  }
  [data-testid="stDecoration"] {
    display: none !important;
  }

  .block-container {
    padding-top: 1.05rem !important;
    padding-bottom: 6.75rem !important; /* clearance for floating bottom console */
    padding-left: 1.75rem !important;
    padding-right: 1.75rem !important;
    max-width: 1440px !important;
    animation: wfgFadeIn 180ms var(--wfg-ease);
  }

  @keyframes wfgFadeIn {
    from { opacity: 0; transform: translateY(3px); }
    to { opacity: 1; transform: translateY(0); }
  }

  /* Base typography — avoid overriding button label contrast */
  html, body, .stApp li {
    font-family: var(--wfg-font-body);
    color: var(--wfg-ink);
  }
  code, pre, .wfg-mono {
    font-family: var(--wfg-font-mono) !important;
    font-variant-numeric: tabular-nums;
  }

  /* ── Operator Keycard Rail (top structural bar) ────────────────────────── */
  .st-key-wfg_operator_rail {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-top: 3px solid var(--wfg-ink);
    border-radius: 3px;
    padding: 0.6rem 0.9rem !important;
    margin-bottom: 1.05rem;
    box-shadow: 0 1px 0 rgba(24, 24, 27, 0.04);
  }

  .wfg-rail-brand {
    display: flex;
    align-items: center;
    gap: 0.6rem;
    padding-top: 0.15rem;
  }
  .wfg-rail-mark {
    width: 24px;
    height: 24px;
    background: var(--wfg-ink);
    border-radius: 2px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
  }
  .wfg-rail-mark-pip {
    width: 8px;
    height: 8px;
    background: var(--wfg-amber);
    border-radius: 1px;
  }
  .wfg-rail-wordmark {
    font-family: var(--wfg-font-display);
    font-size: 1.08rem;
    font-weight: 700;
    letter-spacing: -0.025em;
    color: var(--wfg-ink);
    line-height: 1.05;
  }
  .wfg-rail-desc {
    font-family: var(--wfg-font-mono);
    font-size: 0.60rem;
    font-weight: 500;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    color: var(--wfg-ink-2);
    margin-top: 0.15rem;
  }

  .wfg-keycard-badge {
    display: flex;
    flex-direction: column;
    justify-content: center;
    background: var(--wfg-inset);
    border: 1px solid var(--wfg-border);
    border-left: 3px solid var(--wfg-ink);
    border-radius: 2px;
    padding: 0.34rem 0.6rem;
    font-family: var(--wfg-font-mono);
    font-size: 0.69rem;
    line-height: 1.3;
    color: var(--wfg-ink);
  }
  .wfg-keycard-badge strong {
    font-weight: 600;
  }
  .wfg-keycard-sub {
    font-size: 0.60rem;
    color: var(--wfg-ink-2);
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }

  .wfg-telemetry-box {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    justify-content: center;
    text-align: right;
    padding-top: 0.1rem;
  }
  .wfg-status-pill {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.18rem 0.5rem;
    border-radius: 2px;
    font-family: var(--wfg-font-mono);
    font-size: 0.65rem;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    border: 1px solid var(--wfg-border);
    background: var(--wfg-canvas);
    color: var(--wfg-ink);
  }
  .wfg-status-dot {
    width: 6px;
    height: 6px;
    border-radius: 1px;
    display: inline-block;
  }
  .wfg-telemetry-meta {
    font-family: var(--wfg-font-mono);
    font-size: 0.60rem;
    color: var(--wfg-ink-2);
    margin-top: 0.2rem;
    letter-spacing: 0.03em;
  }

  /* Compact selectbox inside Operator Keycard Rail */
  .st-key-wfg_operator_rail [data-testid="stSelectbox"] {
    margin-bottom: 0 !important;
  }
  .st-key-wfg_operator_rail [data-testid="stSelectbox"] label {
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.60rem !important;
    letter-spacing: 0.08em !important;
    text-transform: uppercase !important;
    color: var(--wfg-ink-2) !important;
    margin-bottom: 0.15rem !important;
    min-height: 0 !important;
  }
  .st-key-wfg_operator_rail [data-baseweb="select"] > div {
    background: var(--wfg-canvas) !important;
    border: 1px solid var(--wfg-border) !important;
    border-radius: 2px !important;
    min-height: 34px !important;
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.74rem !important;
  }

  /* ── Floating Bottom Control Console ───────────────────────────────────── */
  .st-key-wfg_console_dock {
    position: fixed !important;
    bottom: 14px !important;
    left: 50% !important;
    transform: translateX(-50%) !important;
    z-index: 999 !important;
    width: fit-content !important;
    max-width: calc(100vw - 24px) !important;
    background: #18181B !important;
    border: 1px solid #2E2E33 !important;
    border-radius: 4px !important;
    padding: 0.28rem 0.34rem !important;
    box-shadow: 0 10px 28px rgba(24, 24, 27, 0.26), 0 1px 0 rgba(255, 255, 255, 0.06) inset !important;
    gap: 0 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] {
    margin: 0 !important;
    padding: 0 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] > label,
  .st-key-wfg_console_dock [data-testid="stWidgetLabel"] {
    display: none !important;
    height: 0 !important;
    margin: 0 !important;
    padding: 0 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] > div[role="radiogroup"] {
    display: flex !important;
    flex-direction: row !important;
    flex-wrap: nowrap !important;
    align-items: center !important;
    gap: 0.22rem !important;
    overflow-x: auto !important;
    padding: 0 !important;
    margin: 0 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label {
    display: inline-flex !important;
    align-items: center !important;
    justify-content: center !important;
    background: transparent !important;
    border: 1px solid transparent !important;
    border-radius: 2px !important;
    padding: 0.38rem 0.86rem !important;
    margin: 0 !important;
    cursor: pointer !important;
    white-space: nowrap !important;
    min-height: 0 !important;
    transition: background-color 110ms var(--wfg-ease), border-color 110ms var(--wfg-ease), color 110ms var(--wfg-ease) !important;
  }
  /* Hide the native circular radio indicator completely */
  .st-key-wfg_console_dock [data-testid="stRadio"] label > div:first-child {
    display: none !important;
    width: 0 !important;
    height: 0 !important;
    margin: 0 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label input[type="radio"] {
    position: absolute !important;
    opacity: 0 !important;
    pointer-events: none !important;
    width: 0 !important;
    height: 0 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label p,
  .st-key-wfg_console_dock [data-testid="stRadio"] label span {
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.72rem !important;
    font-weight: 500 !important;
    letter-spacing: 0.06em !important;
    text-transform: uppercase !important;
    color: #A1A1AA !important;
    margin: 0 !important;
    line-height: 1.2 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label:hover {
    background: #27272A !important;
    border-color: #3F3F46 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label:hover p,
  .st-key-wfg_console_dock [data-testid="stRadio"] label:hover span {
    color: #FAFAF8 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label:has(input:checked) {
    background: #FAFAF8 !important;
    border-color: #FAFAF8 !important;
    box-shadow: inset 0 -2px 0 #D97706 !important;
  }
  .st-key-wfg_console_dock [data-testid="stRadio"] label:has(input:checked) p,
  .st-key-wfg_console_dock [data-testid="stRadio"] label:has(input:checked) span {
    color: #18181B !important;
    font-weight: 600 !important;
  }

  /* ── Page headers & eyebrows ───────────────────────────────────────────── */
  .wfg-header-wrap {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    border-bottom: 1px solid var(--wfg-border);
    padding-bottom: 0.7rem;
    margin-bottom: 0.9rem;
    gap: 1rem;
    flex-wrap: wrap;
  }
  .wfg-eyebrow {
    font-family: var(--wfg-font-mono);
    font-size: 0.65rem;
    font-weight: 600;
    letter-spacing: 0.11em;
    text-transform: uppercase;
    color: var(--wfg-ink-2);
    margin-bottom: 0.2rem;
  }
  .wfg-page-title {
    font-family: var(--wfg-font-display);
    font-size: 1.72rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    color: var(--wfg-ink);
    margin: 0;
    line-height: 1.12;
  }
  .wfg-page-subtitle {
    font-size: 0.86rem;
    color: var(--wfg-ink-2);
    margin: 0.25rem 0 0 0;
  }
  .wfg-freshness {
    font-family: var(--wfg-font-mono);
    font-size: 0.66rem;
    color: var(--wfg-ink-2);
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.25rem 0.55rem;
    white-space: nowrap;
  }

  /* ── Section headers ───────────────────────────────────────────────────── */
  .wfg-section-label {
    display: flex;
    align-items: center;
    justify-content: space-between;
    font-family: var(--wfg-font-mono);
    font-size: 0.68rem;
    font-weight: 600;
    color: var(--wfg-ink);
    text-transform: uppercase;
    letter-spacing: 0.09em;
    border-bottom: 1px solid var(--wfg-border);
    padding-bottom: 0.28rem;
    margin: 1.1rem 0 0.65rem 0;
  }
  .wfg-section-tag {
    font-size: 0.60rem;
    color: var(--wfg-ink-2);
    font-weight: 500;
    letter-spacing: 0.06em;
  }

  /* ── Notice / simulation placards ──────────────────────────────────────── */
  .wfg-sim-bar {
    background: #FFFBEB;
    border: 1px solid #E5C17B;
    border-left: 3px solid var(--wfg-amber);
    border-radius: 2px;
    padding: 0.48rem 0.8rem;
    font-size: 0.76rem;
    color: #78350F;
    margin: 0.25rem 0 0.85rem 0;
  }
  .wfg-sim-bar strong {
    font-family: var(--wfg-font-mono);
    font-size: 0.68rem;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    margin-right: 0.35rem;
  }

  .wfg-dev-strip {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    background: var(--wfg-inset);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.22rem 0.55rem;
    font-family: var(--wfg-font-mono);
    font-size: 0.62rem;
    color: var(--wfg-ink-2);
    letter-spacing: 0.04em;
    margin-bottom: 0.6rem;
  }

  /* ── Pipeline Telemetry Strip (View 01) ────────────────────────────────── */
  .wfg-pipeline {
    display: grid;
    grid-template-columns: repeat(9, minmax(0, 1fr));
    gap: 0.4rem;
    margin: 0.2rem 0 0.9rem 0;
  }
  .wfg-pipe-node {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-top: 3px solid var(--wfg-node-color, #18181B);
    border-radius: 2px;
    padding: 0.55rem 0.5rem 0.5rem 0.55rem;
    position: relative;
    transition: border-color 140ms var(--wfg-ease), background-color 140ms var(--wfg-ease);
  }
  .wfg-pipe-node:hover {
    border-color: var(--wfg-ink);
    border-top-color: var(--wfg-node-color, #18181B);
    background: #FFFFFF;
  }
  .wfg-pipe-code {
    font-family: var(--wfg-font-mono);
    font-size: 0.58rem;
    font-weight: 600;
    letter-spacing: 0.04em;
    color: var(--wfg-ink-2);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .wfg-pipe-count {
    font-family: var(--wfg-font-mono);
    font-size: 1.45rem;
    font-weight: 600;
    color: var(--wfg-ink);
    line-height: 1.15;
    margin-top: 0.2rem;
    font-variant-numeric: tabular-nums;
  }
  .wfg-pipe-bar {
    height: 2px;
    background: var(--wfg-inset);
    margin-top: 0.35rem;
    overflow: hidden;
  }
  .wfg-pipe-bar > span {
    display: block;
    height: 100%;
    background: var(--wfg-node-color, #18181B);
  }

  /* ── Category Load Matrix (View 01) ────────────────────────────────────── */
  .wfg-cat-grid {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.55rem;
    margin-bottom: 0.9rem;
  }
  .wfg-cat-bay {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.7rem 0.8rem;
    transition: border-color 140ms var(--wfg-ease);
  }
  .wfg-cat-bay:hover { border-color: var(--wfg-ink); }
  .wfg-cat-top {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.5rem;
  }
  .wfg-cat-name {
    font-family: var(--wfg-font-display);
    font-size: 0.88rem;
    font-weight: 600;
    color: var(--wfg-ink);
  }
  .wfg-cat-adapter {
    font-family: var(--wfg-font-mono);
    font-size: 0.58rem;
    text-transform: uppercase;
    letter-spacing: 0.06em;
    color: var(--wfg-ink-2);
    background: var(--wfg-inset);
    padding: 0.1rem 0.35rem;
    border-radius: 2px;
  }
  .wfg-cat-vol {
    font-family: var(--wfg-font-mono);
    font-size: 1.35rem;
    font-weight: 600;
    color: var(--wfg-ink);
    margin: 0.35rem 0 0.25rem 0;
    font-variant-numeric: tabular-nums;
  }
  .wfg-load-track {
    height: 6px;
    background: var(--wfg-inset);
    border: 1px solid var(--wfg-border);
    border-radius: 1px;
    overflow: hidden;
    margin-bottom: 0.4rem;
  }
  .wfg-load-fill {
    height: 100%;
    background: var(--wfg-ink);
    transition: width 180ms var(--wfg-ease);
  }
  .wfg-cat-foot {
    display: flex;
    justify-content: space-between;
    font-family: var(--wfg-font-mono);
    font-size: 0.62rem;
    color: var(--wfg-ink-2);
  }

  /* ── Telemetry KPI tiles ───────────────────────────────────────────────── */
  .wfg-kpi-card {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.72rem 0.85rem;
    margin-bottom: 0.45rem;
    transition: border-color 140ms var(--wfg-ease);
  }
  .wfg-kpi-card:hover { border-color: var(--wfg-border-strong); }
  .wfg-kpi-label {
    font-family: var(--wfg-font-mono);
    font-size: 0.62rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--wfg-ink-2);
    margin-bottom: 0.22rem;
  }
  .wfg-kpi-value {
    font-family: var(--wfg-font-mono);
    font-size: 1.38rem;
    font-weight: 600;
    color: var(--wfg-ink);
    line-height: 1.15;
    font-variant-numeric: tabular-nums;
  }
  .wfg-kpi-help {
    font-size: 0.68rem;
    color: var(--wfg-ink-2);
    margin-top: 0.22rem;
  }

  /* ── Status tags (solid square industrial labels, never oversized pills) ─ */
  .wfg-badge {
    display: inline-block;
    padding: 0.14rem 0.45rem;
    border-radius: 2px;
    border: 1px solid currentColor;
    font-family: var(--wfg-font-mono);
    font-size: 0.64rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    line-height: 1.25;
    white-space: nowrap;
  }

  /* ── Surfaces & Inspector Zones ────────────────────────────────────────── */
  .wfg-detail-card {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.65rem;
  }

  /* Zone A: Raw Untrusted Intake (recessed paper tray) */
  .wfg-zone-raw {
    background: var(--wfg-inset);
    border: 1px solid #C2C0B6;
    box-shadow: inset 0 1px 3px rgba(24, 24, 27, 0.07);
    border-radius: 2px;
    padding: 0.85rem 1rem;
    margin-bottom: 0.8rem;
  }
  .wfg-zone-raw pre, .wfg-zone-raw-text {
    font-family: var(--wfg-font-mono);
    font-size: 0.82rem;
    line-height: 1.5;
    color: var(--wfg-ink);
    white-space: pre-wrap;
    word-break: break-word;
    margin: 0.35rem 0 0 0;
  }

  /* Zone B: Untrusted Extraction (dashed Indigo border) */
  .wfg-zone-extraction {
    background: var(--wfg-surface);
    border: 1px dashed var(--wfg-indigo);
    border-radius: 2px;
    padding: 0.8rem 0.95rem;
    margin-bottom: 0.75rem;
  }

  /* Zone C: Deterministic Policy & State (solid Graphite border) */
  .wfg-zone-policy {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-ink);
    border-radius: 2px;
    padding: 0.8rem 0.95rem;
    margin-bottom: 0.75rem;
  }

  .wfg-zone-eyebrow {
    font-family: var(--wfg-font-mono);
    font-size: 0.60rem;
    font-weight: 600;
    letter-spacing: 0.09em;
    text-transform: uppercase;
    margin-bottom: 0.45rem;
  }
  .wfg-zone-eyebrow-indigo { color: var(--wfg-indigo); }
  .wfg-zone-eyebrow-ink { color: var(--wfg-ink); }
  .wfg-zone-eyebrow-muted { color: var(--wfg-ink-2); }

  /* Key-value technical table inside zones */
  .wfg-kv-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.78rem;
  }
  .wfg-kv-table tr {
    border-bottom: 1px solid var(--wfg-border);
  }
  .wfg-kv-table tr:last-child { border-bottom: none; }
  .wfg-kv-table td {
    padding: 0.34rem 0.25rem;
    vertical-align: top;
  }
  .wfg-kv-k {
    font-family: var(--wfg-font-mono);
    font-size: 0.66rem;
    text-transform: uppercase;
    letter-spacing: 0.05em;
    color: var(--wfg-ink-2);
    width: 38%;
  }
  .wfg-kv-v {
    font-family: var(--wfg-font-mono);
    font-size: 0.76rem;
    color: var(--wfg-ink);
    font-weight: 500;
    word-break: break-word;
  }

  /* ── Request Registry Rows (View 02) ───────────────────────────────────── */
  .wfg-registry {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    overflow-x: auto;
    margin-bottom: 0.75rem;
  }
  .wfg-reg-table {
    width: 100%;
    border-collapse: collapse;
    min-width: 780px;
  }
  .wfg-reg-table th {
    font-family: var(--wfg-font-mono);
    font-size: 0.62rem;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.07em;
    color: var(--wfg-ink-2);
    text-align: left;
    background: var(--wfg-inset);
    padding: 0.5rem 0.65rem;
    border-bottom: 1px solid var(--wfg-border);
  }
  .wfg-reg-table td {
    padding: 0.48rem 0.65rem;
    border-bottom: 1px solid var(--wfg-border);
    font-size: 0.79rem;
    color: var(--wfg-ink);
    vertical-align: middle;
  }
  .wfg-reg-table tr:last-child td { border-bottom: none; }
  .wfg-reg-table tbody tr:hover td { background: #F4F3EE; }
  .wfg-reg-edge {
    width: 4px;
    padding: 0 !important;
  }

  /* ── Intake Pipeline Schematic (View 03) ───────────────────────────────── */
  .wfg-flow-strip {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.45rem;
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.52rem 0.85rem;
    margin-bottom: 0.9rem;
    font-family: var(--wfg-font-mono);
    font-size: 0.67rem;
    letter-spacing: 0.06em;
    color: var(--wfg-ink);
  }
  .wfg-flow-step {
    padding: 0.16rem 0.48rem;
    border: 1px solid var(--wfg-border);
    background: var(--wfg-canvas);
    border-radius: 2px;
    font-weight: 600;
  }
  .wfg-flow-step-indigo { border-color: var(--wfg-indigo); border-style: dashed; color: var(--wfg-indigo); }
  .wfg-flow-step-ink { border-color: var(--wfg-ink); color: var(--wfg-ink); }
  .wfg-flow-step-amber { border-color: var(--wfg-amber); color: #92400E; }
  .wfg-flow-arrow { color: var(--wfg-ink-2); font-weight: 600; }

  /* ── Execution Instrumentation Panel (View 05) ─────────────────────────── */
  .wfg-exec-panel {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-left: 3px solid var(--wfg-exec-accent, #18181B);
    border-radius: 2px;
    padding: 0.8rem 0.95rem;
    margin-bottom: 0.6rem;
  }
  .wfg-exec-keys {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 0.5rem;
    margin-top: 0.6rem;
    padding: 0.5rem 0.65rem;
    background: var(--wfg-inset);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
  }
  .wfg-exec-key-lbl {
    font-family: var(--wfg-font-mono);
    font-size: 0.58rem;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--wfg-ink-2);
  }
  .wfg-exec-key-val {
    font-family: var(--wfg-font-mono);
    font-size: 0.72rem;
    color: var(--wfg-ink);
    font-weight: 500;
    word-break: break-all;
    margin-top: 0.1rem;
  }

  /* ── Technical Error Receipt (403 / 409 / 422 / offline) ───────────────── */
  .wfg-receipt-err {
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-left: 3px solid var(--wfg-err-color, #DC2626);
    border-radius: 2px;
    padding: 0.7rem 0.9rem;
    margin: 0.4rem 0 0.75rem 0;
  }
  .wfg-receipt-head {
    font-family: var(--wfg-font-mono);
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--wfg-err-color, #DC2626);
  }
  .wfg-receipt-body {
    font-size: 0.82rem;
    color: var(--wfg-ink);
    margin-top: 0.2rem;
  }
  .wfg-receipt-meta {
    font-family: var(--wfg-font-mono);
    font-size: 0.64rem;
    color: var(--wfg-ink-2);
    margin-top: 0.22rem;
  }

  /* ── Vertical Technical Audit Timeline (View 02 & View 06) ─────────────── */
  .wfg-tl {
    position: relative;
    padding-left: 1.35rem;
    margin: 0.35rem 0 0.75rem 0;
  }
  .wfg-tl::before {
    content: "";
    position: absolute;
    left: 4px;
    top: 6px;
    bottom: 6px;
    width: 1px;
    background: var(--wfg-border-strong);
  }
  .wfg-tl-item {
    position: relative;
    background: var(--wfg-surface);
    border: 1px solid var(--wfg-border);
    border-radius: 2px;
    padding: 0.5rem 0.7rem;
    margin-bottom: 0.45rem;
    transition: border-color 140ms var(--wfg-ease);
  }
  .wfg-tl-item:hover { border-color: var(--wfg-ink); }
  .wfg-tl-item-attempt {
    border-style: dashed;
    border-color: var(--wfg-teal);
  }
  .wfg-tl-dot {
    position: absolute;
    left: -1.35rem;
    top: 0.72rem;
    width: 9px;
    height: 9px;
    border-radius: 1px;
    background: var(--wfg-tl-color, #18181B);
    border: 1px solid var(--wfg-canvas);
  }
  .wfg-tl-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
  }
  .wfg-tl-action {
    font-family: var(--wfg-font-mono);
    font-size: 0.72rem;
    font-weight: 600;
    color: var(--wfg-ink);
  }
  .wfg-tl-ts {
    font-family: var(--wfg-font-mono);
    font-size: 0.64rem;
    color: var(--wfg-ink-2);
  }
  .wfg-tl-summary {
    font-size: 0.78rem;
    color: #3F3F46;
    margin-top: 0.2rem;
  }
  .wfg-tl-meta {
    font-family: var(--wfg-font-mono);
    font-size: 0.64rem;
    color: var(--wfg-ink-2);
    margin-top: 0.2rem;
  }

  /* ── Mechanical Tactile Controls (Buttons, Inputs, Tabs, Dataframes) ──── */
  .stButton > button {
    border-radius: 2px !important;
    font-family: var(--wfg-font-mono) !important;
    font-weight: 600 !important;
    font-size: 0.72rem !important;
    letter-spacing: 0.05em !important;
    text-transform: uppercase !important;
    border: 1px solid var(--wfg-border-strong) !important;
    background: var(--wfg-surface) !important;
    color: var(--wfg-ink) !important;
    box-shadow: 0 2px 0 rgba(24, 24, 27, 0.10) !important;
    transition: transform 90ms var(--wfg-ease), border-color 110ms var(--wfg-ease), background-color 110ms var(--wfg-ease), box-shadow 90ms var(--wfg-ease) !important;
  }
  .stButton > button:hover {
    border-color: var(--wfg-ink) !important;
    background: #FFFFFF !important;
  }
  .stButton > button:active {
    transform: translateY(1px) !important;
    box-shadow: 0 1px 0 rgba(24, 24, 27, 0.10) !important;
  }
  .stButton > button[kind="primary"] {
    background: var(--wfg-ink) !important;
    color: #FAFAF8 !important;
    border-color: var(--wfg-ink) !important;
    box-shadow: 0 2px 0 #09090B !important;
  }
  .stButton > button[kind="primary"] p,
  .stButton > button[kind="primary"] span,
  .stButton > button[data-testid="stBaseButton-primary"] p,
  .stButton > button[data-testid="stBaseButton-primary"] span {
    color: #FAFAF8 !important;
  }
  .stButton > button[kind="primary"]:hover {
    background: #27272A !important;
  }

  /* Semantic decision switch styling via documented st.container/widget keys */
  div[class*="st-key-wfg_btn_app_"] button,
  div[class*="st-key-wfg_conf_app_"] button {
    background: var(--wfg-emerald) !important;
    border-color: #047857 !important;
    color: #FFFFFF !important;
    box-shadow: 0 2px 0 #065F46 !important;
  }
  div[class*="st-key-wfg_btn_app_"] button p,
  div[class*="st-key-wfg_btn_app_"] button span,
  div[class*="st-key-wfg_conf_app_"] button p,
  div[class*="st-key-wfg_conf_app_"] button span {
    color: #FFFFFF !important;
  }
  div[class*="st-key-wfg_btn_app_"] button:hover,
  div[class*="st-key-wfg_conf_app_"] button:hover {
    background: #047857 !important;
  }

  div[class*="st-key-wfg_btn_rej_"] button,
  div[class*="st-key-wfg_conf_rej_"] button {
    background: var(--wfg-crimson) !important;
    border-color: #B91C1C !important;
    color: #FFFFFF !important;
    box-shadow: 0 2px 0 #991B1B !important;
  }
  div[class*="st-key-wfg_btn_rej_"] button p,
  div[class*="st-key-wfg_btn_rej_"] button span,
  div[class*="st-key-wfg_conf_rej_"] button p,
  div[class*="st-key-wfg_conf_rej_"] button span {
    color: #FFFFFF !important;
  }
  div[class*="st-key-wfg_btn_rej_"] button:hover,
  div[class*="st-key-wfg_conf_rej_"] button:hover {
    background: #B91C1C !important;
  }

  div[class*="st-key-wfg_btn_exec_"] button,
  div[class*="st-key-wfg_conf_exec_"] button {
    background: var(--wfg-teal) !important;
    border-color: #0F766E !important;
    color: #FFFFFF !important;
    box-shadow: 0 2px 0 #115E59 !important;
  }
  div[class*="st-key-wfg_btn_exec_"] button p,
  div[class*="st-key-wfg_btn_exec_"] button span,
  div[class*="st-key-wfg_conf_exec_"] button p,
  div[class*="st-key-wfg_conf_exec_"] button span {
    color: #FFFFFF !important;
  }
  div[class*="st-key-wfg_btn_retry_"] button,
  div[class*="st-key-wfg_conf_retry_"] button {
    background: var(--wfg-surface) !important;
    border-color: var(--wfg-crimson) !important;
    color: var(--wfg-crimson) !important;
    box-shadow: 0 2px 0 rgba(220, 38, 38, 0.25) !important;
  }
  div[class*="st-key-wfg_btn_retry_"] button p,
  div[class*="st-key-wfg_btn_retry_"] button span,
  div[class*="st-key-wfg_conf_retry_"] button p,
  div[class*="st-key-wfg_conf_retry_"] button span {
    color: var(--wfg-crimson) !important;
  }

  /* Recessed industrial inputs & textareas */
  [data-testid="stTextArea"] textarea {
    background: var(--wfg-inset) !important;
    border: 1px solid #C2C0B6 !important;
    border-radius: 2px !important;
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.84rem !important;
    color: var(--wfg-ink) !important;
    box-shadow: inset 0 1px 3px rgba(24, 24, 27, 0.06) !important;
  }
  [data-testid="stTextArea"] textarea:focus {
    border-color: var(--wfg-ink) !important;
    background: #FAFAF8 !important;
  }

  [data-testid="stTextInput"] input,
  [data-testid="stNumberInput"] input,
  [data-testid="stDateInput"] input {
    background: var(--wfg-surface) !important;
    border: 1px solid var(--wfg-border) !important;
    border-radius: 2px !important;
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.78rem !important;
  }
  [data-testid="stSelectbox"] [data-baseweb="select"] > div {
    background: var(--wfg-surface) !important;
    border: 1px solid var(--wfg-border) !important;
    border-radius: 2px !important;
    font-size: 0.80rem !important;
  }

  /* Labels */
  [data-testid="stTextInput"] label p,
  [data-testid="stTextArea"] label p,
  [data-testid="stSelectbox"] label p,
  [data-testid="stNumberInput"] label p,
  [data-testid="stDateInput"] label p {
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.64rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.07em !important;
    text-transform: uppercase !important;
    color: var(--wfg-ink-2) !important;
  }

  /* Tabs */
  [data-baseweb="tab-list"] {
    border-bottom: 1px solid var(--wfg-border) !important;
    gap: 0.25rem !important;
  }
  [data-baseweb="tab"] {
    font-family: var(--wfg-font-mono) !important;
    font-size: 0.72rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.06em !important;
    text-transform: uppercase !important;
    padding: 0.45rem 0.9rem !important;
    color: var(--wfg-ink-2) !important;
  }
  [aria-selected="true"][data-baseweb="tab"] {
    color: var(--wfg-ink) !important;
  }
  [data-baseweb="tab-highlight"] {
    background-color: var(--wfg-ink) !important;
    height: 2px !important;
  }

  /* Native bordered containers */
  [data-testid="stVerticalBlockBorderWrapper"] {
    background: var(--wfg-surface) !important;
    border: 1px solid var(--wfg-border) !important;
    border-radius: 2px !important;
  }

  /* Dataframes */
  [data-testid="stDataFrame"] {
    border: 1px solid var(--wfg-border) !important;
    border-radius: 2px !important;
    background: var(--wfg-surface) !important;
  }

  /* Responsive breakpoints */
  @media (max-width: 1180px) {
    .wfg-pipeline { grid-template-columns: repeat(5, minmax(0, 1fr)); }
    .wfg-cat-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    .wfg-exec-keys { grid-template-columns: 1fr; }
  }
  @media (max-width: 760px) {
    .block-container {
      padding-left: 0.85rem !important;
      padding-right: 0.85rem !important;
      padding-bottom: 6.2rem !important;
    }
    .wfg-pipeline { grid-template-columns: repeat(3, minmax(0, 1fr)); }
    .wfg-cat-grid { grid-template-columns: 1fr; }
    .wfg-telemetry-box { align-items: flex-start; text-align: left; }
    .st-key-wfg_console_dock [data-testid="stRadio"] label {
      padding: 0.36rem 0.55rem !important;
    }
  }

  /* Respect reduced-motion preferences */
  @media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
      animation-duration: 0.01ms !important;
      transition-duration: 0.01ms !important;
    }
  }
</style>
"""
