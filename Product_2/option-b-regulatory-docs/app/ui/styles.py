"""CHANCERY & INK — Editorial Legal Precision design system CSS for RegIntel.

Three-part typography:
    - System UI: Inter (clean modern fallbacks)
    - Original source text: Newsreader / Source Serif 4 (Georgia fallback)
    - Technical identifiers: JetBrains Mono (system monospace fallback)

Zero external runtime dependencies; fonts load gracefully via CSS with robust
local fallbacks when offline.
"""

from __future__ import annotations

ENTERPRISE_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Newsreader:ital,opsz,wght@0,6..72,400;0,6..72,500;0,6..72,600;1,6..72,400&display=swap');

:root {
    --ci-canvas: #F4F5F7;
    --ci-surface: #FFFFFF;
    --ci-border: #DCE0E6;
    --ci-border-strong: #B8C0CC;
    --ci-ink: #0F172A;
    --ci-ink-muted: #526071;
    --ci-cobalt: #1D4ED8;
    --ci-cobalt-soft: #DBEAFE;
    --ci-req: #0F172A;
    --ci-prohibition: #9F1239;
    --ci-excluded: #64748B;
    --ci-amber: #B45309;
    --ci-public: #047857;
    --ci-internal: #1D4ED8;
    --ci-restricted: #881337;
    --ci-adversarial: #7C2D12;
    --ci-ease: cubic-bezier(0.19, 1, 0.22, 1);
    --ci-font-ui: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
    --ci-font-serif: 'Newsreader', 'Source Serif 4', Georgia, 'Times New Roman', serif;
    --ci-font-mono: 'JetBrains Mono', ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
}

