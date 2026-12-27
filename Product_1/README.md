# RiskRadar — Explainable Fraud Risk Investigation & Prioritization Platform

> **Product 01 · Option A (Fraud & Risk Intelligence)** — V-TEKI Enterprise Intelligence Assessment  
> *Know which customers deserve investigation first, understand why, and give analysts the evidence to make informed decisions.*

## 1. Product Overview

RiskRadar is an enterprise-style, reproducible, modular-monolith risk investigation platform built with **FastAPI**, **SQLAlchemy + SQLite**, **Pandas**, **Scikit-learn (Isolation Forest)**, **Plotly**, and **Streamlit**.

## 2. Business Problem

A digital wallet risk team faces hundreds of customers, messy event logs, shared devices, rapid velocity bursts, and unreliable historical fraud flags. Every morning, analysts must answer:

> *"As of now, which customers should we review first, and why?"*

RiskRadar prioritizes human investigations. It does **not** automatically declare customers fraudulent, block accounts, treat `legacy_blocked` as confirmed fraud, or claim fraud-detection accuracy unsupported by sparse post-period labels.

## 3. Key Capabilities

- **Synthetic Data & Quality Engine (`seed=42`)**: Reproducible generation of `customers.csv` (300), `devices.csv` (450), `login_events.csv` (3,000), `transactions.csv` (2,500), post-period `reviewed_outcomes.csv` (40), and SHA-256 `dataset_manifest.json` (`6,506` raw rows including duplicates, missing IDs, casing/whitespace issues, mixed/invalid timestamps, invalid amounts/enums, shared devices, and `legacy_blocked` flags).
- **Normalization, Validation & Quarantine**: Idempotent ingestion (`ING-001`: `6,290` inserted, `146` normalized, `85` duplicates skipped, `131` quarantined; `ING-002`: `0` new inserts, `0` new quarantine rows) with traceable reason codes and raw payloads.
- **Point-in-Time Feature Engineering (`features-v1.0`)**: 12 documented features strictly enforcing `lower_boundary <= event_timestamp < as_of` (UTC), excluding post-period `reviewed_outcomes`, and separating `no_activity` / `limited_history` from verified zero activity.
- **Explainable Rule Scoring (`R01`–`R06`, `risk-rules-v1.0` / `risk-rules-v1.0-p05`)**: Deterministic 0–100 integer score capped at 100, central reason registry, event-level evidence, revision-preserving snapshots, and safeguards (shared device alone = 0 pts, `legacy_blocked` alone = 0 pts).
- **Isolation Forest & Model Comparison (`isolation-forest-v1.0`)**: Persisted `IsolationForest(n_estimators=200, contamination=0.05, random_state=42)` + `StandardScaler` inside `data/models/` with SHA-256 integrity checks, Top-20 overlap (`|A∩B|/|A∪B|`), Spearman rank correlation, disagreement analysis, and explicit **in-sample evaluation disclosure**.
- **Enterprise Case Management (`/api/v1/cases`)**: 7-state controlled lifecycle (`OPEN` → `IN_PROGRESS` → `PENDING_INFORMATION` → `ESCALATED` → `PENDING_REVIEW` → `RESOLVED` → `CLOSED` + Admin-only reopen), optimistic concurrency locking (`version_number`), duplicate-active-case safeguard, immutable notes with revision chains, validated SHA-256 structured evidence, append-only human decisions (`CONFIRMED_FRAUD` excluded), calendar-hour UTC SLA tracking, workload queues, and horizontal RBAC.
- **Executive Intelligence Dashboard & Analytics (`/api/v1/analytics/*`)**: 9 live Streamlit screens with 8 executive KPIs, `unassessed` separated from `low`, deduplicated risk trends, reason-code analytics, dual SLA metrics (`completed_sla_compliance_pct` + `overall_sla_compliance_pct`), synchronized filters, live methodology page, and RBAC-scoped activity feed.
- **Security & RBAC**: PBKDF2-HMAC-SHA256 salted password hashes, HMAC-SHA256 signed bearer tokens, backend-enforced `admin` vs `analyst` roles (incl. horizontal case isolation), sanitized errors, parameterized SQLAlchemy queries, and append-only `audit_logs`.

