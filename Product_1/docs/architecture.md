# RiskRadar Architecture

RiskRadar is built as a **modular monolith**: one FastAPI backend, one Streamlit presentation layer, and one SQLite database with SQLAlchemy ORM. This avoids unnecessary microservice overhead while enforcing strict separation of concerns.

## Layers

```mermaid
flowchart TD
    UI["Streamlit Investigation UI (app/ui/*)<br/>HTTP Client Only — Zero Business Logic"]
    API["FastAPI REST API (/api/v1)<br/>RBAC Auth · Pydantic Validation · Sanitized Errors"]
    SVC["Business Logic Services (app/services/*)<br/>Normalization · Validation · Quarantine · Ingestion<br/>Point-in-Time Features · Risk Engine · Isolation Forest · Investigations · Audit"]
    DB["SQLite Persistence (SQLAlchemy ORM)<br/>Foreign Keys ON · WAL Mode · Unique Constraints · Indexes"]

    UI -->|"HTTPS/HTTP JSON + Bearer Token"| API
    API --> SVC
    SVC --> DB
```

## Key Architectural Principles

1. **Server-side truth**: The Streamlit frontend never calculates risk scores, queries SQLite directly, or enforces authorization client-side. Every metric, score, and access check originates from `/api/v1`.
2. **Canonical UTC timestamps**: All ingested timestamps are normalized to `YYYY-MM-DDTHH:MM:SSZ`. Point-in-time queries enforce `event_timestamp < as_of` consistently.
3. **Immutable retrospective labels**: `reviewed_outcomes` are stored in an isolated table and strictly excluded from historical feature generation and rule scoring. Analyst investigation decisions are stored separately in `investigations` and append-only `investigation_history`.
4. **Traceable data quality**: Valid duplicates are skipped idempotently and distinguished from invalid records, which are quarantined in `quarantine_records` with SHA-256 fingerprints, row numbers, reason codes, and raw payloads.
5. **Versioned methodology**: Every `feature_snapshots` row records `feature_version` (`features-v1.0`), and every `risk_snapshots` row records `method_version` (`risk-rules-v1.0`).

## Database Schema Overview

| Table | Responsibility | Key Constraints & Indexes |
| --- | --- | --- |
| `schema_metadata` | Tracks applied DB schema version | Unique `schema_version` |
| `users` | Seeded Analyst & Admin demo accounts | Unique `username`, PBKDF2 password hash |
| `customers` | Clean customer profiles | PK `customer_id` |
| `devices` | Device registry | PK `device_id`, FK `customer_id`, Index `device_fingerprint` |
| `login_events` | Normalized login activity | PK `event_id`, FKs `customer_id`, `device_id`, Composite index `(customer_id, event_timestamp)` |
| `transactions` | Normalized wallet transactions | PK `transaction_id`, FKs `customer_id`, `device_id`, Composite index `(customer_id, transaction_timestamp)` |
| `reviewed_outcomes` | Post-period retrospective labels | PK `review_id`, FK `customer_id` |
| `ingestion_runs` | Ingestion run audit/history | PK `run_id` |
| `quarantine_records` | Invalid input rows & reasons | Unique SHA-256 `fingerprint`, Index `(source_file, reason_code)` |
| `feature_snapshots` | Point-in-time feature vectors | Unique `(customer_id, as_of, feature_version)` |
| `risk_snapshots` | Deterministic risk scores | Unique `(customer_id, as_of, method_version)`, Index `(as_of, score)` |
| `risk_reasons` | Per-snapshot triggered reasons & evidence | FK `risk_snapshot_id` |
| `investigations` | Analyst cases | Index `status`, FK `risk_snapshot_id` |
| `investigation_history` | Append-only case transitions | FK `investigation_id` |
| `audit_logs` | Append-only system action & RBAC log | Indexes `created_at`, `action` |

## Folder Mapping

This workspace root corresponds to the `option-a-fraud-risk/` module described in the RiskRadar product blueprint.