/* Keyframes (restrained editorial fade) */
@keyframes ciFadeIn {
    from { opacity: 0; transform: translateY(4px); }
    to   { opacity: 1; transform: translateY(0); }
}
@keyframes ciFlashCobalt {
    0%   { background-color: #BFDBFE; }
    100% { background-color: #DBEAFE; }
}
@keyframes ciRailPulse {
    0%   { opacity: 0.7; }
    100% { opacity: 1; }
}

@media (prefers-reduced-motion: reduce) {
    *, *::before, *::after {
        animation-duration: 0.001ms !important;
        animation-iteration-count: 1 !important;
        transition-duration: 0.001ms !important;
        scroll-behavior: auto !important;
    }
}

/* Hide default Streamlit sidebar & chrome for pure workspace presentation */
section[data-testid="stSidebar"],
button[data-testid="collapsedControl"],
div[data-testid="collapsedControl"],
div[data-testid="stSidebarCollapsedControl"],
header[data-testid="stHeader"],
div[data-testid="stToolbar"],
div[data-testid="stDecoration"],
#MainMenu,
footer {
    display: none !important;
    visibility: hidden !important;
    height: 0 !important;
}

/* Base app shell */
.stApp {
    background-color: var(--ci-canvas) !important;
    color: var(--ci-ink) !important;
    font-family: var(--ci-font-ui) !important;
}
html, body, [class*="css"] {
    font-family: var(--ci-font-ui);
    color: var(--ci-ink);
}

/* Full-width precision workspace container */
.block-container {
    padding-top: 0 !important;
    padding-bottom: 5.5rem !important;
    padding-left: 1.5rem !important;
    padding-right: 1.5rem !important;
    max-width: 1440px !important;
}

/* Main workspace top clearance spacer under sticky rail */
div[data-testid="stAppViewBlockContainer"] {
    padding-top: 0 !important;
}

/* Subtle horizontal spacing hygiene */
hr {
    border: none !important;
    border-top: 1px solid var(--ci-border) !important;
    margin: 0.75rem 0 !important;
}

/* Remove excessive default vertical gaps inside custom chrome */
.st-key-clearance_rail {
    position: sticky;
    top: 0;
    z-index: 950;
    background: var(--ci-surface);
    border-bottom: 1px solid var(--ci-border);
    margin: 0 -1.5rem 1.0rem -1.5rem !important;
    padding: 0.34rem 1.5rem !important;
    box-shadow: 0 1px 0 rgba(15, 23, 42, 0.04);
    animation: ciRailPulse 260ms var(--ci-ease);
}
.st-key-clearance_rail[data-role="public"],
.ci-rail-accent-viewer { border-top: 2px solid var(--ci-public) !important; }
.ci-rail-accent-analyst { border-top: 2px solid var(--ci-internal) !important; }
.ci-rail-accent-officer { border-top: 2px solid var(--ci-restricted) !important; }
.ci-rail-accent-offline { border-top: 2px solid var(--ci-amber) !important; }

.st-key-clearance_rail div[data-testid="stHorizontalBlock"] {
    align-items: center !important;
    gap: 0.35rem !important;
}
/* Clearance Rail buttons — target both kind & Streamlit 1.41 stBaseButton testids */
.st-key-clearance_rail .stButton > button,
.st-key-clearance_rail button[data-testid^="stBaseButton"] {
    min-height: 26px !important;
    height: 26px !important;
    padding: 0 0.5rem !important;
    font-family: var(--ci-font-mono) !important;
    font-size: 0.65rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.05em !important;
    border-radius: 2px !important;
    border: 1px solid var(--ci-border) !important;
    background: transparent !important;
    color: var(--ci-ink-muted) !important;
    line-height: 1 !important;
    white-space: nowrap !important;
    transition: all 140ms var(--ci-ease) !important;
}
.st-key-clearance_rail .stButton > button:hover,
.st-key-clearance_rail button[data-testid^="stBaseButton"]:hover {
    color: var(--ci-ink) !important;
    border-color: var(--ci-ink) !important;
    background: #F8FAFC !important;
}
.st-key-clearance_rail button[data-testid="stBaseButton-primary"],
.st-key-clearance_rail button[kind="primary"] {
    background: var(--ci-ink) !important;
    border-color: var(--ci-ink) !important;
    color: #FFFFFF !important;
}

/* Role-tinted active indicator on rail buttons */
.st-key-rail_role_USER_001 button[data-testid="stBaseButton-primary"],
.st-key-rail_role_USER_001 button[kind="primary"] {
    background: var(--ci-public) !important;
    border-color: var(--ci-public) !important;
    color: #FFFFFF !important;
}
.st-key-rail_role_USER_002 button[data-testid="stBaseButton-primary"],
.st-key-rail_role_USER_002 button[kind="primary"] {
    background: var(--ci-internal) !important;
    border-color: var(--ci-internal) !important;
    color: #FFFFFF !important;
}
.st-key-rail_role_USER_003 button[data-testid="stBaseButton-primary"],
.st-key-rail_role_USER_003 button[kind="primary"] {
    background: var(--ci-restricted) !important;
    border-color: var(--ci-restricted) !important;
    color: #FFFFFF !important;
}

.ci-rail-brand {
    font-family: var(--ci-font-ui);
    font-size: 0.78rem;
    font-weight: 700;
    letter-spacing: 0.14em;
    color: var(--ci-ink);
    white-space: nowrap;
}
.ci-rail-brand span {
    color: var(--ci-cobalt);
    font-family: var(--ci-font-serif);
    font-weight: 600;
    font-size: 0.92rem;
    letter-spacing: 0;
    margin-right: 0.3rem;
}
.ci-rail-scope {
    font-family: var(--ci-font-mono);
    font-size: 0.67rem;
    font-weight: 500;
    letter-spacing: 0.04em;
    color: var(--ci-ink-muted);
    display: flex;
    align-items: center;
    justify-content: flex-end;
    height: 26px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}
.ci-rail-dot-ok { color: var(--ci-public); font-weight: 700; }
.ci-rail-dot-err { color: var(--ci-restricted); font-weight: 700; }
.ci-rail-sep { color: var(--ci-border-strong); margin: 0 0.35rem; }

/* Floating Command Dock (bottom center, native Streamlit buttons) */
.st-key-command_dock {
    position: fixed !important;
    bottom: 14px !important;
    left: 50% !important;
    transform: translateX(-50%) !important;
    z-index: 960 !important;
    width: auto !important;
    min-width: 560px !important;
    max-width: calc(100vw - 24px) !important;
    background: rgba(15, 23, 42, 0.96) !important;
    border: 1px solid #334155 !important;
    border-radius: 3px !important;
    padding: 0.34rem 0.44rem !important;
    box-shadow: 0 8px 24px rgba(15, 23, 42, 0.18) !important;
    backdrop-filter: blur(8px) !important;
}
.st-key-command_dock div[data-testid="stHorizontalBlock"] {
    align-items: center !important;
    gap: 0.28rem !important;
    flex-wrap: nowrap !important;
}
.st-key-command_dock .stButton > button {
    min-height: 32px !important;
    height: 32px !important;
    padding: 0 0.78rem !important;
    font-family: var(--ci-font-mono) !important;
    font-size: 0.70rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.06em !important;
    border-radius: 2px !important;
    border: 1px solid transparent !important;
    background: transparent !important;
    color: #CBD5E1 !important;
    white-space: nowrap !important;
    transition: all 140ms var(--ci-ease) !important;
}
.st-key-command_dock .stButton > button:hover {
    color: #FFFFFF !important;
    background: rgba(255, 255, 255, 0.08) !important;
    border-color: rgba(255, 255, 255, 0.14) !important;
}
.st-key-command_dock button[data-testid="stBaseButton-primary"],
.st-key-command_dock .stButton > button[kind="primary"] {
    color: #FFFFFF !important;
    background: rgba(255, 255, 255, 0.14) !important;
    border-color: transparent !important;
    border-bottom: 2px solid #60A5FA !important;
}
/* Separated grounded inquiry trigger (highest specificity to beat dock secondary reset) */
.st-key-command_dock .st-key-dock_ask_btn button,
.st-key-command_dock .st-key-dock_ask_btn button[data-testid="stBaseButton-secondary"],
.st-key-command_dock .st-key-dock_ask_btn button[data-testid="stBaseButton-primary"] {
    background: var(--ci-cobalt) !important;
    border: 1px solid #3B82F6 !important;
    color: #FFFFFF !important;
    padding: 0 0.92rem !important;
}
.st-key-command_dock .st-key-dock_ask_btn button:hover,
.st-key-command_dock .st-key-dock_ask_btn button[data-testid="stBaseButton-secondary"]:hover {
    background: #1E40AF !important;
    border-color: #60A5FA !important;
    color: #FFFFFF !important;
}
.ci-dock-divider {
    width: 1px;
    height: 20px;
    background: #334155;
    margin: 0 auto;
}

/* Editorial page masthead (no floating heavy card) */
.ci-masthead {
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 1rem;
    border-bottom: 1.5px solid var(--ci-ink);
    padding: 0.35rem 0 0.65rem 0;
    margin-bottom: 0.95rem;
    animation: ciFadeIn 220ms var(--ci-ease);
}
.ci-kicker {
    font-family: var(--ci-font-mono);
    font-size: 0.68rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ci-ink-muted);
    margin-bottom: 0.16rem;
}
.ci-title {
    font-family: var(--ci-font-ui);
    font-size: 1.48rem;
    font-weight: 700;
    letter-spacing: -0.02em;
    color: var(--ci-ink);
    line-height: 1.15;
    margin: 0;
}
.ci-subtitle {
    font-size: 0.84rem;
    color: var(--ci-ink-muted);
    margin-top: 0.18rem;
    line-height: 1.4;
}
.ci-masthead-meta {
    text-align: right;
    font-family: var(--ci-font-mono);
    font-size: 0.70rem;
    color: var(--ci-ink-muted);
    white-space: nowrap;
}

/* Thin assessment disclaimer strip */
.ci-notice {
    border-left: 2px solid var(--ci-border-strong);
    padding: 0.25rem 0 0.25rem 0.7rem;
    margin-bottom: 0.95rem;
    font-size: 0.75rem;
    color: var(--ci-ink-muted);
    line-height: 1.45;
}
.ci-notice code {
    font-family: var(--ci-font-mono);
    font-size: 0.71rem;
    background: #E9ECF1;
    color: var(--ci-ink);
    padding: 0.04rem 0.28rem;
    border-radius: 2px;
}

/* Editorial flat surface & section labels */
.ci-surface {
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    border-radius: 2px;
    padding: 1.0rem 1.15rem;
    margin-bottom: 0.85rem;
    animation: ciFadeIn 220ms var(--ci-ease);
}
.ci-section-label {
    font-family: var(--ci-font-mono);
    font-size: 0.69rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ci-ink-muted);
    border-bottom: 1px solid var(--ci-border);
    padding-bottom: 0.32rem;
    margin: 0.35rem 0 0.65rem 0;
}
.ci-section-label-strong {
    font-family: var(--ci-font-mono);
    font-size: 0.69rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ci-ink);
    border-bottom: 1.5px solid var(--ci-ink);
    padding-bottom: 0.3rem;
    margin: 0.35rem 0 0.65rem 0;
}