## 4. Architecture

```text
Streamlit UI (app/ui/* — 9 screens)
        │  HTTP JSON + Bearer Token + X-Request-ID
        ▼
FastAPI Backend (/api/v1 — 8 domain routers)
        │  Pydantic Validation + RBAC Dependencies
        ▼
Service Layer (app/services/*)
        │  Ingestion · Features · Rules (R01–R06) · Isolation Forest · Cases · Analytics · Audit
        ▼
SQLite Persistence (data/riskradar.db — 24 tables, PRAGMA foreign_keys=1)
        + Controlled Model Artifacts (data/models/*.joblib, SHA-256 verified)
```

The Streamlit frontend never accesses SQLite directly or calculates risk/SLA metrics client-side.

## 5. Technology Stack

Python 3.11 · FastAPI · Uvicorn · SQLAlchemy 2.x · SQLite · Pydantic 2.x · Pandas · NumPy · Scikit-learn · SciPy · Joblib · Plotly · Streamlit · HTTPX · Pytest

## 6. Repository Structure

```text
Product_1/
├── app/
│   ├── api/routes/      # auth, health, ingestion, customers, features, risk, anomaly, cases, investigations, analytics
│   ├── core/            # config, constants, exceptions, logging, security
│   ├── database/        # base, connection (PRAGMA foreign_keys=1), init_db
│   ├── models/          # 24 SQLAlchemy tables (incl. Prompt 06 anomaly & Prompt 07 case tables)
│   ├── schemas/         # Pydantic request/response contracts
│   ├── services/        # ingestion, normalization, validation, features, reason_registry, risk_engine, anomaly, cases, analytics, audit
│   ├── ui/              # 9 Streamlit screens + api_client + theme
│   └── main.py          # FastAPI entrypoint
├── data/                # raw/, processed/, quarantine/, models/ (gitignored artifact), riskradar.db
├── docs/                # Architecture, methodology, API reference, demo guide, audit reports, FINAL_ACCEPTANCE_CHECKLIST.md
├── evidence/            # Executed JSON/TXT/MD evidence, prompt08/, screenshots/
├── scripts/             # generate_data.py, run_ingestion.py, generate_*_evidence.py
├── tests/               # unit/, integration/, challenge/ (140 tests)
├── .env.example
├── pytest.ini
├── requirements.txt
└── README.md
```

## 7. Prerequisites

- Windows 11 (or compatible Windows/Linux/macOS environment)
- Python 3.11.x
- Two terminal windows (one for FastAPI, one for Streamlit)

## 8. Windows CMD Setup

```cmd
cd /d D:\Projects\V-TEKI\Product_1
python -m venv .venv
.venv\Scripts\activate
```

## 9. Dependency Installation

```cmd
python -m pip install -r requirements.txt
```

## 10. Environment Configuration

Copy `.env.example` to `.env` if you want custom overrides (safe local defaults work out of the box):

```cmd
copy .env.example .env
```

Required/supported variables in `.env.example`: `APP_NAME`, `APP_ENV`, `DATABASE_URL`, `API_HOST`, `API_PORT`, `API_BASE_URL`, `RANDOM_SEED`, `RISK_METHOD_VERSION`, `FEATURE_VERSION`, `AUTH_SECRET_KEY`, `TOKEN_TTL_MINUTES`, `LOG_LEVEL`, `ALLOWED_ORIGINS`, `RAW_DATA_DIR`, `QUARANTINE_EXPORT_DIR`, `PROCESSED_DATA_DIR`, `HIGH_VALUE_TX_THRESHOLD`, `HIGH_TOPUP_24H_THRESHOLD`, `ANOMALY_MIN_SAMPLES`, `DEMO_ADMIN_PASSWORD`, `DEMO_ANALYST_PASSWORD`.

## 11. Synthetic Dataset Generation

