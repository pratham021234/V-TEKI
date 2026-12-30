# UI Screenshots Directory (Verified Live Captures)

All **9/9** Streamlit screens below were genuinely captured on `2026-12-30` at `1440×960` against the live FastAPI backend (`:8021`) and Streamlit UI (`:8521`) using headless Microsoft Edge via Chrome DevTools Protocol (CDP), signed in as the seeded local `admin` account (password read dynamically from config; never hardcoded).

**Status of `RR-29`:** **PASS** (resolved — previously blocked due to missing `DevToolsActivePort` and Playwright/Selenium absence; resolved cleanly using headless Edge CDP).

| File | Screen | Size |
| --- | --- | ---: |
| `01_executive_overview.png` | The Radar — Executive Overview (`288` assessed, `10` critical, `4` high, `12` unassessed, `131` quarantined) | 116,342 B |
| `02_investigation_queue.png` | Investigation Queue | 128,957 B |
| `03_customer_investigation.png` | Customer Investigation Dossier | 131,822 B |
| `04_case_management.png` | Case Management Workspace | 103,296 B |
| `05_data_quality_quarantine.png` | Data Quality & Quarantine | 131,656 B |
| `06_model_comparison.png` | Rules vs Isolation Forest (`15/25 = 60.0%` overlap, Spearman `0.6093`) | 127,210 B |
| `07_risk_analytics.png` | Risk Analytics | 125,570 B |
| `08_audit_history.png` | Case History & Audit Viewer | 71,149 B |
| `09_methodology_responsible_use.png` | Methodology & Responsible Use (public registry & disclosures) | 129,132 B |

Note: `01_executive_overview.png`, `06_model_comparison.png`, and `09_methodology_responsible_use.png` were visually inspected to confirm clean layout, live persisted metrics, and zero error banners.