/* Executive Brief metrics (flat typographic ledger) */
.ci-metric-row {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    border-top: 1px solid var(--ci-border);
    border-bottom: 1px solid var(--ci-border);
    background: var(--ci-surface);
    margin-bottom: 0.85rem;
}
.ci-metric-cell {
    padding: 0.85rem 1.0rem;
    border-right: 1px solid var(--ci-border);
}
.ci-metric-cell:last-child { border-right: none; }
.ci-metric-num {
    font-family: var(--ci-font-ui);
    font-size: 2.05rem;
    font-weight: 600;
    letter-spacing: -0.03em;
    color: var(--ci-ink);
    line-height: 1.05;
    font-variant-numeric: tabular-nums;
}
.ci-metric-cap {
    font-family: var(--ci-font-mono);
    font-size: 0.66rem;
    font-weight: 600;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--ci-ink-muted);
    margin-top: 0.25rem;
}
.ci-metric-sub {
    font-size: 0.72rem;
    color: var(--ci-ink-muted);
    margin-top: 0.14rem;
}

/* Review breakdown hairline strip */
.ci-sub-ledger {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    border-bottom: 1px solid var(--ci-border);
    background: var(--ci-surface);
    margin-bottom: 0.9rem;
}
.ci-sub-cell {
    padding: 0.5rem 0.95rem;
    border-right: 1px solid var(--ci-border);
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    font-size: 0.76rem;
}
.ci-sub-cell:last-child { border-right: none; }
.ci-sub-val {
    font-family: var(--ci-font-mono);
    font-weight: 600;
    font-size: 0.88rem;
}

