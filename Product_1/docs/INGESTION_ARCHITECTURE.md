# RiskRadar — Ingestion Architecture

## Orchestration Flow

```mermaid
flowchart LR
    CSV["Raw CSVs (data/raw/)"] --> HDR["Header Validation"]
    HDR --> NORM["Normalization (UTC, IDs, Enums, Decimal)"]
    NORM --> VAL["Business & FK Validation"]
    VAL -->|"Valid"| DEDUP{"ID Exists?"}
    VAL -->|"Invalid"| QUAR["quarantine_records<br/>(SHA-256 fingerprint + reason_code)"]
    DEDUP -->|"New"| DB[("SQLite Domain Tables<br/>(Per-Dataset Savepoint)")]
    DEDUP -->|"Identical"| SKIP["Skip Idempotently"]
    DEDUP -->|"Different Values"| CONF["Quarantine as<br/>CONFLICTING_EXISTING_RECORD"]
    DB --> RUN["ingestion_runs + audit_logs"]
    QUAR --> RUN
    SKIP --> RUN
    CONF --> RUN
```

## Strict Dependency Order

1. `customers.csv` → `customers`
2. `devices.csv` → `devices` *(FK: `customer_id`)*
3. `login_events.csv` → `login_events` *(FK: `customer_id`, `device_id`)*
4. `transactions.csv` → `transactions` *(FK: `customer_id`, `device_id`)*
5. `reviewed_outcomes.csv` → `reviewed_outcomes` *(FK: `customer_id`, strictly post-period; isolated from feature/risk engines)*

## Idempotency & Conflict Safety

- **Layer 1 (In-memory batch check)**: Intra-file duplicate source IDs are detected immediately; identical repeats increment `duplicates_skipped`, differing repeats are quarantined with `CONFLICTING_EXISTING_RECORD`.
- **Layer 2 (Existing DB comparison)**: Existing rows are compared field-by-field after normalization; identical repeats skip cleanly, conflicting rows are **never silently overwritten** and are quarantined with the exact differing field list.
- **Layer 3 (SQLite constraints)**: Primary keys, foreign keys (`PRAGMA foreign_keys=ON`), and unique SHA-256 quarantine fingerprints prevent duplicate persistence or orphan rows.

## Transaction Safety & Interrupted-Run Recovery

- All required CSV headers are validated **before** mutating domain tables.
- Each dataset runs inside a SQLAlchemy nested savepoint (`db.begin_nested()`).
- Unexpected DB or constraint failures roll back cleanly and mark the `ingestion_runs` entry `failed` with an audit event.
- `recover_stale_running_runs(db)` transitions orphaned `running` runs to `failed` and logs `ingestion_recovered`.
