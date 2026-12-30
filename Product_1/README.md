# RiskRadar — Explainable Fraud Risk Investigation & Prioritization Platform

*Know which customers deserve investigation first, understand why, and give analysts verifiable evidence to make accountable decisions.*

RiskRadar is a standalone, modular-monolith fraud-risk investigation platform built for digital wallet risk operations (**FastAPI · SQLAlchemy + SQLite · Pandas · Scikit-learn · Plotly · Streamlit**). It prioritizes human review through validated ingestion, strict point-in-time feature engineering, deterministic rule scoring (`R01`–`R06`), persisted Isolation Forest comparison ranking, a 7-state investigation case workflow, and executive operational analytics.

> **Product Philosophy:** RiskRadar prioritizes human investigations. It does **not** automatically declare customers fraudulent, block accounts, treat `legacy_blocked` as confirmed fraud, or claim predictive fraud accuracy unsupported by sparse post-period labels.

---

## Table of Contents

1. [Product Identity & Business Problem](#1-product-identity--business-problem)
2. [Key Capabilities](#2-key-capabilities)
3. [Architecture](#3-architecture)
4. [Installation & Setup (Windows CMD)](#4-installation--setup-windows-cmd)
5. [Running the Application](#5-running-the-application)
6. [Core End-to-End Workflows](#6-core-end-to-end-workflows)
7. [API & Technical Reference](#7-api--technical-reference)
8. [Data & Methodology](#8-data--methodology)
9. [Testing & Verification](#9-testing--verification)
10. [Security, Reliability & Data Integrity](#10-security-reliability--data-integrity)
11. [Limitations & Responsible Use](#11-limitations--responsible-use)
12. [Reviewer Quick Start](#12-reviewer-quick-start)
13. [Project Structure](#13-project-structure)
14. [Documentation & Evidence Index](#14-documentation--evidence-index)
15. [Project Information](#15-project-information)

---

## 1. Product Identity & Business Problem

Digital wallet risk teams operate with imperfect event logs, shared family devices, sudden transaction bursts, and unreliable legacy block flags. Every morning, analysts must answer:

> *"As of now, which customers should we review first, and why?"*

| Element | Detail |
| --- | --- |
| **Target Users** | **Risk Analysts** (triage queues, inspect evidence, manage assigned cases, record human decisions) and **Risk Administrators** (run ingestion, batch scoring, model training, inspect quarantine & audit logs, reassign/reopen cases) |
| **Core Differentiators** | Strict `< as_of` temporal isolation · Central versioned `R01`–`R06` reason registry · Persisted SHA-256-verified Isolation Forest comparison with honest in-sample disclosure · Controlled 7-state case workflow with immutable note revisions and horizontal RBAC · Dual SLA compliance reporting (`overall` + `completed`) |

---

## 2. Key Capabilities

| Capability | What It Provides | Key Implementation |
| --- | --- | --- |
| **Synthetic Data & Quality Engine** | Deterministic generation (`seed=42`) of `customers` (300), `devices` (450), `login_events` (3,000), `transactions` (2,500), post-period `reviewed_outcomes` (40), and SHA-256 `dataset_manifest.json` (`6,506` raw rows with controlled imperfections) | `scripts/generate_data.py`, `app/services/validation_service.py` |
| **Idempotent Ingestion & Quarantine** | Dependency-ordered normalization, Decimal parsing, deduplication (`85` dupes skipped), traceable quarantine (`131` invalid rows with raw payload & reason codes), and safe repeat runs (`0` new inserts) | `app/services/ingestion_service.py`, `quarantine_service.py` |
| **Point-in-Time Features (`features-v1.0`)** | 12 versioned behavioural features obeying `lower_boundary <= ts < as_of` (UTC), distinguishing `no_activity` from verified zero activity | `app/services/feature_registry.py`, `feature_service.py` |
| **Explainable Risk Scoring (`R01`–`R06`)** | Deterministic 0–100 integer prioritization index capped at 100, event-level evidence, revision-preserving snapshots, and `0`-point safeguards for shared device alone and `legacy_blocked` | `app/services/reason_registry.py`, `risk_engine.py` |
| **Isolation Forest Comparison** | Persisted `isolation-forest-v1.0` (`n_estimators=200, contamination=0.05, random_state=42`) inside `data/models/`, Top-20 overlap (`15/25 = 60.0%`), Spearman (`0.6093`), disagreement explorer | `app/services/anomaly_service.py`, `app/ui/model_comparison.py` |
| **Enterprise Case Management** | 7-state lifecycle (`OPEN` → `CLOSED` + Admin reopen), optimistic locking (`version_number`), duplicate-active-case safeguard (`409`), immutable note revisions, validated SHA-256 evidence, append-only human decisions (`CONFIRMED_FRAUD` excluded), calendar-hour UTC SLAs, horizontal RBAC | `app/models/case.py`, `app/services/case_service.py`, `app/ui/cases.py` |
| **Executive Intelligence & Analytics** | 9 live Streamlit screens with 8 KPIs (`unassessed` separated from `low`), deduplicated risk trends, reason-code frequencies, dual SLA metrics, synchronized filters, public methodology page, and RBAC-scoped activity feed | `app/services/analytics_service.py`, `app/ui/dashboard.py`, `app/ui/analytics.py` |

---

## 3. Architecture

RiskRadar is a **modular monolith**: one FastAPI backend, one Streamlit presentation layer (zero direct DB or ML imports), one SQLite database (**24 tables**, `PRAGMA foreign_keys=1`), and one controlled local artifact directory (`data/models/`).

```mermaid
flowchart TD
    UI["Streamlit UI (app/ui/* — 9 Live Screens)<br/>HTTP Client Only · Zero Scoring Logic"]
    API["FastAPI REST API (/api/v1 — 70 OpenAPI Paths)<br/>HMAC Bearer Auth · RBAC · Pydantic v2"]
    SVC["Service Layer (app/services/*)<br/>Ingestion · 12 Features · Rules R01–R06 · Isolation Forest<br/>7-State Cases · Analytics · Audit"]
    DB["SQLite (data/riskradar.db — 24 Tables)<br/>Foreign Keys ON · WAL · Unique Constraints"]
    ART["Artifact Store (data/models/*.joblib)<br/>SHA-256 Verified · Path-Escape Blocked"]

    UI -->|"HTTP JSON + Bearer Token + X-Request-ID"| API
    API --> SVC
    SVC --> DB
    SVC --> ART
```

Full schema and data-flow diagrams: [`docs/architecture.md`](docs/architecture.md).

| Layer | Technology | Role |
| --- | --- | --- |
| Language | Python 3.11 | Runtime |
| API | FastAPI 0.115.6 + Uvicorn 0.34.0 + Pydantic 2.10.4 | Versioned REST API, validation, OpenAPI |
| Persistence | SQLAlchemy 2.0.36 + SQLite | Relational ORM, unique constraints, FKs |
| Analytics & ML | Pandas 2.2.3, NumPy 2.1.3, Scikit-learn 1.6.0, SciPy 1.14.1, Joblib 1.6.0 | Data processing, Isolation Forest, Spearman |
| UI & Charts | Streamlit 1.41.1 + Plotly 5.24.1 + HTTPX 0.28.1 | 9-screen investigation workspace |
| Testing | Pytest 8.3.4 + pytest-cov 6.0.0 | Automated unit, integration, challenge, UI tests |

---

## 4. Installation & Setup (Windows CMD)

### Prerequisites
- Windows 11 (compatible with Windows/Linux/macOS)
- Python **3.11.x**
- Two terminal windows (backend + frontend)

### Verified Setup Sequence

```cmd
cd /d D:\Projects\V-TEKI\Product_1
python -m venv .venv
.venv\Scripts\activate
python -m pip install -r requirements.txt
copy .env.example .env
python scripts\generate_data.py --seed 42
python -m app.database.init_db
python scripts\run_ingestion.py
```

*Note:* `generate_data.py` includes a safe overwrite guard (`--overwrite` required to replace existing CSVs). Re-running `python scripts\run_ingestion.py` skips existing rows and inserts `0` duplicates.

### Troubleshooting
- **Port already in use (`8000` or `8501`):** Stop the prior process or pass `--port <free_port>` (updating `API_BASE_URL` in `.env` if changing FastAPI's port).
- **Dashboard shows "API Unreachable":** Ensure `uvicorn app.main:app` is running and `GET http://127.0.0.1:8000/api/v1/health` returns `200 ok`.
- **Existing CSV overwrite blocked:** Remove or pass `--overwrite` only when intentionally regenerating `data/raw/`.
- **No model trained on fresh DB:** Sign in as `admin` and call `POST /api/v1/anomaly/train` after generating features and risk snapshots.

---

## 5. Running the Application

**Terminal 1 — FastAPI Backend:**

```cmd
cd /d D:\Projects\V-TEKI\Product_1
.venv\Scripts\activate
uvicorn app.main:app --host 127.0.0.1 --port 8000
```

**Terminal 2 — Streamlit Dashboard:**

```cmd
cd /d D:\Projects\V-TEKI\Product_1
.venv\Scripts\activate
streamlit run app\ui\dashboard.py
```

| Endpoint / Screen | Local URL |
| --- | --- |
| Streamlit Investigation Dashboard | `http://127.0.0.1:8501` |
| FastAPI Base URL | `http://127.0.0.1:8000` |
| Interactive Swagger / OpenAPI Docs | `http://127.0.0.1:8000/docs` |
| Health Check | `http://127.0.0.1:8000/api/v1/health` |

Local seeded accounts (`admin`, `analyst`, `analyst2`) are created by `python -m app.database.init_db`. Passwords are **not** published in documentation — read or override `DEMO_ADMIN_PASSWORD` and `DEMO_ANALYST_PASSWORD` in your local `.env` (template: [`.env.example`](.env.example)).

---

## 6. Core End-to-End Workflows

1. **Generate & Ingest (`seed=42`):** `6,506` raw CSV rows → `6,290` clean inserted (`300` customers, `450` devices, `3,000` logins, `2,500` transactions, `40` post-period reviews), `146` normalized, `85` duplicates skipped, `131` quarantined. Repeat ingestion inserts `0`.
2. **Feature Generation & Rule Scoring:** `POST /api/v1/features/batch` → `POST /api/v1/risk/score/batch` (`as_of = 2026-10-31T23:59:59Z`) yields `288` assessed (`253` low, `21` medium, `4` high, `10` critical) and `12` unassessed (`no_activity`).
3. **Isolation Forest Training & Comparison:** `POST /api/v1/anomaly/train` → `POST /api/v1/anomaly/score/batch` → `GET /api/v1/anomaly/comparison?as_of=2026-10-31T23:59:59Z&top_k=20` compares rules vs `isolation-forest-v1.0` across the exact same `288` active customers (`15` flagged, `15/25 = 60.0%` overlap, Spearman `0.6093`).
4. **Investigation & Human Decision:** Open a customer from Queue or Customer Investigation → launch an enterprise case preserving immutable snapshots → attach validated evidence (SHA-256) & notes (immutable revisions) → record a human decision → transition `OPEN → IN_PROGRESS → RESOLVED → CLOSED` (Admin-only reopen).

Step-by-step UI instructions: [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md).

---

## 7. API & Technical Reference

All **70 OpenAPI paths** live under `/api/v1` (except `/`, `/health`, `/docs`, `/openapi.json`), propagate `X-Request-ID`, and return consistent sanitized error JSON (`{"error": {"code", "message", "details"}}`).

| Group | Paths | Key Endpoints |
| --- | ---: | --- |
| Root, Health & Auth | 5 | `GET /api/v1/health`, `POST /api/v1/auth/login`, `GET /api/v1/auth/me` |
| Ingestion & Quality | 7 | `POST /ingestion/run` *(Admin)*, `GET /ingestion/{runs,quality,manifest,quarantine}` |
| Customers & Features | 9 | `GET /customers/{id}/{activity,devices}`, `GET /features/registry`, `POST /features/{generate,batch}` |
| Risk Scoring | 9 | `GET /risk/{registry,methodology,queue}`, `POST /risk/{score,score/batch,compare}`, `GET /risk/{id}/{explanation,history}` |
| Isolation Forest | 8 | `POST /anomaly/{train,score,score/batch}`, `GET /anomaly/{models,queue,comparison}`, `GET /anomaly/{id}/{explanation,history}` |
| Case Management | 20 | `POST/GET /cases`, `GET/PATCH /cases/{id}`, `POST /cases/{id}/{transition,reopen,assign,unassign}`, notes/revisions, evidence, decisions, timeline, queues, SLA, workload |
| Legacy Investigations | 3 | `GET/POST /investigations`, `GET/PATCH /investigations/{id}`, `GET /investigations/{id}/history` |
| Analytics & Audit | 9 | `GET /analytics/{overview,risk-distribution,risk-reasons,investigations,sla,activity,methodology}`, `GET /audit-logs` *(Admin)*, `GET /reviewed-outcomes` |

Full technical reference & error schema: [`docs/TECHNICAL_REFERENCE.md`](docs/TECHNICAL_REFERENCE.md) · [`docs/CASE_API_REFERENCE.md`](docs/CASE_API_REFERENCE.md).

---

## 8. Data & Methodology

- **Data periods:** Sep 1–Oct 31, 2026 event data; Nov 2026 post-period `reviewed_outcomes` (strictly isolated from features, rules, and training).
- **Point-in-time rule:** `lower_boundary <= event_timestamp < as_of` (UTC). Exact `as_of` events are excluded.
- **Deterministic scoring (`R01`–`R06`):** `R01` Failed logins 24h `>= 5` (+20), `R02` Top-ups 1h `>= 3` (+15), `R03` New device + failed login + high-value spend sequence (+25), `R04` 24h top-up amount `>= 1,000,000 IDR` (+15), `R05` Rapid txns 10m `>= 3` (+15), `R06` Shared device with `>= 1` other rule (+10). Capped at `100`.
- **Isolation Forest (`isolation-forest-v1.0`):** `n_estimators=200, contamination=0.05, random_state=42`, `StandardScaler`, 10 numeric features (`if-features-v1.0`), **in-sample descriptive ranking** on the 288 active customers.

Details: [`docs/scoring_methodology.md`](docs/scoring_methodology.md) · [`docs/ANALYTICS_DEFINITIONS.md`](docs/ANALYTICS_DEFINITIONS.md) · [`docs/TEMPORAL_CORRECTNESS.md`](docs/TEMPORAL_CORRECTNESS.md).

---

## 9. Testing & Verification

```cmd
.venv\Scripts\python.exe -m pytest -v --tb=short
```

Latest complete executed result ([`evidence/test-results.txt`](evidence/test-results.txt), UTF-8):

- **`140 passed, 0 failed, 0 skipped, 0 errors, 1 warning in 521.18s (0:08:41)`**
- Covers foundation, data generation, normalization, validation, idempotent ingestion, quarantine, temporal leakage, unknown customers, `R01`–`R06` scoring, Isolation Forest checksum/path/temporal checks, all 52 Prompt 07 case scenarios (incl. dual-session optimistic concurrency & rollback atomicity), Prompt 08 analytics/SLA sub-second boundaries, RBAC, and Streamlit `AppTest`.
- Warning: pre-existing third-party `starlette/testclient.py:40` `anyio.abc.BlockingPortal` `DeprecationWarning`.

Details: [`docs/TESTING_AND_VALIDATION.md`](docs/TESTING_AND_VALIDATION.md).

---

## 10. Security, Reliability & Data Integrity

- **Auth & RBAC:** PBKDF2-HMAC-SHA256 salted hashes (120k iterations), HMAC-SHA256 bearer tokens with expiry, backend-enforced `admin`/`analyst` roles, horizontal case isolation (`403 case_access_denied`), sensitive note/evidence redaction, and role-scoped `/analytics/activity`.
- **Integrity & Safety:** Parameterized SQLAlchemy queries, `PRAGMA foreign_keys=1`, optimistic locking (`version_number`), atomic rollback wrappers, SHA-256 evidence hashes, path-traversal refusal + SHA-256 artifact check on `data/models/`, secret redaction in logs/metadata, and sanitized error responses.

Full matrix: [`docs/security.md`](docs/security.md).

---

## 11. Limitations & Responsible Use

1. Synthetic dataset (`seed=42`) — not representative of real fraud prevalence.
2. Sparse post-period `reviewed_outcomes` (`40` rows) — no predictive accuracy/recall/F1 claims.
3. Isolation Forest metrics reflect **in-sample descriptive ranking** on the `288` training customers (not out-of-sample validation).
4. SLA uses elapsed calendar hours (UTC) without a regional holiday calendar or pause on `PENDING_INFORMATION`/reopens.
5. No live payment rails, streaming ingestion, automatic blocking, or binary uploads.
6. Live PNG screenshots captured via headless Edge CDP on `2026-12-30` (`RR-29`: `PASS`; see [`evidence/screenshots/README.md`](evidence/screenshots/README.md)).

Full details: [`docs/LIMITATIONS_AND_ASSUMPTIONS.md`](docs/LIMITATIONS_AND_ASSUMPTIONS.md).

---

## 12. Reviewer Quick Start

1. Run setup & start both servers (Sections 4–5).
2. Check `http://127.0.0.1:8000/api/v1/health` (`200 ok`) and `/docs`.
3. Open `http://127.0.0.1:8501`, browse **Methodology & Limitations** (public), then sign in as `admin` (password in `.env`).
4. Follow the timed 5–7 minute script in [`docs/REVIEWER_DEMO_GUIDE.md`](docs/REVIEWER_DEMO_GUIDE.md).
5. Run `.venv\Scripts\python.exe -m pytest -v --tb=short` and inspect [`evidence/EVIDENCE_INDEX.md`](evidence/EVIDENCE_INDEX.md).

---

## 13. Project Structure

```text
Product_1/
├── app/
│   ├── api/routes/      # 10 routers (70 OpenAPI paths)
│   ├── core/            # config, constants, exceptions, logging, security
│   ├── database/        # base, connection, init_db
│   ├── models/          # 24 SQLAlchemy tables
│   ├── schemas/         # Pydantic v2 contracts
│   ├── services/        # ingestion, normalization, validation, quarantine, features, rules, anomaly, cases, analytics, audit
│   ├── ui/              # 9 Streamlit screens + api_client + theme
│   └── main.py          # FastAPI entrypoint
├── data/                # raw/, processed/, quarantine/, models/ (gitignored), riskradar.db
├── docs/                # Complete product documentation & audit reports
├── evidence/            # Real JSON/TXT/MD execution evidence, prompt08/, screenshots/
├── scripts/             # generate_data.py, run_ingestion.py, generate_*_evidence.py
├── tests/               # unit/, integration/, challenge/ (140 tests)
├── .env.example
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## 14. Documentation & Evidence Index

- [`docs/FINAL_ACCEPTANCE_CHECKLIST.md`](docs/FINAL_ACCEPTANCE_CHECKLIST.md) — `RR-01`–`RR-19` matrix, 12-item tracker, submission gates
- [`docs/architecture.md`](docs/architecture.md) · [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) · [`docs/TECHNICAL_REFERENCE.md`](docs/TECHNICAL_REFERENCE.md)
- [`docs/scoring_methodology.md`](docs/scoring_methodology.md) · [`docs/ANALYTICS_DEFINITIONS.md`](docs/ANALYTICS_DEFINITIONS.md) · [`docs/security.md`](docs/security.md)
- [`docs/TESTING_AND_VALIDATION.md`](docs/TESTING_AND_VALIDATION.md) · [`docs/LIMITATIONS_AND_ASSUMPTIONS.md`](docs/LIMITATIONS_AND_ASSUMPTIONS.md) · [`docs/REVIEWER_DEMO_GUIDE.md`](docs/REVIEWER_DEMO_GUIDE.md)
- [`evidence/EVIDENCE_INDEX.md`](evidence/EVIDENCE_INDEX.md) · [`evidence/execution-report.md`](evidence/execution-report.md) · [`evidence/test-results.txt`](evidence/test-results.txt)

---

## 15. Project Information

RiskRadar is **Product 01 (Option A · Fraud & Risk Intelligence)** of the V-TEKI Enterprise Intelligence assessment (`D:\Projects\V-TEKI\Product_1`). No external license file is present in the repository root.