/* Composition horizontal proportional bar */
.ci-comp-bar {
    display: flex;
    height: 10px;
    width: 100%;
    background: #E9ECF1;
    border: 1px solid var(--ci-border);
    overflow: hidden;
    margin: 0.4rem 0 0.55rem 0;
}
.ci-comp-req { background: var(--ci-req); height: 100%; }
.ci-comp-pro { background: var(--ci-prohibition); height: 100%; }
.ci-comp-legend {
    display: flex;
    flex-wrap: wrap;
    gap: 1.1rem;
    font-size: 0.75rem;
    color: var(--ci-ink-muted);
}
.ci-swatch {
    display: inline-block;
    width: 8px;
    height: 8px;
    margin-right: 0.35rem;
    vertical-align: middle;
}

/* Chronological deadline strip & Ingestion ledger */
.ci-ledger-row {
    display: flex;
    justify-content: space-between;
    align-items: baseline;
    gap: 0.75rem;
    padding: 0.48rem 0;
    border-bottom: 1px solid var(--ci-border);
    font-size: 0.80rem;
}
.ci-ledger-row:last-child { border-bottom: none; }
.ci-mono {
    font-family: var(--ci-font-mono);
    font-size: 0.74rem;
}
.ci-mono-xs {
    font-family: var(--ci-font-mono);
    font-size: 0.67rem;
    letter-spacing: 0.03em;
}

