# DataSentinel

### Data Governance & Privacy Intelligence

*Discover sensitive data. Understand governance risks. Make informed decisions.*

![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688?style=flat-square&logo=fastapi&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.41%2B-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![SQLAlchemy 2.x](https://img.shields.io/badge/SQLAlchemy-2.x-D71F00?style=flat-square)
![SQLite](https://img.shields.io/badge/SQLite-FK%20%2B%20WAL-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Pandas](https://img.shields.io/badge/Pandas-2.2%2B-150458?style=flat-square&logo=pandas&logoColor=white)
![Pydantic v2](https://img.shields.io/badge/Pydantic-v2-E92063?style=flat-square&logo=pydantic&logoColor=white)
![Pytest](https://img.shields.io/badge/Pytest-55%20passed-0A9EDC?style=flat-square&logo=pytest&logoColor=white)

> **Project Status:** Assessment Prototype (V-TEKI_AI Solution Engineer Assessment 2027 — Product 4, Option D). Not a production-hardened deployment or legal compliance certification system.  
> **Data Notice:** All datasets included in this repository are **100% synthetic and fictional** (generated deterministically with seed `202704`). No real personal data is used or stored.

DataSentinel connects **data source registration**, **schema & metadata discovery**, **privacy-safe aggregate profiling**, **context-aware deterministic PII classification**, **YAML-driven policy evaluation**, **human review**, **remediation tracking**, **append-only audit history**, and **live governance analytics** in a single explainable modular monolith.

- **Context-aware, not regex-blind** — distinguishes a 16-digit `national_id` (`RESTRICTED`) from a 16-digit `order_number` (`INTERNAL_IDENTIFIER`) using column naming, format ratios, and source context.
- **Honest about uncertainty** — flags ambiguous free-text fields (`event_details`, `metadata`) and generic column names (`field_01`, `field_02`) as `REVIEW_REQUIRED` rather than inventing confident labels.
- **Privacy-conscious by design** — raw cell values are inspected strictly in memory during profiling; classification, policy evaluation, findings, audit logs, and API responses never persist or expose raw samples.
- **Human-in-the-loop governance** — separates automated policy indicators from accountable human decisions (`CONFIRMED`, `FALSE_POSITIVE`, `NEEDS_MORE_INFORMATION`) and non-destructive remediation tracking.

---

## Table of Contents

- [Executive Overview](#executive-overview)
- [Why DataSentinel?](#why-datasentinel)
- [Core Capabilities](#core-capabilities)
- [System Architecture](#system-architecture)
- [Technology Stack](#technology-stack)
- [Project Structure](#project-structure)
- [Installation and Local Setup](#installation-and-local-setup)
- [Running DataSentinel](#running-datasentinel)
- [API Documentation](#api-documentation)
- [Classification Model](#classification-model)
- [Governance Finding Lifecycle](#governance-finding-lifecycle)
- [Privacy and Security Design](#privacy-and-security-design)
- [Testing and Verification](#testing-and-verification)
- [Demonstrating DataSentinel](#demonstrating-datasentinel)
- [Current Demonstration Data](#current-demonstration-data)
- [Engineering Decisions](#engineering-decisions)
- [Limitations and Future Improvements](#limitations-and-future-improvements)
- [Project Status and License](#project-status-and-license)

---

## Executive Overview

Modern organizations accumulate sensitive information across CRM exports, HR tables, commerce records, and application logs. Teams routinely face seven interconnected governance gaps:

1. **Scattered sensitive data** with no unified inventory of registered datasets.
2. **Incomplete metadata** — missing data owners, descriptions, or documented business purposes.
3. **Inconsistent classification** driven by ad-hoc scripts rather than repeatable rules.
4. **Opaque policy checks** that bury rule logic inside application code.
5. **Unverifiable access posture** where registry access declarations do not match data sensitivity.
6. **Findings without lifecycle** — alerts with no distinction between automated suspicion, human confirmation, or false-positive dismissal.
7. **Broken traceability** between discovery, policy trigger, human review, and follow-up remediation.

DataSentinel brings these steps together into one auditable workflow backed by FastAPI, SQLAlchemy 2.x, SQLite, and an enterprise Streamlit governance dashboard. It requires **no LLMs, external APIs, paid services, or API keys**.

---

## Why DataSentinel?

The table below contrasts the intended design approach of DataSentinel against simplistic discovery scripts. It describes architectural design intent, not an independently benchmarked comparison against commercial platforms.

| Generic data discovery approach | DataSentinel approach |
| --- | --- |
| Basic keyword or regex matching | Context-aware deterministic classification (column name + shape ratio + source context) |
| Detection without explanation | Explainable rationale, rule ID, detection method, and safe evidence summary |
| Binary confidence assumptions | Explicit uncertainty flags and `REVIEW_REQUIRED` sensitivity states |
| Findings without lifecycle | Persistent findings with `OPEN`, `CONFIRMED`, `FALSE_POSITIVE`, and `RESOLVED` states |
| Untracked recommendations | Dedicated remediation actions with owner, priority, due date, and completion notes |
| Limited traceability | Append-only, read-only `audit_logs` covering registrations, scans, classifications, evaluations, reviews, and remediations |
| Potentially unsafe raw-data handling | Aggregate-only profiling, zero raw-sample persistence, log redaction, and HTTP-only UI isolation |

### Signature Design Example: 16-Digit `national_id` vs. `order_number`

A naive length-based detector treats every 16-digit numeric string as a national identifier. In DataSentinel:

- **`employees.national_id` (`SRC-002` — HR Records):** `97 of 97` non-null values share a 16-digit shape. Combined with the column name `national_id` and HR source context, it is classified as **`NATIONAL_ID`** with **`RESTRICTED`** sensitivity (`96.0 / 100`, `VERY_STRONG`).
- **`orders.order_number` (`SRC-003` — E-Commerce Orders):** `100 of 100` non-null values share the exact same 16-digit shape. Because naming and e-commerce context indicate a transaction reference, a false-positive guard classifies it as **`INTERNAL_IDENTIFIER`** with **`INTERNAL`** sensitivity (`94.0 / 100`, `VERY_STRONG`) — *not* `NATIONAL_ID`.
- **Ambiguous 16-digit column (no identity or order context):** Refuses to assert `NATIONAL_ID` on digit length alone; returns **`UNKNOWN`** / **`REVIEW_REQUIRED`** (`40.0 / 100`, `requires_review=True`).

---

## Core Capabilities

### 1. Data Source Registry
- Register CSV sources located strictly inside the approved `data/` directory with server-generated IDs (`SRC-001`, `SRC-002`, ...).
- Compute and store a SHA-256 file fingerprint without storing file contents.
- Prevent duplicate registrations by normalized relative path or case-insensitive source name (`409 Conflict`).
- Preserve genuinely missing metadata (`owner`, `description`, `access_level`, `business_purpose`) as `null` — blank strings normalize to `null` rather than inventing placeholders.
- Inspect inventory, retrieve individual sources, and update mutable metadata via `PATCH`.

### 2. Metadata Discovery
- Validates CSV structure and encoding **before** parsing with Pandas: rejects empty files (`EMPTY_FILE`), invalid UTF-8 (`ENCODING_ERROR`), binary/null bytes (`MALFORMED_CSV`), missing/blank headers (`NO_COLUMNS`/`MALFORMED_CSV`), duplicate header names (`DUPLICATE_COLUMNS`), and ragged rows (`MALFORMED_CSV`).
- Reads cells as strings (`dtype=str, keep_default_na=False`) in memory to preserve exact CSV empty cells and leading zeros.
- Upserts discovered `source_columns` idempotently across repeated scans and retains full `scan_runs` history (`RUNNING`, `COMPLETED`, `FAILED`).

### 3. Data Profiling
Calculated strictly in memory in [app/services/profiler.py](app/services/profiler.py) and persisted as aggregate statistics in `column_profiles`:

- `data_type` (Pandas dtype) and `inferred_data_type` (logical type: `integer`, `decimal`, `boolean`, `date`, `datetime`, `json`, `string`, `mixed`, `empty`)
- `total_rows`, `null_count`, `non_null_count`, `null_percentage`
- `distinct_count`, `duplicate_count`, `duplicate_percentage`
- `completeness_percentage`
- `length_stats` (integer `min` / `max` character lengths only)
- `format_distribution` — counts of abstract shape categories only (e.g., `email_like_shape`, `phone_like_shape`, `digits_16`, `digits_only`, `decimal_number`, `code_or_id_shape`, `date_shape`, `iso_datetime_shape`, `json_object_shape`, `key_value_shape`, `text_with_email_shape`, `alpha_only`, `alphanumeric`, `other_text`, `empty_or_null`)

### 4. Explainable Classification
Implemented in [app/services/pii_detector.py](app/services/pii_detector.py), [app/services/sensitivity_classifier.py](app/services/sensitivity_classifier.py), and [app/services/classification_service.py](app/services/classification_service.py):

- Runs as an explicit post-scan step reading **only persisted safe `ColumnProfile` records** — never re-opening raw CSV files.
- Assigns a controlled category (`ClassificationCategory`), decoupled sensitivity level (`SensitivityLevel`), deterministic `0–100` rule score, confidence band, rule ID, human-readable rationale, `is_uncertain`, and `requires_review`.
- **Confidence scores are deterministic rule-based evidence indicators, not statistically calibrated probabilities or accuracy claims.**
- Reconciles repeated runs and rescans safely: updates unreviewed classifications in place, preserves previously reviewed classifications as inactive history (`is_active: false`), and marks removed/renamed columns inactive (`COLUMN_NOT_IN_LATEST_SCAN`).

### 5. Governance Policy Engine
Defined in [data/policies.yaml](data/policies.yaml) and evaluated by [app/services/policy_engine.py](app/services/policy_engine.py):

| Policy | Name | Scope | Severity | Enabled | Condition Summary |
| --- | --- | --- | --- | --- | --- |
| `POL-001` | Restricted data accessible to all staff | `column` | `high` | Yes | `sensitivity_level: restricted` and declared `access_level` in `[all_staff, public]` |
| `POL-002` | Missing data owner | `source` | `medium` | Yes | `owner` is missing/blank |
| `POL-003` | Missing source description | `source` | `low` | Yes | `description` is missing/blank |
| `POL-004` | Missing business purpose | `source` | `low` | Yes | `business_purpose` is missing/blank |
| `POL-005` | Sensitive data without adequate access restrictions | `column` | `high` | Yes | `sensitivity_level` in `[confidential, restricted]` and declared `access_level` not in `[restricted, confidential, privileged]` |

Key policy-engine behaviors:
- **Strict YAML validation** — rejects missing files, malformed YAML, duplicate IDs, invalid severities, unsupported condition keys, invalid scopes, and missing-field names.
- **Overlap suppression** — when `POL-001` triggers on a `(source_id, column_name)`, `POL-005` is suppressed for that exact column so duplicate alerts are avoided.
- **Honest access-control wording** — when `access_level` metadata is missing or broad, findings explicitly state that runtime IAM/ACL enforcement was **not inspected**; missing metadata means access restrictions *could not be verified*, not that unauthorized access is proven.
- **Active-finding deduplication** — enforced by a SQLite partial unique index (`uq_active_policy_finding`) on `(source_id, column_scope, policy_id) WHERE is_active = 1` (using `column_scope = "__SOURCE__"` for source-level rules).
- **Dismissed false-positive suppression** — stores a SHA-256 `evidence_fingerprint` so dismissed `FALSE_POSITIVE` findings are not silently recreated on reevaluation unless underlying evidence changes.
- **Automatic resolution** — active findings transition to `RESOLVED` (`is_active = false`) when the underlying metadata or access condition is genuinely corrected.

### 6. Human Review
Managed by [app/services/finding_service.py](app/services/finding_service.py):
- Decisions: `CONFIRMED`, `FALSE_POSITIVE`, `NEEDS_MORE_INFORMATION`.
- Automated policy assessments and human review decisions are stored and displayed separately.
- Review history is append-only in `reviews` — prior decisions are never overwritten.
- **Auth limitation:** There is no user authentication in this prototype; `reviewer` is a self-declared identifier and prominently disclosed in both the API description and UI.

### 7. Remediation Management
Managed by [app/services/remediation_service.py](app/services/remediation_service.py):
- Supports creating work items linked to non-dismissed findings (`action_type`, `assigned_to`, `description`, `priority`, optional `due_date`).
- Enforces status transitions: `OPEN` → `IN_PROGRESS` | `COMPLETED` | `CANCELLED`, and `IN_PROGRESS` → `COMPLETED` | `CANCELLED`.
- Requires non-empty `completion_notes` when marking `COMPLETED` (`422`), blocks remediation creation on dismissed `FALSE_POSITIVE` findings (`409`), and flags overdue `OPEN`/`IN_PROGRESS` items.
- **Non-destructive guarantee:** Remediation tracks governance workflow tasks only and **never modifies, redacts, or deletes source CSV files**.

### 8. Governance Analytics
Computed live from persisted SQLite records in [app/services/governance_analytics.py](app/services/governance_analytics.py):
- **Inventory:** `total_sources`, `total_discovered_columns`, `total_completed_scans`, `total_active_classifications`.
- **Sensitivity overview:** counts for `PUBLIC`, `INTERNAL`, `CONFIDENTIAL`, `RESTRICTED`, `REVIEW_REQUIRED`.
- **Findings metrics:** active, open, confirmed, false positives, needs more information, resolved, breakdowns by severity and policy.
- **Remediation metrics:** total, open, in progress, completed, cancelled, overdue.
- **Transparent operational indicators** *(explicitly not legal compliance scores)*:
  - `metadata_completeness_ratio` = populated `(owner, description, business_purpose)` fields ÷ `(total_sources × 3)`
  - `classification_review_backlog_ratio` = active `REVIEW_REQUIRED` classifications ÷ total active classifications
  - `open_high_severity_findings` = active `OPEN` findings with severity in `{'high', 'critical'}`
  - `remediation_completion_ratio` = `completed ÷ (total - cancelled)` (`null` if denominator is `0`)

### 9. Audit History
Append-only `audit_logs` records capture `SOURCE_REGISTERED`, `SOURCE_UPDATED`, `SCAN_STARTED`, `SCAN_COMPLETED`, `SCAN_FAILED`, `CLASSIFICATION_COMPLETED`, `POLICY_EVALUATION_COMPLETED`, `FINDING_CREATED`, `FINDING_UPDATED`, `FINDING_RESOLVED`, `FINDING_REVIEWED`, `REMEDIATION_CREATED`, `REMEDIATION_UPDATED`, and `REMEDIATION_COMPLETED`. Exposed read-only via `GET /api/audit-logs` with filters for `action`, `entity_type`, `entity_id`, `source_id`, `finding_id`, `date_from`, `date_to`, and `limit`.

---

## System Architecture

```mermaid
flowchart TB
    subgraph UI["Presentation Layer (Streamlit — port 8501)"]
        PAGES["8 Dashboard Pages<br/>(dashboard/pages/)"]
        CLIENT["DataSentinelAPIClient<br/>(HTTPX, DATASENTINEL_API_URL)"]
        PAGES --> CLIENT
    end

    subgraph API["API Layer (FastAPI — port 8004)"]
        ROUTERS["Routers: health, sources, scans,<br/>classifications, policies, remediations,<br/>analytics, audit"]
    end

    subgraph SVC["Service Layer (app/services/)"]
        S1["source_registry · metadata_discovery<br/>profiler · scan_service"]
        S2["pii_detector · sensitivity_classifier<br/>classification_service"]
        S3["policy_engine · finding_service<br/>remediation_service · governance_analytics"]
    end

    subgraph DATA["Persistence & Config"]
        ORM["SQLAlchemy 2.x ORM (10 tables)"]
        DB[("SQLite<br/>data/datasentinel.db<br/>(FK=ON, WAL)")]
        CSV[("Synthetic CSVs<br/>data/*.csv (read-only)")]
        YAML["data/policies.yaml<br/>data/sources.json"]
        ORM --> DB
    end

    CLIENT -- "HTTP / JSON" --> ROUTERS
    ROUTERS --> S1
    ROUTERS --> S2
    ROUTERS --> S3
    S1 --> CSV
    S1 --> ORM
    S2 --> ORM
    S3 --> YAML
    S3 --> ORM
```

### Data-Processing Pipeline

```mermaid
flowchart LR
    A["Register Data Source"] --> B["Validate Safe CSV Path"]
    B --> C["Discover Metadata & Schema"]
    C --> D["Profile Columns (In Memory)"]
    D --> E["Classify Sensitive Data"]
    E --> F["Evaluate YAML Policies"]
    F --> G["Generate Deduplicated Findings"]
    G --> H["Human Review"]
    H --> I["Remediation Tracking"]
    I --> J["Audit History & Analytics"]
```

**Why the dashboard uses HTTP APIs instead of direct SQLite access:** Routing every UI read and write through FastAPI enforces a single source of truth for validation, path security, transaction safety, status-transition rules, privacy-safe serialization, and audit logging.

For deeper module design notes, see [docs/architecture.md](docs/architecture.md).

---

## Technology Stack

| Layer | Technology | Responsibility |
| --- | --- | --- |
| Language | Python 3.11+ | Runtime for backend, rules engine, and dashboard |
| API framework | FastAPI + Uvicorn | REST APIs, OpenAPI documentation, ASGI server |
| Data validation | Pydantic 2.x | Request/response schemas, settings validation, enums |
| ORM | SQLAlchemy 2.x | Typed ORM models, relationships, partial unique indexes, transactions |
| Database | SQLite | Local persistent store with `PRAGMA foreign_keys = ON`, WAL mode, `busy_timeout` |
| Data processing | Pandas | In-memory CSV loading and aggregate column profiling |
| Frontend | Streamlit (+ Altair bundled with Streamlit) | 8-page enterprise governance dashboard and charts |
| Policy configuration | PyYAML | Externalized `data/policies.yaml` governance rules |
| Environment config | python-dotenv | Optional `.env` loading without overriding OS environment variables |
| HTTP client | HTTPX | Dashboard API client and test client integration |
| Testing | Pytest | Unit, integration, security, and privacy-leakage test suite |

No external AI/LLM SDKs or third-party cloud dependencies are present in [requirements.txt](requirements.txt).

---

## Project Structure

```text
option-d-data-governance/
├── app/
│   ├── __init__.py
│   ├── main.py                         # FastAPI factory, lifespan, sanitized error handlers
│   ├── api/
│   │   ├── health.py                   # GET /health (live DB connectivity & FK check)
│   │   ├── sources.py                  # Source CRUD endpoints
│   │   ├── scans.py                    # Scan trigger, profile & scan history endpoints
│   │   ├── classifications.py          # Classification trigger & query endpoints
│   │   ├── policies.py                 # Policy listing, evaluation, findings & review APIs
│   │   ├── remediations.py             # Remediation CRUD & transition APIs
│   │   ├── analytics.py                # Live aggregate governance analytics endpoint
│   │   └── audit.py                    # Read-only audit trail endpoint
│   ├── core/
│   │   ├── config.py                   # Immutable env-based Settings & .env loader
│   │   ├── exceptions.py               # Typed domain, security & configuration errors
│   │   ├── logging_config.py           # SensitiveDataFilter log redaction
│   │   └── security.py                 # Path containment, extension checks & SHA-256 hashing
│   ├── database/
│   │   ├── connection.py               # SQLAlchemy engine, SQLite pragmas & session lifecycle
│   │   └── init_db.py                  # Idempotent schema initializer & additive upgrades
│   ├── models/
│   │   ├── data_source.py              # DataSource, ScanRun
│   │   ├── source_column.py            # SourceColumn, ColumnProfile
│   │   ├── classification.py           # Classification
│   │   ├── finding.py                  # PolicyRule, PolicyFinding (partial unique index)
│   │   ├── review.py                   # Review, RemediationAction
│   │   └── audit.py                    # AuditLog (append-only style)
│   ├── schemas/                        # Pydantic 2.x schemas & controlled enums
│   └── services/
│       ├── config_loader.py            # Validated loaders for sources.json & policies.yaml
│       ├── source_registry.py          # Source registration, lookup & metadata updates
│       ├── metadata_discovery.py       # Strict CSV validation & idempotent column discovery
│       ├── profiler.py                 # Aggregate-only profiling & abstract shape counts
│       ├── scan_service.py             # Scan orchestration & safe failure tracking
│       ├── pii_detector.py             # Context-aware deterministic detection rules
│       ├── sensitivity_classifier.py   # Decoupled sensitivity assignment
│       ├── classification_service.py   # Classification reconciliation & history handling
│       ├── policy_engine.py            # YAML validation, evaluation & overlap suppression
│       ├── finding_service.py          # Finding queries & human review transitions
│       ├── remediation_service.py      # Non-destructive remediation workflow tracking
│       └── governance_analytics.py     # Live metrics & transparent governance indicators
├── dashboard/
│   ├── app.py                          # Streamlit shell, sidebar nav & API health indicator
│   ├── config.py                       # DATASENTINEL_API_URL & timeout configuration
│   ├── api_client.py                   # Privacy-safe HTTPX backend client
│   ├── components/ui.py                # Headers, KPIs, badges, callouts & review history
│   ├── styles/theme.py                 # Enterprise CSS design system
│   ├── utils/formatting.py             # Timestamp, ratio & overdue helpers
│   └── pages/
│       ├── overview.py                 # Governance Overview
│       ├── sources.py                  # Data Sources (inventory, profiles, register, edit, scan)
│       ├── classification.py           # Data Classification inventory & safe evidence
│       ├── findings.py                 # Governance Findings & policy evaluation
│       ├── reviews.py                  # Human Reviews queue & decision form
│       ├── remediations.py             # Remediation Workspace
│       ├── policies.py                 # Read-only Policy Library
│       └── audit.py                    # Read-only Audit History
├── data/
│   ├── customers.csv                   # Synthetic Customer CRM (100 rows)
│   ├── employees.csv                   # Synthetic HR Records (100 rows)
│   ├── orders.csv                      # Synthetic E-Commerce Orders (100 rows)
│   ├── application_logs.csv            # Synthetic Application Logs (100 rows)
│   ├── sources.json                    # Source registry seed (with deliberate missing metadata)
│   ├── policies.yaml                   # POL-001 to POL-005 definitions
│   └── datasentinel.db                 # Persistent SQLite database (git-ignored)
├── docs/
│   └── architecture.md                 # Pipeline & schema architecture notes
├── scripts/
│   └── generate_data.py                # Deterministic synthetic CSV generator (seed 202704)
├── tests/                              # 11 test modules (50 tests)
├── .env.example                        # Environment variable template
├── .gitignore
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## Installation and Local Setup

All commands below assume **Windows 11 CMD** and **Python 3.11**.

### Prerequisites
- Python 3.11 (accessible via `py -3.11` or `python`)
- `pip`
- Git
- Windows CMD (or PowerShell)

### 1. Open the project directory

```cmd
cd D:\Projects\V-TEKI\Product_4\option-d-data-governance
```

### 2. Create and activate the virtual environment

```cmd
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
```

### 3. Install dependencies

```cmd
pip install -r requirements.txt
```

### 4. Environment configuration (optional)

Defaults work out of the box. To customize settings, copy [.env.example](.env.example) to `.env` (git-ignored):

```cmd
copy .env.example .env
```

**Backend environment variables** ([app/core/config.py](app/core/config.py)):

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_NAME` | `DataSentinel` | Service display name |
| `APP_VERSION` | `0.1.0` | Reported API version |
| `APP_ENV` | `development` | Environment label |
| `DATABASE_URL` | `sqlite:///./data/datasentinel.db` | SQLAlchemy database URL (relative paths resolve against project root) |
| `API_PREFIX` | `/api` | Prefix for all domain API routers |
| `LOG_LEVEL` | `INFO` | Root logging threshold (`DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`) |
| `DATA_DIR` | `./data` | Approved directory containing CSV datasets |
| `ALLOWED_DATA_EXTENSIONS` | `.csv` | Comma-separated allowed dataset extensions |
| `SOURCES_REGISTRY_PATH` | `./data/sources.json` | Seed source registry path |
| `POLICIES_PATH` | `./data/policies.yaml` | YAML governance policy configuration path |

**Dashboard environment variables** ([dashboard/config.py](dashboard/config.py)):

| Variable | Default | Purpose |
| --- | --- | --- |
| `DATASENTINEL_API_URL` | `http://127.0.0.1:8004` | FastAPI backend base URL |
| `DATASENTINEL_API_TIMEOUT` | `15.0` | HTTP request timeout in seconds |

### 5. Regenerate synthetic data or initialize schema (only if starting fresh)

> Skip these if using the existing populated `data/datasentinel.db`.

```cmd
.\.venv\Scripts\python.exe scripts/generate_data.py
.\.venv\Scripts\python.exe -m app.database.init_db
```

`init_db` is idempotent and preserves existing rows (`create_all(..., checkfirst=True)` plus safe additive column checks).

---

## Running DataSentinel

Start the **FastAPI backend first**, then start the **Streamlit dashboard** in a second terminal.

### Terminal 1 — FastAPI Backend

```cmd
cd D:\Projects\V-TEKI\Product_4\option-d-data-governance
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8004
```

### Terminal 2 — Streamlit Dashboard

```cmd
cd D:\Projects\V-TEKI\Product_4\option-d-data-governance
set DATASENTINEL_API_URL=http://127.0.0.1:8004
.\.venv\Scripts\python.exe -m streamlit run dashboard/app.py --server.port 8501
```

### Local Service URLs

| Service | URL |
| --- | --- |
| Streamlit Dashboard | http://localhost:8501 |
| FastAPI Health | http://127.0.0.1:8004/health |
| Swagger API Docs | http://127.0.0.1:8004/docs |
| OpenAPI JSON | http://127.0.0.1:8004/openapi.json |

To stop either server safely, press `Ctrl + C` in its terminal window.

---

## API Documentation

DataSentinel exposes **28 HTTP operations across 24 OpenAPI paths**. All domain routes live under `/api` (except `/health`).

### Health
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `GET` | `/health` | Read | Live SQLite connectivity, table count, and `PRAGMA foreign_keys` status |

### Sources
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/sources` | Write | Register a new CSV source (`201`, server-generated ID, path/extension/existence checks, `409` duplicate) |
| `GET` | `/api/sources` | Read | List all registered sources (relative paths only) |
| `GET` | `/api/sources/{source_id}` | Read | Retrieve metadata, SHA-256 fingerprint, scan status, and timestamps |
| `PATCH` | `/api/sources/{source_id}` | Write | Update mutable metadata (`source_name`, `owner`, `description`, `access_level`, `business_purpose`) |

### Scans and Profiles
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/sources/{source_id}/scan` | Write | Execute strict CSV validation, metadata discovery, and aggregate column profiling |
| `GET` | `/api/sources/{source_id}/profile` | Read | Retrieve persisted aggregate profiles from the latest `COMPLETED` scan |
| `GET` | `/api/sources/{source_id}/scans` | Read | List historical scan runs for a source (newest version first) |
| `GET` | `/api/scans/{scan_id}` | Read | Retrieve status, fingerprint, counts, and safe `error_category` for one scan |

### Classifications
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/sources/{source_id}/classify` | Write | Run context-aware deterministic classification over latest persisted profiles |
| `GET` | `/api/sources/{source_id}/classifications` | Read | Source classifications & summary counts (`?include_inactive=`) |
| `GET` | `/api/classifications` | Read | List active classifications across all sources (`?include_inactive=`) |
| `GET` | `/api/classifications/{classification_id}` | Read | Retrieve one classification with safe evidence and rationale |

### Policies
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/policies` | Read | Validate, sync, and list YAML-configured policies |
| `POST` | `/api/policies/evaluate` | Write | Evaluate all enabled policies across all registered sources |
| `POST` | `/api/sources/{source_id}/evaluate-policies` | Write | Evaluate all enabled policies for a single source |

### Findings
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/findings` | Read | List findings (`?source_id=&policy_id=&severity=&status=&review_status=&active_only=`) |
| `GET` | `/api/findings/{finding_id}` | Read | Retrieve one finding with safe evidence and review status |
| `GET` | `/api/sources/{source_id}/findings` | Read | List findings for one source (`?status=&active_only=`) |

### Reviews
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/findings/{finding_id}/review` | Write | Record `CONFIRMED`, `FALSE_POSITIVE`, or `NEEDS_MORE_INFORMATION` (self-declared `reviewer`) |
| `GET` | `/api/findings/{finding_id}/reviews` | Read | List chronological append-only review history for a finding |

### Remediation
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/findings/{finding_id}/remediations` | Write | Create a governance remediation action (`201`; blocked on `FALSE_POSITIVE`) |
| `GET` | `/api/findings/{finding_id}/remediations` | Read | List remediations linked to one finding |
| `GET` | `/api/remediations` | Read | List all remediations (`?status=`) |
| `GET` | `/api/remediations/{remediation_id}` | Read | Retrieve one remediation action |
| `PATCH` | `/api/remediations/{remediation_id}` | Write | Update status, owner, priority, due date, or `completion_notes` |

### Analytics
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/analytics/governance` | Read | Live inventory, sensitivity, finding, remediation, and operational health indicators |

### Audit History
| Method | Route | Mode | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/audit-logs` | Read | Read-only chronological audit trail (`?action=&entity_type=&entity_id=&source_id=&finding_id=&date_from=&date_to=&limit=`) |

### Quick API Examples (Windows CMD)

```cmd
curl http://127.0.0.1:8004/health
curl http://127.0.0.1:8004/api/analytics/governance
```

---

## Classification Model

DataSentinel separates **what a column appears to contain** (`ClassificationCategory`) from **how sensitive it is** (`SensitivityLevel`), **how strong the rule evidence is** (`confidence`, 0–100), and **whether human inspection is required** (`requires_review`).

- **Categories (`ClassificationCategory`):** `EMAIL`, `PHONE`, `PERSON_NAME`, `NATIONAL_ID`, `ADDRESS`, `FINANCIAL_DATA`, `FREE_TEXT_PII`, `INTERNAL_IDENTIFIER`, `DATE_INFORMATION`, `ORGANIZATIONAL_DATA`, `UNKNOWN`.
- **Sensitivity levels (`SensitivityLevel`):** `PUBLIC`, `INTERNAL`, `CONFIDENTIAL`, `RESTRICTED`, `REVIEW_REQUIRED`.
- **Confidence bands (heuristic rule scores, not calibrated probabilities):** `VERY_STRONG` (90–100), `STRONG` (75–89), `MODERATE` (50–74), `WEAK` (<50).

### Verified Outcomes on Representative Columns

| Source | Column | Classification | Sensitivity | Score | Review Required | Interpretation |
| --- | --- | --- | --- | ---: | --- | --- |
| `SRC-002` HR Records | `national_id` | `NATIONAL_ID` | `RESTRICTED` | `96.0` | No | Identity column name + 16-digit shape (`97/97`) + HR context |
| `SRC-003` Orders | `order_number` | `INTERNAL_IDENTIFIER` | `INTERNAL` | `94.0` | No | False-positive guard prevents mislabeling 16-digit order numbers as `NATIONAL_ID` |
| `SRC-003` Orders | `payment_reference` | `INTERNAL_IDENTIFIER` | `INTERNAL` | `86.0` | No | Structured business reference code shape, not a bank account or card |
| `SRC-001` CRM | `email_address` | `EMAIL` | `CONFIDENTIAL` | `97.0` | No | Strong email name + `email_like_shape` ratio |
| `SRC-001` CRM | `phone_number` | `PHONE` | `CONFIDENTIAL` | `94.0` | No | Strong phone name + `phone_like_shape` ratio |
| `SRC-002` HR Records | `salary` | `FINANCIAL_DATA` | `CONFIDENTIAL` | `93.0` | No | Employee compensation field with numeric shape |
| `SRC-003` Orders | `shipping_address` | `ADDRESS` | `CONFIDENTIAL` | `91.0` | No | Physical shipping address field |
| `SRC-002` HR Records | `department` | `ORGANIZATIONAL_DATA` | `INTERNAL` | `86.0` | No | Alphabetic cardinality does not falsely trigger `PERSON_NAME` |
| `SRC-004` App Logs | `event_details` | `FREE_TEXT_PII` | `REVIEW_REQUIRED` | `64.0` | Yes | Partial embedded email shapes (`14/100`); flagged for human review |
| `SRC-004` App Logs | `metadata` | `FREE_TEXT_PII` | `REVIEW_REQUIRED` | `55.0` | Yes | Mixed JSON/key-value payloads cannot be cleared from shape counts alone |
| `SRC-001` CRM | `field_01` | `UNKNOWN` | `REVIEW_REQUIRED` | `25.0` | Yes | Generic column name with mixed values; refuses to invent a label |
| `SRC-004` App Logs | `field_02` | `UNKNOWN` | `REVIEW_REQUIRED` | `25.0` | Yes | Generic column name with mixed values; refuses to invent a label |

---

## Governance Finding Lifecycle

Automated policy findings store two coordinated state attributes: persisted lifecycle `status` (`OPEN`, `CONFIRMED`, `FALSE_POSITIVE`, `RESOLVED`) and `review_status` inside `evidence_summary` (`PENDING_REVIEW`, `CONFIRMED`, `FALSE_POSITIVE`, `NEEDS_MORE_INFORMATION`).

```mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> CONFIRMED: review = CONFIRMED
    OPEN --> FALSE_POSITIVE: review = FALSE_POSITIVE (is_active = false)
    OPEN --> OPEN: review = NEEDS_MORE_INFORMATION
    CONFIRMED --> FALSE_POSITIVE: review = FALSE_POSITIVE (is_active = false)
    CONFIRMED --> OPEN: review = NEEDS_MORE_INFORMATION
    OPEN --> RESOLVED: policy condition fixed (is_active = false)
    CONFIRMED --> RESOLVED: policy condition fixed (is_active = false)
    FALSE_POSITIVE --> [*]
    RESOLVED --> [*]
```

- Calling `NEEDS_MORE_INFORMATION` keeps `status = OPEN` (`is_active = true`) and sets `review_status = "NEEDS_MORE_INFORMATION"` so unresolved items remain visible in review queues.
- Dismissed `FALSE_POSITIVE` findings are preserved for audit history and suppressed from re-creation unless the computed `evidence_fingerprint` changes.
- Re-evaluating after fixing underlying metadata (e.g., assigning an owner on `SRC-002`) automatically transitions the finding to `RESOLVED` (`is_active = false`).

---

## Privacy and Security Design

### Implemented Protections
- **Strict data-directory containment ([app/core/security.py](app/core/security.py)):** `resolve_safe_data_path()` collapses `..` and symlinks via `Path.resolve()`, enforces `Path.is_relative_to(data_dir)` (blocking path traversal, sibling prefix directories, and absolute external paths), rejects null bytes, and allows only configured extensions (`.csv` by default).
- **Relative paths only in APIs:** Public source responses expose project-relative POSIX strings (e.g., `data/customers.csv`), never absolute host paths.
- **Aggregate-only profiling & zero raw-sample persistence:** No ORM model has a raw sample-value column; evidence stores counts, ratios, abstract format shapes, rule IDs, and explanations only.
- **Log redaction ([app/core/logging_config.py](app/core/logging_config.py)):** `SensitiveDataFilter` scrubs email, phone, and 13–19 digit numeric identifier patterns from log records before emission.
- **Sanitized validation errors:** FastAPI `RequestValidationError` handlers strip raw input values so request payloads are never echoed back in `422` responses.
- **Database integrity:** SQLite enables `PRAGMA foreign_keys = ON`, `busy_timeout = 5000`, and `journal_mode = WAL` on every connection.
- **Frontend isolation & XSS safety:** A static audit confirmed `dashboard/` has zero references to `sqlite3`, `sqlalchemy`, `read_csv`, or `open()`. All dynamic values placed in custom HTML blocks are escaped with `html.escape()`.
- **Read-only & append-only audit trail & source files:** Audit endpoints allow `GET` only (`405` on `POST`/`PUT`/`PATCH`/`DELETE`), SQLAlchemy `before_update`/`before_delete` listeners reject ORM mutations on `AuditLog`, and remediation workflows never modify source CSV files.

### Security Limitations
- **No authentication or authorization** is implemented in this prototype.
- **Reviewer identifiers are self-declared** request fields (`reviewer`), not authenticated user identities.
- **Runtime IAM/ACL enforcement is not inspected**; policy checks evaluate declared registry metadata only.
- **Not a compliance certification tool**; outputs require qualified human interpretation.

---

## Testing and Verification

Run the full automated test suite:

```cmd
.\.venv\Scripts\python.exe -m pytest tests -v
```

### Verified Test Suite Result

**55 passed, 0 failed, 1 warning** (`16.65s` on Python `3.11.6`, Windows 11 — verbatim log in [`evidence/pytest-results.txt`](evidence/pytest-results.txt)).  
*(The single warning is a third-party `StarletteDeprecationWarning` noting `starlette.testclient` prefers `httpx2` over `httpx`.)*

### Test Coverage Map (`tests/` — 12 Modules)

| Test Module | Coverage |
| --- | --- |
| `test_app_and_db.py` | Startup, `/health`, schema idempotency, SQLite FK enforcement, duplicate active-finding index, log redaction |
| `test_synthetic_data_and_config.py` | Seeded reproducibility, required columns, reserved fictional PII checks, `sources.json` missing metadata, `policies.yaml` loading, path traversal rejection |
| `test_source_registry.py` | Source CRUD, client-supplied ID rejection, unsupported type/extension rejection, missing file, traversal, duplicate `409` |
| `test_metadata_discovery.py` | Column discovery counts, idempotent upsert, empty/duplicate-header/ragged/bad-UTF-8 rejection |
| `test_profiling.py` | Aggregate stats, abstract shape categories, header-only empty CSV handling, zero raw-value persistence |
| `test_scan_service.py` | 4-source scan pipeline, rescan history, safe failed scans, `404` handling, API/DB privacy leakage sweep, OpenAPI check |
| `test_pii_detection.py` | Context-aware PII detection, `national_id` vs `order_number` guard, ambiguous 16-digit refusal, financial/org/free-text/weak-evidence rules |
| `test_classification_service.py` | 4-source classification outcomes, idempotency, reviewed history preservation, removed-column deactivation, `404`/`409`, PII leakage sweep |
| `test_policy_engine.py` | YAML validation errors, disabled policy skipping, `POL-001`–`POL-005` evaluation, overlap suppression, honest missing-access wording, auto-resolution |
| `test_reviews_remediations_analytics.py` | Review decisions/history/FP suppression, remediation transitions/completion notes/CSV immutability, live analytics accuracy, PII leakage sweep |
| `test_audit_and_dashboard.py` | Read-only `/api/audit-logs`, dashboard config fallback, `APIError` safety, end-to-end API client route/filter verification, formatting helpers & page imports |
| `test_security_and_privacy.py` | Full-pipeline zero raw-sample persistence scan (raw SQLite bytes, all table rows, API payloads, debug logs including embedded log emails), 422 PII-echo prevention, ORM `AuditLog` append-only enforcement + HTTP `405`, directory/null-byte path rejection, and root `SensitiveDataFilter` attachment |

### Additional Verification Status
- **Live HTTP health, OpenAPI & E2E workflow:** Verified HTTP `200` on `/health`, `/docs`, `/openapi.json` (24 paths), and a full isolated end-to-end register → scan → classify → evaluate → review → remediate workflow — saved in [`evidence/live-verification.json`](evidence/live-verification.json) and indexed in [`evidence/README.md`](evidence/README.md).
- **Streamlit `AppTest` live render check:** Executed all 8 dashboard pages against the live FastAPI backend on `:8004` with `0` exceptions, `0` errors, and `0` warnings, including interactive filter checks across `Data Classification`, `Governance Findings`, `Remediation`, and `Audit History`.
- **Interactive headless Edge CDP visual QA & screenshots:** **PASS** — all 8/8 live dashboard pages captured at `1440×960` against FastAPI (`:8024`) into [`evidence/screenshots/`](evidence/screenshots/) (`114KB–176KB` each); `01-governance-overview.png`, `03-data-classification.png`, `04-governance-findings.png`, and `08-audit-history.png` visually inspected.

---

## Demonstrating DataSentinel

Follow this non-destructive walkthrough using the existing persistent database:

1. **Governance Overview** — verify live API status (`API Connected`), KPI counts, sensitivity distribution chart, findings breakdowns, transparent indicator formulas, and the `Attention Required` links.
2. **Data Sources** — inspect all four registered sources (`SRC-001`–`SRC-004`). Confirm missing metadata stays explicitly `Missing` (`HR Records` owner; `Application Logs` description and business purpose).
3. **Customer CRM profiles** — open `SRC-001` → `Column Profiles` to demonstrate aggregate-only profiling (nulls, duplicates, completeness, abstract format shapes — no raw values).
4. **Signature false-positive comparison** — open **Data Classification**, filter Sensitivity to `RESTRICTED` to isolate `SRC-002.national_id` (`96.0`, `RESTRICTED`), then inspect `SRC-003.order_number` (`94.0`, `INTERNAL_IDENTIFIER`).
5. **Explicit uncertainty** — filter **Data Classification** to `SRC-004` (`Application Logs`) and inspect `event_details`, `metadata`, and `field_02` (all flagged `REVIEW_REQUIRED`).
6. **Governance Findings** — inspect `POL-001` (`national_id` column-level), `POL-002`/`POL-003`/`POL-004` (`__SOURCE__` metadata gaps), and `POL-005` (sensitive columns without restricted/confidential/privileged access declarations). Note that `POL-005` is suppressed on `national_id` where `POL-001` already applies.
7. **Human Reviews** — inspect the existing demonstration reviews (`SRC-002` `POL-002` → `CONFIRMED`; `SRC-004` `POL-003` → `NEEDS_MORE_INFORMATION`) and note the explicit self-declared reviewer notice.
8. **Remediation** — inspect the existing demonstration actions (`ASSIGN_OWNER` → `IN_PROGRESS`; `ACCESS_CONTROL_REVIEW` → `COMPLETED` with completion notes) and the read-only source data warning.
9. **Policy Library** — inspect read-only YAML definitions for `POL-001`–`POL-005` and expand condition JSON blocks.
10. **Audit History** — inspect the chronological read-only event trail (`39` events), filter by `FINDING_REVIEWED`, and inspect an event payload confirming zero raw PII.

*(Existing review and remediation entries are clearly labeled demonstration records created during verification; evaluators do not need to mutate data to explore the product.)*

---

## Current Demonstration Data

Verified snapshot of `data/datasentinel.db` as of **2026-12-29** (`PRAGMA integrity_check: ok`). Counts change if you register, scan, review, or remediate items:

| Table | Verified Count | Notes |
| --- | ---: | --- |
| `data_sources` | 4 | Customer CRM (`SRC-001`), HR Records (`SRC-002`), E-Commerce Orders (`SRC-003`), Application Logs (`SRC-004`) |
| `scan_runs` | 4 | 1 completed scan per source (100 synthetic rows each) |
| `source_columns` | 27 | `7 + 7 + 7 + 6` discovered columns |
| `column_profiles` | 27 | Aggregate statistics and abstract format shapes only |
| `classifications` | 27 | `INTERNAL`: 15, `CONFIDENTIAL`: 7, `REVIEW_REQUIRED`: 4, `RESTRICTED`: 1 |
| `policy_rules` | 5 | `POL-001`–`POL-005` synced from `data/policies.yaml` |
| `policy_findings` | 11 | `POL-001`: 1, `POL-002`: 1, `POL-003`: 1, `POL-004`: 1, `POL-005`: 7 |
| `reviews` | 2 | Demo reviews (`CONFIRMED`, `NEEDS_MORE_INFORMATION`) by `assessment_demo_reviewer` |
| `remediation_actions` | 2 | Demo actions (`IN_PROGRESS`, `COMPLETED`) |
| `audit_logs` | 39 | Append-only governance event history |

All four CSVs are generated deterministically by [scripts/generate_data.py](scripts/generate_data.py) using reserved fictional domains (`example.test`, `*.example.test`), reserved fictional phone block (`555-01xx`), and clearly fictional `9900...` 16-digit synthetic national IDs.

---

## Engineering Decisions

1. **Deterministic rules instead of an LLM:** PII detection and policy evaluation are reproducible, auditable, fast, offline, and free of hallucination or external API data-egress risk.
2. **Separate classification from human review:** Automated detection emits evidence-based indicators; human confirmation or false-positive dismissal is recorded independently without altering original rule output.
3. **Explicit uncertainty over forced labels:** Ambiguous free-text and generic columns stay `UNKNOWN` or `FREE_TEXT_PII` (`REVIEW_REQUIRED`) instead of presenting weak evidence as certainty.
4. **Never persist raw sensitive samples:** A privacy discovery tool should not become a secondary high-value data breach target.
5. **Externalized YAML policy configuration:** Governance rules live in `data/policies.yaml` so they can be reviewed, versioned, and modified without hardcoding policy logic in routes.
6. **Non-destructive remediation tracking:** Automatically mutating or deleting source CSV records poses operational risk and falls outside safe discovery scope.
7. **HTTP-only Streamlit frontend:** Keeps validation, security checks, transactions, and audit logging centralized in FastAPI.
8. **Non-probabilistic confidence scores:** Rule-based 0–100 indicators communicate relative rule strength and must not be misrepresented as calibrated probabilities or model accuracy.

---

## Limitations and Future Improvements

### Current Limitations
- No authentication, SSO, or role-based access control (RBAC); reviewer identities are self-declared.
- No runtime IAM/ACL integration; policy checks inspect declared registry metadata only.
- Deterministic heuristic classification cannot recognize arbitrary unstructured PII beyond configured patterns and naming cues.
- Synthetic CSV datasets only; no live enterprise database or cloud storage connectors.
- SQLite is intended for single-node local evaluation rather than high-concurrency multi-user deployment.
- No legal or regulatory compliance certification.

### Potential Future Enhancements *(not implemented)*
- Enterprise authentication and RBAC (e.g., OIDC/OAuth2).
- PostgreSQL deployment with formal Alembic schema migrations.
- Connectors for cloud data warehouses, object storage, and relational databases.
- Runtime IAM/ACL policy ingestion to verify actual access restrictions.
- Scheduled automated scanning with drift notifications.
- Versioned policy change management and approval workflows.
- Exportable governance reporting.

---

## Project Status and License

DataSentinel is an independently developed assessment prototype (**Product 4 / Option D**) within the V-TEKI_AI Solution Engineer Assessment 2027 workspace (`D:\Projects\V-TEKI\Product_4\option-d-data-governance`).

No license file is currently present in this repository; all rights remain reserved unless a license is explicitly added.
