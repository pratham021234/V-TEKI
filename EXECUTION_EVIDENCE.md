# V-TEKI AI Solution Engineer Assessment 2027 — Execution Evidence

**Verification Date:** 2026-12-30  
**Host OS:** Windows 11 (`win32`, AMD64), PowerShell 5.1  
**Python Runtime:** Python `3.11.6` (separate `.venv` inside each of the four projects)  
**Browser Capture:** Microsoft Edge (`msedge.exe --headless=new`) via Chrome DevTools Protocol (CDP), `1440×960` viewport

> All metrics, test outputs, API responses, integrity checks, and PNG screenshots referenced below were produced from **actual execution** on `2026-12-30` (plus preserved prior stage evidence inside each project's `evidence/` directory). Nothing was fabricated.

---

## 1. Automated Test Execution Summary

| Option | Project | Exact Command | Collected | Actual Result | Duration |
| --- | --- | --- | ---: | --- | --- |
| **A** | RiskRadar (`Product_1`) | `.\.venv\Scripts\python.exe -m pytest -v --tb=short` (parallel run) then `.\.venv\Scripts\python.exe -m pytest tests/integration/test_dashboard_ui_prompt08.py -v --tb=short` (standalone rerun) | 140 | **139 passed, 1 timeout** under parallel CPU load (`AppTest` 20s limit); standalone UI rerun: **3 passed, 0 failed** (**140/140 verified**) | `531.93s` + `11.95s` |
| **B** | RegIntel (`Product_2/option-b-regulatory-docs`) | `.\.venv\Scripts\python.exe -m pytest tests -v --tb=short` | 127 | **127 passed, 0 failed, 1 warning** | `1062.68s` |
| **C** | WorkFlowGuard (`Product_3/option-c-agentic-workforce`) | `.\.venv\Scripts\python.exe -m pytest tests -v --tb=short` + post-edit `pytest tests/test_request_api.py tests/test_policy_api.py -v --tb=short` | 286 | **286 passed, 0 failed, 1 warning** (+ post-edit **5 passed, 1 warning**) | `842.30s` + `74.56s` |
| **D** | DataSentinel (`Product_4/option-d-data-governance`) | `.\.venv\Scripts\python.exe -m pytest tests -v --tb=short` | 55 | **55 passed, 0 failed, 1 warning** (50 existing + 5 new security/privacy tests) | `16.65s` |
| **Total** | **All 4 options** | — | **608** | **608/608 passing** (1 pre-existing third-party Starlette warning per project) | — |

**Note on warnings:** Every project emits exactly one third-party deprecation warning from `starlette/testclient.py` (`anyio.abc.BlockingPortal` alias or `httpx` vs `httpx2`). No project source warnings or test skips occurred.

**Note on Option A timeout:** During the simultaneous 4-suite parallel run, `tests/integration/test_dashboard_ui_prompt08.py::test_overview_renders_and_data_quality_nav_button_works` hit Streamlit `AppTest`'s `default_timeout=20` seconds. When re-run standalone with zero competing pytest suites (and zero edits to the test or code), all 3 tests in `test_dashboard_ui_prompt08.py` passed in `11.95s`.

**Note on Option C targeted re-verification:** After sanitizing `handle_validation_error` in `Product_3/option-c-agentic-workforce/app/main.py` (to strip raw `input` values from HTTP `422` validation responses), `test_request_api.py` and `test_policy_api.py` were re-executed cleanly (`5 passed, 0 failed`).

**Verbatim DataSentinel test log:** [`Product_4/option-d-data-governance/evidence/pytest-results.txt`](Product_4/option-d-data-governance/evidence/pytest-results.txt)  
**Prior baseline test logs:** [`Product_1/evidence/test-results.txt`](Product_1/evidence/test-results.txt), [`Product_2/option-b-regulatory-docs/evidence/phase-09-final-acceptance.txt`](Product_2/option-b-regulatory-docs/evidence/phase-09-final-acceptance.txt), [`Product_3/option-c-agentic-workforce/evidence/stage-10/full-regression-test-results.txt`](Product_3/option-c-agentic-workforce/evidence/stage-10/full-regression-test-results.txt).

---

## 2. SQLite Database Integrity Checks (`2026-12-30`)

Executed via Python `sqlite3` (`PRAGMA integrity_check`, `PRAGMA foreign_key_check`, table count):

| Database File | `integrity_check` | `foreign_key_check` Errors | Tables |
| --- | --- | ---: | ---: |
| `Product_1/data/riskradar.db` | `ok` | 0 | 24 |
| `Product_2/option-b-regulatory-docs/data/regintel.db` | `ok` | 0 | 15 *(9 ORM + FTS5)* |
| `Product_3/option-c-agentic-workforce/data/workflowguard.db` | `ok` | 0 | 7 |
| `Product_3/option-c-agentic-workforce/data/workflowguard_demo.db` | `ok` | 0 | 7 |
| `Product_4/option-d-data-governance/data/datasentinel.db` | `ok` | 0 | 10 |

---

## 3. Live FastAPI Startup & Endpoint Verification (`2026-12-30`)

Each backend was started via `uvicorn app.main:app` on an isolated local port, probed over HTTP, and terminated cleanly.

- **Option A — RiskRadar (`http://127.0.0.1:8011`)** — [`Product_1/evidence/live-endpoint-check-2026-12-30.json`](Product_1/evidence/live-endpoint-check-2026-12-30.json)
  - `GET /api/v1/health` → `200 ok` (`customers=300, devices=450, login_events=3000, transactions=2500, ingestion_runs=2, quarantine_records=131, risk_snapshots=1800`)
  - `GET /openapi.json` → `200` (**70 paths**)
  - `GET /api/v1/risk/methodology` → `200`
  - `GET /api/v1/analytics/methodology` → `200`
- **Option B — RegIntel (`http://127.0.0.1:8012`)** — [`Product_2/option-b-regulatory-docs/evidence/live-endpoint-check-2026-12-30.json`](Product_2/option-b-regulatory-docs/evidence/live-endpoint-check-2026-12-30.json)
  - `GET /api/v1/health` → `200 ok` (`fts5_available=true, database_connected=true`)
  - `GET /openapi.json` → `200` (**15 paths**)
  - `GET /api/v1/users/demo` → `200` (`3` identities)
  - `GET /api/v1/documents` as `USER-001` (Viewer) → `200` (**2/2** public docs)
  - `GET /api/v1/documents` as `USER-002` (Analyst) → `200` (**4/4** public+internal docs)
  - `GET /api/v1/documents` as `USER-003` (Compliance Officer) → `200` (**5/5** docs)
  - `GET /api/v1/documents/DOC-005` as `USER-001` (Viewer) → **`404`** (non-disclosing denial)
- **Option C — WorkFlowGuard (`http://127.0.0.1:8013`, `workflowguard_demo.db`)** — [`Product_3/option-c-agentic-workforce/evidence/live-endpoint-check-2026-12-30.json`](Product_3/option-c-agentic-workforce/evidence/live-endpoint-check-2026-12-30.json)
  - `GET /health` → `200 ok` (`tables_count=7`)
  - `GET /openapi.json` → `200` (**22 paths**)
  - `GET /api/requests` → `200` (**10/10** demo requests)
  - `GET /api/analytics/overview` (`X-Employee-Id: EMP-005`) → `200`
  - `GET /api/approvals/my-pending` (`X-Employee-Id: EMP-005`) → `200` (**2/2** pending)
  - `GET /api/audit/events` (`X-Employee-Id: EMP-005`) → `200` (**112** total events)
- **Option D — DataSentinel (`http://127.0.0.1:8014` read-only, `:8015` isolated E2E)** — [`Product_4/option-d-data-governance/evidence/live-verification.json`](Product_4/option-d-data-governance/evidence/live-verification.json)
  - Read-only `:8014`: `GET /health` → `200 ok` (`tables_count=10, foreign_keys_enabled=true`), `24` OpenAPI paths, `4` sources, `27` discovered columns, `27` active classifications (`INTERNAL: 15, CONFIDENTIAL: 7, REVIEW_REQUIRED: 4, RESTRICTED: 1`), `11` active findings, `2` remediations (`1 in_progress, 1 completed`), `39` audit events, `POST /api/audit-logs` → **`405`**.
  - Isolated E2E `:8015` (fresh temp SQLite): registered, scanned (`100` rows each), and classified all 4 sources; evaluated `5` policies (`11` created, `1` overlap suppressed); verified `national_id` → `NATIONAL_ID`/`RESTRICTED` (`96.0`), `order_number` → `INTERNAL_IDENTIFIER`/`INTERNAL` (`94.0`), `event_details` → `FREE_TEXT_PII`/`REVIEW_REQUIRED`; recorded review `CONFIRMED` and remediation `COMPLETED`; `31` audit events generated.

---

## 4. Security & Privacy Verification (`2026-12-30`)

- **Static secret & unsafe-pattern scan** (Python AST/regex across `.py`, `.yaml`, `.yml`, `.json`, `.toml`, `.env*`, `.md`, excluding `.venv`/`evidence`): **0 hits** across all 4 projects for OpenAI/AWS/Google/GitHub keys, private keys, unsafe `yaml.load`, `pickle.load`, `shell=True`, wildcard CORS (`allow_origins=['*']`), `eval(`, `exec(`.
- **UI-to-backend HTTP isolation check:** **0** `sqlite3`/`sqlalchemy` imports in `Product_1/app/ui`, `Product_2/.../app/ui`, `Product_3/.../app/ui`, or `Product_4/.../dashboard` (1 docstring mention in RegIntel `api_client.py`).
- **Raw SQL interpolation check:** **0** `text(f"...")` or `execute(f"...")` hits across all 4 `app/` trees.
- **No committed `.env` files:** Verified via `git ls-files` and local directory walk — only `.env.example` templates are committed.
- **DataSentinel zero-raw-sample persistence test** (`tests/test_security_and_privacy.py`): Ran full register → scan → classify → evaluate → review → remediate → analytics → audit pipeline on a file-backed temp SQLite DB with `DEBUG` logging, then swept raw `.db` bytes, every row of all 10 tables, all API payloads, and captured logs against 300+ synthetic values (including emails embedded inside `application_logs.csv`'s `event_details` and `metadata`): **0 occurrences found**.
- **HTTP 422 sanitization:** Verified no raw `input` values are echoed in `422` validation errors for RiskRadar, RegIntel, DataSentinel, and (fixed during this audit) WorkFlowGuard.

---

## 5. Screenshot Evidence Inventory

### Option A — RiskRadar (`Product_1/evidence/screenshots/`, **9/9 new live captures, 2026-12-30**)
- `01_executive_overview.png` (`116,342 B`) — visually verified *(288 assessed, 10 critical, 4 high, 12 unassessed, 131 quarantined)*
- `02_investigation_queue.png` (`128,957 B`)
- `03_customer_investigation.png` (`131,822 B`)
- `04_case_management.png` (`103,296 B`)
- `05_data_quality_quarantine.png` (`131,656 B`)
- `06_model_comparison.png` (`127,210 B`) — visually verified *(15/25 overlap, Spearman `0.6093`, 24 disagreements)*
- `07_risk_analytics.png` (`125,570 B`)
- `08_audit_history.png` (`71,149 B`)
- `09_methodology_responsible_use.png` (`129,132 B`) — visually verified *(`risk-rules-v1.0`, `features-v1.0`, `isolation-forest-v1.0`, `R01–R06`)*

### Option B — RegIntel (`Product_2/option-b-regulatory-docs/evidence/screenshots/`, **10/10 preserved captures**)
- `01-overview.png` through `10-methodology.png` (plus 11 Chancery theme captures in `evidence/screenshots-chancery/`).

### Option C — WorkFlowGuard (`Product_3/option-c-agentic-workforce/evidence/stage-9/` & `stage-10/`, **12 preserved captures**)
- Stage 10 demo set: `demo-overview.png`, `demo-requests.png`, `demo-pending-approval.png`, `demo-completed-execution.png`, `demo-recovered-execution.png`, `demo-audit-timeline.png` (+ 6 Stage 9 captures).

### Option D — DataSentinel (`Product_4/option-d-data-governance/evidence/screenshots/`, **8/8 new live captures, 2026-12-30**)
- `01-governance-overview.png` (`140,949 B`) — visually verified *(4 sources, 27 cols, 8 high open, 75.0% metadata completeness)*
- `02-data-sources.png` (`114,633 B`)
- `03-data-classification.png` (`137,164 B`) — visually verified *(rule IDs, heuristic scores, disclaimer banner)*
- `04-governance-findings.png` (`135,375 B`) — visually verified *(11 findings incl. `POL-001` `national_id`)*
- `05-human-reviews.png` (`136,903 B`)
- `06-remediation-workspace.png` (`123,632 B`)
- `07-policy-library.png` (`115,745 B`)
- `08-audit-history.png` (`176,738 B`) — visually verified *(39 PII-safe transcript entries)*

---

## 6. Known Failures & Unverified Items

- **Known test failures:** **None** (`0` failing tests across all 608 tests).
- **Unverified / out-of-scope items:**
  - Clean blank-OS VM fresh PyPI install from scratch (verified inside existing Python 3.11.6 `.venv` environments per project).
  - Linting/type-checking tools (`ruff`, `flake8`, `mypy`) are not installed in project `.venv`s or listed in `requirements.txt` (**NOT APPLICABLE**).
  - Multi-tenant organization isolation, SSO/OIDC/MFA, TLS/WAF/rate limiting, and external cloud/LLM integrations are not implemented (assessment prototypes).
  - Candidate's exact hours spent per option (see [`AI_USAGE_NOTE.md`](AI_USAGE_NOTE.md) — **PENDING** candidate confirmation).
