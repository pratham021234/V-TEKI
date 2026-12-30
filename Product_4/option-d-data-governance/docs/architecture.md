# DataSentinel — Architecture & Pipeline Design

## 1. Overview

DataSentinel (`option-d-data-governance`) is a standalone modular monolith implementing data governance and privacy intelligence over registered CSV data sources. It is designed to be auditable, deterministic, explainable, and privacy-safe by default.

## 2. Planned Discovery-to-Review Pipeline

```mermaid
flowchart LR
    A["1. Source Registration<br/>(data_sources)"] --> B["2. Safe File Validation<br/>(app/core/security.py)"]
    B --> C["3. Metadata Discovery<br/>(source_columns)"]
    C --> D["4. In-Memory Profiling<br/>(column_profiles)"]
    D --> E["5. Context-Aware PII Classification<br/>(classifications)"]
    E --> F["6. Sensitivity Assignment<br/>(Public / Internal / Confidential / Restricted)"]
    F --> G["7. Policy Evaluation<br/>(policy_rules -> policy_findings)"]
    G --> H["8. Human Review<br/>(reviews)"]
    H --> I["9. Remediation Tracking<br/>(remediation_actions)"]
    A -.-> J["Append-Only Audit Trail<br/>(audit_logs)"]
    G -.-> J
    H -.-> J
    I -.-> J
```

### Key Pipeline Properties

- **Raw data stays in memory only:** Files are read transiently during profiling and classification. Only aggregate statistics, match ratios, pattern categories, and rationale strings are persisted.
- **Deterministic & explainable classification:** Every classification combines column-name signals, value-pattern match ratios, and source context. No LLM or black-box model is used.
- **False-positive awareness:** High-cardinality 16-digit numeric columns (such as `order_number` in `orders.csv`) are distinguished from `national_id` using contextual signals rather than naive digit-length regex alone.
- **Explicit uncertainty:** Ambiguous free-text columns (`event_details`, `metadata`) and uninformative column names (`field_01`, `field_02`) record `is_uncertain=True` and `requires_review=True` when evidence is weak or partial.
- **Deduplicated active findings:** Re-scanning a source updates/reuses state without creating duplicate active findings for the same `(source_id, column_scope, policy_id)`.

## 3. Module Responsibilities

| Module | Responsibility | Phase |
| --- | --- | --- |
| `app/core/config.py` | Environment-based immutable `Settings`, `.env` loader, centralized paths | Foundation (implemented) |
| `app/core/exceptions.py` | Typed error hierarchy (`DataSentinelError`, `SecurityError`, `ConfigurationError`) | Foundation (implemented) |
| `app/core/logging_config.py` | Logging setup with `SensitiveDataFilter` redaction | Foundation (implemented) |
| `app/core/security.py` | `resolve_safe_data_path()` containment/extension checks and SHA-256 fingerprinting | Foundation (implemented) |
| `app/database/connection.py` | SQLAlchemy 2.x engine, SQLite pragmas (`foreign_keys`, `WAL`, `busy_timeout`), session generator, health probe | Foundation (implemented) |
| `app/database/init_db.py` | Idempotent schema creation and CLI (`python -m app.database.init_db`) | Foundation (implemented) |
| `app/models/*` | 10 SQLAlchemy 2.x ORM models covering sources, scans, profiles, classifications, policies, findings, reviews, remediations, and append-only audits | Implemented |
| `app/schemas/*` | Pydantic 2.x validation schemas for API responses, source registry entries, classifications, governance workflows, and YAML policies | Implemented |
| `app/services/config_loader.py` | Safe loading and validation of `data/sources.json` and `data/policies.yaml` | Implemented |
| `app/api/health.py` | `GET /health` with live database connectivity, table count, and FK status | Implemented |
| `app/main.py` | FastAPI app factory, startup/shutdown lifespan, sanitized exception handlers | Implemented |
| `app/services/source_registry.py`, `app/services/scan_service.py` | API endpoints & orchestration for registering sources and running scans | Implemented |
| `app/services/metadata_discovery.py`, `app/services/profiler.py` | In-memory CSV inspection returning safe aggregate statistics | Implemented |
| `app/services/pii_detector.py`, `app/services/sensitivity_classifier.py`, `app/services/classification_service.py` | Multi-signal deterministic classification with uncertainty scoring | Implemented |
| `app/services/policy_engine.py`, `app/services/finding_service.py` | Evaluates `data/policies.yaml` rules against sources and classifications | Implemented |
| `app/services/remediation_service.py`, `app/services/governance_analytics.py`, `app/api/audit.py` | Human review workflow, non-destructive remediation tracking, analytics, and read-only append-only audit events | Implemented |
| `dashboard/` | 8-page Streamlit governance dashboard (HTTP-only via `DataSentinelAPIClient`) | Implemented |

## 4. Database Schema Overview

| Table | Purpose | Key Constraints |
| --- | --- | --- |
| `data_sources` | Registered dataset metadata & SHA-256 hash | PK `source_id`, unique `file_path` |
| `scan_runs` | Scan execution history and status | PK `scan_id`, FK `source_id`, unique `(source_id, scan_version)` |
| `source_columns` | Discovered column names and order | PK `column_id`, FK `source_id`, unique `(source_id, column_name)` |
| `column_profiles` | Safe aggregate profiling statistics | PK `profile_id`, FK `scan_id`/`column_id`, unique `(scan_id, column_id)` |
| `classifications` | PII type, sensitivity, confidence, uncertainty, evidence | PK `classification_id`, FK `scan_id`/`column_id`, unique `(scan_id, column_id)` |
| `policy_rules` | Governance rules synced from `data/policies.yaml` | PK `policy_id` |
| `policy_findings` | Persistent policy warnings and recommendations | PK `finding_id`, partial unique index on `(source_id, column_scope, policy_id) WHERE is_active = 1` |
| `reviews` | Human decisions (`CONFIRMED`, `FALSE_POSITIVE`, etc.) | PK `review_id`, FK `finding_id` |
| `remediation_actions` | Assigned follow-up remediation tasks | PK `remediation_id`, FK `finding_id` |
| `audit_logs` | Immutable-style append-only event log | PK `event_id`, indexed `(entity_type, entity_id)`, `action`, `timestamp` |

### Why `column_scope` Exists on `policy_findings`

In SQLite, standard `UNIQUE(source_id, column_id, policy_id)` allows duplicate rows whenever `column_id` is `NULL` (which happens for source-level metadata policies such as `POL-002`, `POL-003`, and `POL-004`). Storing a non-null `column_scope` (`"__SOURCE__"` for source-level findings, or the column name for column-level findings) together with `WHERE is_active = 1` guarantees strict active-finding deduplication for both source-level and column-level findings.

## 5. Security Boundaries

- **File system boundary:** `resolve_safe_data_path()` resolves symlinks and `..` segments using `Path.resolve()`, then enforces `Path.is_relative_to(data_dir)`. Bare filenames resolve directly under `data_dir`; relative paths outside `data_dir`, sibling prefix directories (e.g., `data_evil`), absolute external paths, null bytes, and non-CSV extensions raise `SecurityError`.
- **Database integrity:** SQLite foreign keys are enabled per connection via SQLAlchemy's `connect` event listener.
- **Privacy boundary:** No table defines a raw sample-value column. Exception handlers omit Pydantic raw input echoes. `SensitiveDataFilter` redacts email, phone, and 13–19 digit identifier patterns from log records.
- **Policy externalization:** Governance rules live in `data/policies.yaml` so they can be audited, versioned, and extended without hardcoding rules into route handlers.
