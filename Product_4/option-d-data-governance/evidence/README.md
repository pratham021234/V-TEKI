# DataSentinel Evidence Directory

All artifacts in this directory were generated from actual code execution on Windows 11 / Python 3.11.6 (`2026-12-30`).

| File | Description | Key Result |
| --- | --- | --- |
| [`pytest-results.txt`](pytest-results.txt) | Verbatim pytest run across all 12 test modules (including `tests/test_security_and_privacy.py`) | **`55 passed, 0 failed, 1 warning in 16.65s`** |
| [`live-verification.json`](live-verification.json) | Live FastAPI startup on `:8014` (read-only persisted DB) and `:8015` (isolated temp SQLite full E2E workflow) | `/health` `200 ok`, `24` OpenAPI paths, `11` findings, `1` overlap suppressed, `POST /api/audit-logs` `405` |
| [`screenshots/`](screenshots/) | 8 genuine `1440×960` headless Edge CDP captures of the live Streamlit floating-dock UI against FastAPI (`:8024`) | All 8/8 pages captured (`114KB–176KB` each) |

## Live UI Screenshots (`screenshots/`)

| File | Page | Size |
| --- | --- | ---: |
| `screenshots/01-governance-overview.png` | Governance Overview (`4` sources, `27` columns, `8` high open findings, `75.0%` metadata completeness) | 140,949 B |
| `screenshots/02-data-sources.png` | Data Sources Registry & Profiles | 114,633 B |
| `screenshots/03-data-classification.png` | Data Classification Inventory & Uncertainty Flags | 137,164 B |
| `screenshots/04-governance-findings.png` | Governance Findings & Review Centre (`11` findings, `POL-001`–`POL-005`) | 135,375 B |
| `screenshots/05-human-reviews.png` | Human Reviews Queue | 136,903 B |
| `screenshots/06-remediation-workspace.png` | Remediation Workspace | 123,632 B |
| `screenshots/07-policy-library.png` | Read-only Policy Library | 115,745 B |
| `screenshots/08-audit-history.png` | Read-only PII-Safe Audit History (`39` entries) | 176,738 B |