```cmd
python scripts\generate_data.py --seed 42
```

Use `--overwrite` only when intentionally regenerating existing raw CSV files (safe overwrite guard prevents accidental replacement).

## 12. Database Initialization

```cmd
python -m app.database.init_db
```

Creates all 24 tables non-destructively, records `schema_metadata`, and idempotently seeds demo accounts.

## 13. Ingestion

```cmd
python scripts\run_ingestion.py
```

Running `python scripts\run_ingestion.py` a second time skips existing valid rows and records `0` new inserts and `0` new quarantine rows.

## 14. Feature Engineering & Risk Assessment

Trigger point-in-time feature generation and rule-based scoring as **Admin** via Swagger UI (`/docs`) or authenticated HTTP requests:

- `POST /api/v1/features/batch` with `{"as_of": "2026-10-31T23:59:59Z"}`
- `POST /api/v1/risk/score/batch` with `{"as_of": "2026-10-31T23:59:59Z"}`

## 15. Isolation Forest Training, Inference & Comparison

- `POST /api/v1/anomaly/train` *(Admin)* — trains and saves SHA-256-verified artifact in `data/models/`.
- `POST /api/v1/anomaly/score/batch` *(Admin)* — infers and persists `anomaly_results`.
- `GET /api/v1/anomaly/comparison?as_of=2026-10-31T23:59:59Z&top_k=20` *(read-only)* — compares persisted rules vs Isolation Forest on the exact same 288 active customers.

## 16. Starting FastAPI

```cmd
cd /d D:\Projects\V-TEKI\Product_1
.venv\Scripts\activate
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## 17. Starting Streamlit (Second Terminal)

```cmd
cd /d D:\Projects\V-TEKI\Product_1
.venv\Scripts\activate
streamlit run app\ui\dashboard.py
```

- **Dashboard UI:** `http://127.0.0.1:8501`
- **API Base:** `http://127.0.0.1:8000`
- **Swagger / OpenAPI:** `http://127.0.0.1:8000/docs`
- **Health Check:** `http://127.0.0.1:8000/api/v1/health`

## 18. API Documentation & Endpoint Overview (`/api/v1`)

- **Health & Auth:** `GET /health`, `POST /auth/login`, `GET /auth/me`
- **Ingestion:** `POST /ingestion/run` *(Admin)*, `GET /ingestion/runs`, `GET /ingestion/runs/{run_id}`, `GET /ingestion/quarantine` *(Admin)*, `GET /ingestion/quarantine/{record_id}` *(Admin)*, `GET /ingestion/quality`, `GET /ingestion/manifest`
- **Customers & Features:** `GET /customers`, `GET /customers/{id}`, `GET /customers/{id}/activity`, `GET /customers/{id}/devices`, `GET /features/registry`, `POST /features/generate`, `POST /features/batch` *(Admin)*, `GET /features/{id}`, `GET /features/{id}/history`
- **Risk Scoring:** `GET /risk/methodology`, `GET /risk/registry`, `POST /risk/score` *(Admin)*, `POST /risk/score/batch` *(Admin)*, `GET /risk/queue`, `GET /risk/customers/{id}`, `GET /risk/{id}/explanation`, `GET /risk/{id}/history`, `POST /risk/compare`
- **Anomaly & Comparison:** `POST /anomaly/train` *(Admin)*, `GET /anomaly/models`, `POST /anomaly/score` *(Admin)*, `POST /anomaly/score/batch` *(Admin)*, `GET /anomaly/queue`, `GET /anomaly/comparison`, `GET /anomaly/{id}/explanation`, `GET /anomaly/{id}/history`
- **Case Management (Prompt 07):** `POST/GET /cases`, `GET/PATCH /cases/{id}`, `POST /cases/{id}/transition`, `POST /cases/{id}/reopen` *(Admin)*, `POST /cases/{id}/assign`, `POST /cases/{id}/unassign`, `GET /cases/{id}/assignments`, `POST/GET /cases/{id}/notes`, `POST /cases/{id}/notes/{note_id}/corrections`, `POST/GET /cases/{id}/evidence`, `GET /cases/{id}/evidence/{eid}`, `POST/GET /cases/{id}/decisions`, `GET /cases/{id}/timeline`, `GET /cases/dashboard/summary`, `GET /cases/sla/summary`, `GET /cases/workload`, `GET /cases/users`, `GET /cases/queues/{my,unassigned,team}` *(plus preserved legacy `/investigations`)*
- **Analytics & Audit:** `GET /analytics/overview`, `GET /analytics/risk-distribution`, `GET /analytics/risk-reasons`, `GET /analytics/investigations`, `GET /analytics/sla`, `GET /analytics/activity`, `GET /analytics/methodology`, `GET /audit-logs` *(Admin)*, `GET /reviewed-outcomes`

