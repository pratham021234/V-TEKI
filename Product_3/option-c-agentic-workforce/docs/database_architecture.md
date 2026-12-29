# WorkFlowGuard — Database Architecture (Stage 1)

## Entity-Relationship Diagram

```mermaid
erDiagram
    employees ||--o{ employees : "manager_id -> id"
    employees ||--o{ requests : "employee_id -> id"
    employees ||--o{ approvals : "approver_employee_id -> id"
    requests ||--o{ request_extractions : "request_id -> id"
    requests ||--o{ approvals : "request_id -> id"
    requests ||--o{ tool_executions : "request_id -> id"
    requests ||--o{ audit_logs : "request_id -> id"
    requests ||--o{ idempotency_records : "request_id -> id"
```

## Key Design Decisions

- **SQLite Foreign-Key Enforcement**: Every SQLite DBAPI connection executes `PRAGMA foreign_keys = ON;`, `PRAGMA busy_timeout = 5000;`, and `PRAGMA journal_mode = WAL;` in `app/database/connection.py`.
- **Surrogate UUID Primary Keys + Business Keys**: All seven tables use UUID strings (`String(36)`) for immutable primary keys while exposing unique human-readable identifiers (`employee_id`, `request_id`, `event_id`, `execution_key`, `idempotency_key`).
- **Monetary Precision**: `request_extractions.amount` uses `Numeric(18, 2)` rather than floating-point numbers.
- **Database CHECK Constraints**: Allowed workflow states, employee roles, approver roles, request categories, approval decisions, execution statuses, non-negative amounts, positive leave duration, confidence range `[0.0, 1.0]`, and non-empty strings are enforced at the database layer directly from `app/core/states.py`.
- **Referential History Preservation**: Foreign keys referencing `requests` and `employees` (from historical records) use `ON DELETE RESTRICT` so workflow history, approvals, executions, audit entries, and idempotency records cannot be silently cascade-deleted.
- **Immutable Original Text & Append-Only Audit Logs**:
  - `Request` guards `original_text` against ORM mutation after initial creation.
  - `AuditLog` registers `before_update` and `before_delete` ORM listeners that reject updates and deletions.
  - `audit_logs.actor_id` is stored as a string identifier (not an FK) so system actors and rejected unknown actor attempts remain auditable.
- **Duplicate Protection Foundations**:
  - `requests.idempotency_key` is unique and indexed.
  - `idempotency_records.idempotency_key` is unique and indexed with a composite index on `(idempotency_key, content_hash)`.
  - `tool_executions.execution_key` is unique and indexed.
