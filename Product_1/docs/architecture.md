# RiskRadar Architecture

RiskRadar is built as a **modular monolith**: one FastAPI backend, one Streamlit presentation layer, one SQLite database (24 tables via SQLAlchemy 2.x ORM), and one controlled local model-artifact store (`data/models/`). This avoids unnecessary microservice overhead while enforcing strict separation of concerns, temporal correctness, and auditability.

## System Architecture

```mermaid
flowchart TD
    UI["Streamlit UI (app/ui/* — 9 Live Screens)<br/>HTTP Client Only · Zero DB / Scoring Logic"]
    API["FastAPI REST API (/api/v1 — 70 OpenAPI Paths)<br/>JWT-Style HMAC Auth · RBAC · Pydantic v2 · Sanitized Errors"]
    SVC["Service Layer (app/services/*)<br/>Normalization · Validation · Quarantine · Ingestion<br/>12 Point-in-Time Features · Rules R01–R06 · Isolation Forest<br/>7-State Case Workflow · Executive Analytics · Audit"]
    DB["SQLite Persistence (data/riskradar.db — 24 Tables)<br/>PRAGMA foreign_keys=1 · WAL Mode · Unique Constraints · Indexes"]
    ART["Controlled Artifact Store (data/models/*.joblib)<br/>SHA-256 Checksum Verified · Path-Escape Blocked"]

    UI -->|"HTTP JSON + Bearer Token + X-Request-ID"| API
    API --> SVC
    SVC --> DB
    SVC --> ART
```

## End-to-End Data Flow

```mermaid
flowchart LR
    RAW["Synthetic CSVs (data/raw/, seed=42)<br/>6,506 raw rows"]
    VAL["Normalize & Validate<br/>Whitespace · Casing · UTC · Decimal"]
    DUP["Deduplicate<br/>85 duplicates skipped"]
    QRN["Quarantine Table<br/>131 traceable invalid rows"]
    DB["Clean Domain Tables<br/>300/450/3,000/2,500/40"]
    FEAT["Feature Snapshots<br/>12 features, strictly < as_of UTC"]
    RULES["Rule Engine R01–R06<br/>0–100 integer cap + reasons"]
    ISO["Isolation Forest v1.0<br/>n=200, cont=0.05, seed=42"]
    CASE["Case Management<br/>7 states · Evidence · Decisions · SLA"]

    RAW --> VAL
    VAL --> DUP --> DB
    VAL --> QRN
    DB --> FEAT
    FEAT --> RULES --> CASE
    FEAT --> ISO --> CASE
```

## Core Architectural Principles

1. **Server-side truth**: The Streamlit frontend never accesses SQLite, loads `.joblib` artifacts, or calculates risk/SLA metrics directly.
2. **Canonical UTC & strict temporal cutoff**: All timestamps normalize to `YYYY-MM-DDTHH:MM:SSZ`. Features enforce `lower_boundary <= event_timestamp < as_of`.
3. **Immutable historical snapshots**: `feature_snapshots`, `risk_snapshots`, and `anomaly_results` preserve historical records; forced recomputations never silently erase prior revisions.
4. **Strict separation of labels and decisions**: Post-period `reviewed_outcomes` (Nov 2026) are isolated from features, rules, and Isolation Forest training. Human investigation decisions live separately in `investigation_case_decisions` (append-only).
5. **Traceable data quality**: Duplicates are counted and skipped idempotently; invalid rows are persisted in `quarantine_records` with SHA-256 fingerprints, row numbers, reason codes, and raw payloads.
6. **Controlled model persistence**: Model bundles reside strictly under `data/models/`, verified by SHA-256 against `anomaly_models.artifact_sha256` before `joblib.load()`.

## Complete Database Schema (24 Tables)