## 19. Demo Users & Roles

Local seeded accounts are created by `python -m app.database.init_db`. Configure or view local demo passwords strictly via your `.env` / `.env.example` variables (`DEMO_ADMIN_PASSWORD`, `DEMO_ANALYST_PASSWORD`) — passwords are not hardcoded in documentation.

| Username | Role | Permissions |
| --- | --- | --- |
| `admin` | `admin` | Full operational, ingestion, scoring, model training, case reassignment/reopen, and audit-log access |
| `analyst` | `analyst` | Read queues/customers/analytics/models, open/work own or unassigned cases, record human decisions; blocked (`403`) on Admin actions & other analysts' assigned cases |
| `analyst2` | `analyst` | Second analyst identity for horizontal RBAC isolation checks |

## 20. End-to-End Reviewer Workflow

See [`docs/REVIEWER_DEMO_GUIDE.md`](docs/REVIEWER_DEMO_GUIDE.md) for the timed 5-minute walkthrough covering all 9 Streamlit pages.

## 21. Running Automated Tests

```cmd
.venv\Scripts\python.exe -m pytest -v --tb=short
```

Latest complete suite result (saved UTF-8 in `evidence/test-results.txt`): **`140 passed, 0 failed, 0 skipped, 1 warning`** (pre-existing `starlette`/`anyio` deprecation warning).

## 22. Evidence Directory Guide

- `evidence/execution-report.md`, `evidence/final-environment-report.json`, `evidence/test-results.txt`
- `evidence/ingestion-results.json`, `evidence/ingestion-idempotency.json`, `evidence/data-quality-report.json`, `evidence/quarantine-summary.json`
- `evidence/feature-*.json`, `evidence/temporal-leakage-check.json`
- `evidence/risk-*.json`, `evidence/anomaly-*.json`, `evidence/model-comparison*.json`, `evidence/model-disagreement-analysis.json`
- `evidence/case-*.json`, `evidence/prompt08/*.json`
- `evidence/persistence-check.txt`, `evidence/failure-cases.md`, `evidence/screenshots/`

## 23. Security & Responsible-Use Notes

- Replace `AUTH_SECRET_KEY` and demo passwords outside local assessment usage.
- Backend enforces RBAC, parameterized SQLAlchemy queries, sanitized error envelopes, path-escape guards on `data/models/`, SHA-256 artifact checksums, and secret-redacted logging/metadata.
- Risk scores and Isolation Forest anomaly scores are investigation prioritization indices, **not** fraud probabilities. Post-period `reviewed_outcomes` are never used in scoring or training.

## 24. Known Limitations

1. Synthetic dataset (`seed=42`) — not representative of real-world fraud prevalence.
2. Sparse post-period `reviewed_outcomes` (40 rows) — precision/recall/accuracy claims would be misleading.
3. Isolation Forest metrics reflect **in-sample descriptive ranking** on the 288 active training customers (not out-of-sample validation).
4. Elapsed calendar-hour UTC SLA targets (no regional business-holiday calendar).
5. No real-time streaming, external payment integrations, automatic account blocking, or binary file uploads.
6. Pre-existing third-party `starlette`/`anyio` `BlockingPortal` `DeprecationWarning`.