/* Semantic badges (sharp editorial tags, no rounded pills) */
.ri-badge {
    display: inline-block;
    padding: 0.1rem 0.4rem;
    border-radius: 2px;
    font-family: var(--ci-font-mono);
    font-size: 0.64rem;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
    border: 1px solid transparent;
    white-space: nowrap;
    line-height: 1.35;
}
.ri-badge-public     { background: #ECFDF5; color: var(--ci-public);      border-color: #A7F3D0; }
.ri-badge-internal   { background: #EFF6FF; color: var(--ci-internal);    border-color: #BFDBFE; }
.ri-badge-restricted { background: #FFF1F2; color: var(--ci-restricted);  border-color: #FECDD3; }
.ri-badge-req        { background: #F1F5F9; color: var(--ci-req);         border-color: #CBD5E1; }
.ri-badge-pro        { background: #FFF1F2; color: var(--ci-prohibition); border-color: #FECDD3; }
.ri-badge-excluded   { background: #F8FAFC; color: var(--ci-excluded);    border-color: #DCE0E6; }
.ri-badge-approved   { background: #ECFDF5; color: var(--ci-public);      border-color: #A7F3D0; }
.ri-badge-rejected   { background: #FFF1F2; color: var(--ci-prohibition); border-color: #FECDD3; }
.ri-badge-pending    { background: #F4F5F7; color: var(--ci-ink-muted);   border-color: var(--ci-border); }
.ri-badge-clarify    { background: #FFFBEB; color: var(--ci-amber);       border-color: #FCD34D; }
.ri-badge-high       { background: #ECFDF5; color: var(--ci-public);      border-color: #A7F3D0; }
.ri-badge-medium     { background: #EFF6FF; color: var(--ci-cobalt);      border-color: #BFDBFE; }
.ri-badge-low        { background: #FFFBEB; color: var(--ci-amber);       border-color: #FCD34D; }
.ri-badge-adv        { background: #FFF7ED; color: var(--ci-adversarial); border-color: #FDBA74; }
.ri-badge-cobalt     { background: var(--ci-cobalt-soft); color: var(--ci-cobalt); border-color: #93C5FD; }
.ri-badge-neutral    { background: #F8FAFC; color: var(--ci-ink-muted);   border-color: var(--ci-border); }

/* Codex Folio Shelf cards */
.ci-folio-card {
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    border-top: 2px solid var(--ci-border-strong);
    padding: 0.65rem 0.78rem;
    margin-bottom: 0.3rem;
    min-height: 126px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
    transition: border-color 140ms var(--ci-ease);
}
.ci-folio-card-active {
    border-color: var(--ci-ink);
    border-top: 2.5px solid var(--ci-cobalt);
    background: #FFFFFF;
}
.ci-folio-card-public { border-top-color: var(--ci-public); }
.ci-folio-card-internal { border-top-color: var(--ci-internal); }
.ci-folio-card-restricted { border-top-color: var(--ci-restricted); }
.ci-folio-title {
    font-size: 0.80rem;
    font-weight: 600;
    color: var(--ci-ink);
    line-height: 1.28;
    margin: 0.32rem 0 0.25rem 0;
}
.ci-folio-meta {
    font-family: var(--ci-font-mono);
    font-size: 0.64rem;
    color: var(--ci-ink-muted);
    line-height: 1.45;
}

/* Codex Split Reader — Immutable Source Page with Offset Gutter */
.ci-source-paper {
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    padding: 1.35rem 1.45rem;
    animation: ciFadeIn 200ms var(--ci-ease);
}
.ci-source-heading {
    font-family: var(--ci-font-mono);
    font-size: 0.70rem;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--ci-ink-muted);
    margin-bottom: 0.15rem;
}
.ci-source-title {
    font-family: var(--ci-font-serif);
    font-size: 1.35rem;
    font-weight: 600;
    color: var(--ci-ink);
    line-height: 1.25;
    margin: 0 0 0.4rem 0;
}
.ci-source-line {
    display: grid;
    grid-template-columns: 48px minmax(0, 1fr);
    gap: 0.85rem;
    align-items: baseline;
    padding: 0.08rem 0;
}
.ci-offset-gutter {
    font-family: var(--ci-font-mono);
    font-size: 0.66rem;
    color: #8A96A6;
    text-align: right;
    user-select: none;
    line-height: 1.75;
    border-right: 1px solid var(--ci-border);
    padding-right: 0.55rem;
    font-variant-numeric: tabular-nums;
}
.ci-serif-body {
    font-family: var(--ci-font-serif);
    font-size: 16px;
    line-height: 1.75;
    color: var(--ci-ink);
    white-space: pre-wrap;
    word-break: break-word;
}
.ci-highlight {
    background-color: var(--ci-cobalt-soft);
    color: var(--ci-ink);
    border-bottom: 2px solid var(--ci-cobalt);
    padding: 0.06em 0.1em;
    animation: ciFlashCobalt 650ms var(--ci-ease);
}

/* Adversarial Untrusted Content Containment */
.ci-adversarial-box {
    background: #FFFBF7;
    border: 1.5px dashed var(--ci-adversarial);
    padding: 0.85rem 1.05rem;
    margin-top: 0.55rem;
}
.ci-adversarial-label {
    font-family: var(--ci-font-mono);
    font-size: 0.66rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--ci-adversarial);
    border-bottom: 1px dashed #FDBA74;
    padding-bottom: 0.3rem;
    margin-bottom: 0.55rem;
}

/* Codex right-hand clause card */
.ci-clause-card {
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    border-left: 3px solid var(--ci-req);
    padding: 0.72rem 0.85rem;
    margin-bottom: 0.5rem;
    transition: border-color 140ms var(--ci-ease), background-color 140ms var(--ci-ease);
}
.ci-clause-card-pro { border-left-color: var(--ci-prohibition); }
.ci-clause-card-active {
    border-color: var(--ci-cobalt);
    border-left: 3.5px solid var(--ci-cobalt);
    background: #F8FAFF;
}
.ci-clause-summary {
    font-size: 0.82rem;
    color: var(--ci-ink);
    line-height: 1.42;
    margin: 0.32rem 0;
}

/* Research Brief — Answer & Citation Proof Rail */
.ci-brief-answer {
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    border-top: 2.5px solid var(--ci-cobalt);
    padding: 1.15rem 1.3rem;
    animation: ciFadeIn 220ms var(--ci-ease);
}
.ci-brief-prose {
    font-family: var(--ci-font-ui);
    font-size: 0.96rem;
    line-height: 1.65;
    color: var(--ci-ink);
    margin: 0.55rem 0 0.75rem 0;
}
.ci-cite-chip {
    display: inline-block;
    font-family: var(--ci-font-mono);
    font-size: 0.69rem;
    font-weight: 600;
    color: var(--ci-cobalt);
    background: var(--ci-cobalt-soft);
    border: 1px solid #93C5FD;
    padding: 0.08rem 0.38rem;
    border-radius: 2px;
    margin: 0 0.25rem 0.2rem 0;
}

/* Signature Insufficient Evidence Panel */
.ci-insufficient-panel {
    background: #FFFFFF;
    border: 1.5px solid var(--ci-amber);
    border-left: 5px solid var(--ci-amber);
    padding: 1.15rem 1.3rem;
    margin: 0.65rem 0;
    animation: ciFadeIn 240ms var(--ci-ease);
}
.ci-insufficient-head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.5rem;
    font-family: var(--ci-font-mono);
    font-size: 0.72rem;
    font-weight: 700;
    letter-spacing: 0.07em;
    text-transform: uppercase;
    color: var(--ci-amber);
    border-bottom: 1px solid #FDE68A;
    padding-bottom: 0.45rem;
    margin-bottom: 0.55rem;
}
.ci-insufficient-body {
    font-size: 0.92rem;
    line-height: 1.55;
    color: var(--ci-ink);
    margin: 0;
}

/* Proof rail citation card */
.ci-proof-card {
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    border-left: 3px solid var(--ci-cobalt);
    padding: 0.78rem 0.9rem;
    margin-bottom: 0.55rem;
}
.ci-proof-quote {
    font-family: var(--ci-font-serif);
    font-size: 14.5px;
    line-height: 1.65;
    color: var(--ci-ink);
    background: #F8FAFC;
    border-left: 2px solid var(--ci-cobalt);
    padding: 0.35rem 0.65rem;
    margin: 0.42rem 0;
}

/* Real telemetry strip */
.ci-telemetry {
    display: flex;
    flex-wrap: wrap;
    gap: 0;
    border: 1px solid var(--ci-border);
    background: var(--ci-surface);
    margin: 0.55rem 0 0.75rem 0;
}
.ci-tel-step {
    padding: 0.36rem 0.75rem;
    border-right: 1px solid var(--ci-border);
    font-family: var(--ci-font-mono);
    font-size: 0.66rem;
    color: var(--ci-ink-muted);
    letter-spacing: 0.04em;
    flex: 1 1 auto;
}
.ci-tel-step:last-child { border-right: none; }
.ci-tel-step strong { color: var(--ci-ink); font-weight: 600; }

/* Security pipeline diagram strip */
.ci-pipeline {
    display: flex;
    flex-wrap: wrap;
    align-items: stretch;
    gap: 0.35rem;
    margin: 0.45rem 0 0.85rem 0;
}
.ci-pipe-node {
    flex: 1 1 140px;
    background: var(--ci-surface);
    border: 1px solid var(--ci-border);
    border-top: 2px solid var(--ci-ink);
    padding: 0.6rem 0.72rem;
}
.ci-pipe-num {
    font-family: var(--ci-font-mono);
    font-size: 0.62rem;
    font-weight: 600;
    color: var(--ci-cobalt);
    letter-spacing: 0.07em;
}
.ci-pipe-label {
    font-family: var(--ci-font-mono);
    font-size: 0.70rem;
    font-weight: 700;
    color: var(--ci-ink);
    margin: 0.14rem 0;
    letter-spacing: 0.04em;
}
.ci-pipe-val {
    font-size: 0.73rem;
    color: var(--ci-ink-muted);
    line-height: 1.3;
}

/* Native Streamlit controls — square editorial precision */
.stButton > button {
    border-radius: 2px !important;
    border: 1px solid var(--ci-border-strong) !important;
    font-family: var(--ci-font-ui) !important;
    font-size: 0.80rem !important;
    font-weight: 500 !important;
    color: var(--ci-ink) !important;
    background: var(--ci-surface) !important;
    transition: border-color 140ms var(--ci-ease), background-color 140ms var(--ci-ease) !important;
}
.stButton > button:hover {
    border-color: var(--ci-ink) !important;
    background: #F8FAFC !important;
}
.stButton > button[kind="primary"],
button[data-testid="stBaseButton-primary"] {
    background: var(--ci-ink) !important;
    border-color: var(--ci-ink) !important;
    color: #FFFFFF !important;
    font-weight: 600 !important;
}
.stButton > button[kind="primary"]:hover,
button[data-testid="stBaseButton-primary"]:hover {
    background: #1E293B !important;
    border-color: #1E293B !important;
    color: #FFFFFF !important;
}
/* Ensure secondary buttons inside dark dock keep crisp light ink */
.st-key-command_dock button[data-testid="stBaseButton-secondary"] {
    background: transparent !important;
    border-color: transparent !important;
    color: #CBD5E1 !important;
}
.st-key-command_dock button[data-testid="stBaseButton-secondary"]:hover {
    background: rgba(255, 255, 255, 0.08) !important;
    color: #FFFFFF !important;
}
/* Ensure Methodology / inactive rail buttons keep crisp muted ink */
.st-key-clearance_rail button[data-testid="stBaseButton-secondary"] {
    background: transparent !important;
    border-color: var(--ci-border) !important;
    color: var(--ci-ink-muted) !important;
}
.stButton > button:focus-visible,
textarea:focus-visible,
input:focus-visible {
    outline: 2px solid var(--ci-cobalt) !important;
    outline-offset: 1px !important;
}

div[data-baseweb="select"] > div,
textarea,
input[type="text"] {
    border-radius: 2px !important;
    border-color: var(--ci-border-strong) !important;
    font-family: var(--ci-font-ui) !important;
}
div[data-testid="stDataFrame"] {
    border: 1px solid var(--ci-border) !important;
    border-radius: 2px !important;
    background: var(--ci-surface) !important;
}
div[data-testid="stExpander"] {
    border: 1px solid var(--ci-border) !important;
    border-radius: 2px !important;
    background: var(--ci-surface) !important;
}

/* Editorial underline tabs for Register & Audit switchers */
.st-key-register_tabs .stButton > button,
.st-key-audit_tabs .stButton > button {
    border: none !important;
    border-bottom: 2px solid transparent !important;
    border-radius: 0 !important;
    background: transparent !important;
    font-family: var(--ci-font-mono) !important;
    font-size: 0.70rem !important;
    font-weight: 600 !important;
    letter-spacing: 0.06em !important;
    color: var(--ci-ink-muted) !important;
    padding: 0.35rem 0.65rem !important;
}
.st-key-register_tabs button[data-testid="stBaseButton-primary"],
.st-key-audit_tabs button[data-testid="stBaseButton-primary"],
.st-key-register_tabs .stButton > button[kind="primary"],
.st-key-audit_tabs .stButton > button[kind="primary"] {
    color: var(--ci-ink) !important;
    background: transparent !important;
    border-color: transparent !important;
    border-bottom: 2px solid var(--ci-cobalt) !important;
}

/* Responsive adjustments */
@media (max-width: 1120px) {
    .st-key-clearance_rail div[data-testid="stHorizontalBlock"] {
        flex-wrap: wrap !important;
        gap: 0.35rem !important;
    }
    .st-key-clearance_rail div[data-testid="stColumn"] {
        flex: 0 1 auto !important;
        width: auto !important;
        min-width: max-content !important;
    }
    .ci-rail-scope { display: none; }
}
@media (max-width: 960px) {
    .block-container {
        padding-left: 0.8rem !important;
        padding-right: 0.8rem !important;
        padding-bottom: 6.5rem !important;
    }
    .st-key-clearance_rail {
        margin: 0 -0.8rem 0.8rem -0.8rem !important;
        padding: 0.35rem 0.8rem !important;
    }
    .ci-masthead { flex-direction: column; align-items: flex-start; }
    .ci-masthead-meta { text-align: left; }
    .ci-metric-row, .ci-sub-ledger { grid-template-columns: 1fr; }
    .ci-metric-cell, .ci-sub-cell { border-right: none; border-bottom: 1px solid var(--ci-border); }
    .ci-source-line { grid-template-columns: 38px minmax(0, 1fr); gap: 0.45rem; }
    .ci-serif-body { font-size: 15px; }
    .st-key-command_dock {
        min-width: calc(100vw - 16px) !important;
        padding: 0.25rem 0.3rem !important;
    }
    .st-key-command_dock .stButton > button {
        padding: 0 0.45rem !important;
        font-size: 0.62rem !important;
    }
}
</style>
"""