| Group | Table | Responsibility | Key Constraints / Indexes |
| --- | --- | --- | --- |
| System | `schema_metadata` | Applied schema version tracking | Unique `schema_version` |
| System | `users` | Seeded `admin`, `analyst`, `analyst2` | Unique `username`, PBKDF2 hash |
| System | `audit_logs` | Append-only action & RBAC log | Indexes `created_at`, `action` |
| Domain | `customers` | Clean customer profiles | PK `customer_id` |
| Domain | `devices` | Device registry | PK `device_id`, FK `customer_id`, Index `device_fingerprint` |
| Domain | `login_events` | Normalized login events | PK `event_id`, FKs `customer_id`/`device_id`, Index `(customer_id, event_timestamp)` |
| Domain | `transactions` | Normalized wallet transactions | PK `transaction_id`, `Numeric(18, 2)` amount, Index `(customer_id, transaction_timestamp)` |
| Domain | `reviewed_outcomes` | Post-period retrospective labels | PK `review_id`, FK `customer_id` |
| Ingestion | `ingestion_runs` | Ingestion run history & counts | PK `run_id` |
| Ingestion | `quarantine_records` | Invalid input rows & reasons | Unique SHA-256 `fingerprint`, Index `(source_file, reason_code)` |
| Intelligence | `feature_snapshots` | 12-feature point-in-time vectors | Unique `(customer_id, as_of, feature_version)` |
| Intelligence | `risk_snapshots` | Deterministic 0–100 rule scores | Unique `(customer_id, as_of, method_version)`, Index `(as_of, score)` |
| Intelligence | `risk_reasons` | Per-snapshot triggered reasons | FK `risk_snapshot_id` |
| Intelligence | `anomaly_models` | Persisted Isolation Forest metadata | Unique `model_version`, `artifact_sha256` |
| Intelligence | `anomaly_results` | Persisted inference results | Unique `(model_id, customer_id, as_of)` |
| Legacy Cases | `investigations` | Preserved legacy case records | Index `status`, FK `risk_snapshot_id` |
| Legacy Cases | `investigation_history` | Legacy append-only transitions | FK `investigation_id` |
| Case Workflow | `investigation_cases` | Enterprise 7-state cases + SLA + lock | Unique `case_reference`, `version_number` optimistic lock |
| Case Workflow | `investigation_case_notes` | Notes with immutable `original_content` | FK `case_id`, `is_sensitive` |
| Case Workflow | `investigation_case_note_revisions` | Append-only note correction chain | Unique `(note_id, revision_number)` |
| Case Workflow | `investigation_case_evidence` | Validated structured evidence + SHA-256 | Unique `evidence_reference`, `integrity_hash` |
| Case Workflow | `investigation_case_assignments` | Append-only assignment history | FK `case_id` |
| Case Workflow | `investigation_case_status_history` | Append-only status transition log | FK `case_id` |
| Case Workflow | `investigation_case_decisions` | Append-only human decisions | FK `case_id`, `no_evidence_reason` |

## Important Module Responsibilities

- `app/main.py` — FastAPI app factory, CORS, `X-Request-ID` middleware, sanitized error handlers, router mounting.
- `app/api/dependencies.py` — HMAC token verification, `require_any_user`, `require_admin`, `authorization_denied` auditing.
- `app/services/ingestion_service.py`, `normalization_service.py`, `validation_service.py`, `quarantine_service.py` — dependency-ordered idempotent ingestion pipeline.
- `app/services/feature_registry.py`, `feature_service.py` — 12 point-in-time features (`features-v1.0`, `hv-baseline-v1.0`).
- `app/services/reason_registry.py`, `risk_engine.py` — central `R01`–`R06` rule registry and deterministic scoring engine.
- `app/services/anomaly_service.py` — persisted `IsolationForest`, artifact integrity checks, and rule-vs-anomaly comparison.
- `app/services/case_service.py` — 7-state machine, optimistic locking, SLA calculation, horizontal RBAC, evidence ownership validation.
- `app/services/analytics_service.py` — server-side aggregations, dual SLA rates, live methodology payload, RBAC activity feed.
- `app/ui/` — `dashboard.py` (Executive Overview + shell), `analytics.py`, `queue.py`, `customer_detail.py`, `cases.py`, `data_quality.py`, `model_comparison.py`, `investigation_history.py`, `methodology.py`, `api_client.py`, `theme.py`.
