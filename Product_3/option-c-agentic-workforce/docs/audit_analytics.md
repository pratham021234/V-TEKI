# Audit Intelligence & Operational Analytics API (Stage 8)

> **Scope & Disclaimers:** All endpoints in Stage 8 are strictly **read-only**, derived solely from persisted SQLite records in `data/workflowguard.db` (zero hardcoded counts, zero fabricated metrics, zero schema migrations). All integration and execution metrics reflect **local deterministic mock adapters**, **not** real ERP, IAM, HR, or procurement systems. Authentication uses the development `X-Employee-Id` synthetic identity header, **not** production authentication.

---

## 1. Endpoints

All endpoints are mounted under `/api`:

| Method | Path | Access | Purpose |
| --- | --- | --- | --- |
| `GET` | `/api/analytics/overview` | `manager`, `finance_approver`, `it_admin` | Executive operational overview |
| `GET` | `/api/analytics/workflow-funnel` | `manager`, `finance_approver`, `it_admin` | Current-state counts vs. historical distinct-request audit counts |
| `GET` | `/api/analytics/categories` | `manager`, `finance_approver`, `it_admin` | Per-category request, approval, and simulated execution metrics |
| `GET` | `/api/analytics/integrations` | `manager`, `finance_approver`, `it_admin` | Simulated per-adapter attempt performance |
| `GET` | `/api/analytics/failures` | `manager`, `finance_approver`, `it_admin` | Failed attempts vs. logical failures, recovered, unresolved, exhausted retries |
| `GET` | `/api/analytics/approvals` | `manager`, `finance_approver`, `it_admin` | Privacy-safe aggregate approval metrics (no comments or PII) |
| `GET` | `/api/audit/events` | `manager`, `finance_approver`, `it_admin` | Paginated, filtered, read-only audit event search |
| `GET` | `/api/audit/requests/{request_id}/timeline` | Requester or assigned approver | Chronological lifecycle audit timeline for one request |
| `GET` | `/api/audit/executions/{execution_id}/timeline` | Requester, assigned approver, or privileged role | Combined audit events and attempt timeline for one execution |

---

## 2. Time-Window Semantics (UTC Inclusive)

Supported query parameters across analytics endpoints and `GET /api/audit/events`:

- `from` — Inclusive UTC start timestamp (must be timezone-aware ISO-8601, e.g., `2026-12-01T00:00:00Z`).
- `to` — Inclusive UTC end timestamp (must be timezone-aware ISO-8601).
- `period` — Preset window relative to current UTC time: `24h`, `7d`, `30d`, `90d`, or `all`.

Validation rules:
- Naive timestamps (missing timezone offset or `Z`) return **HTTP 422** (`naive_timestamp`).
- Ranges where `from > to` return **HTTP 422** (`invalid_time_range`).
- Unsupported `period` values return **HTTP 422**.
- Default when omitted is `period=all` (`from_utc=null`, `to_utc=null`).
- All returned timestamps are normalized to UTC with `inclusive: true` and `timezone: "UTC"`.

---

## 3. Metric Definitions & Denominators

### Executive Overview (`GET /api/analytics/overview`)
- `total_requests`: All-time count of rows in `requests`.
- `requests_in_window`: Count of `requests` whose `created_at` falls in the resolved time window.
- `requests_by_status` / `requests_by_category`: SQL `GROUP BY` distributions over requests in the window.
- `pending_approval_count`, `approved_count`, `rejected_count`: SQL `GROUP BY` counts from `approvals`.
- `completed_execution_count`, `failed_execution_count`, `currently_executing_count`: SQL `GROUP BY` counts from `tool_executions` (`SUCCEEDED`, `FAILED`, `RUNNING`).
- `total_execution_attempts`: Count of attempt records in `tool_executions.result["attempts"]` (fallback: sum of `attempt_number`).
- `retry_count`: `sum(max(0, attempt_number - 1))` across logical `tool_executions`. **Retries are never counted as separate requests.**
- `execution_success_rate`: `completed_execution_count / (completed_execution_count + failed_execution_count)` (`null` when denominator is `0`).
- `execution_failure_rate`: `failed_execution_count / (completed_execution_count + failed_execution_count)` (`null` when denominator is `0`).
- `average_execution_duration_ms`: Mean of non-negative numeric `duration_ms` across attempt records (`null` if unavailable).
- `approval_rate`: `approved_count / (approved_count + rejected_count)` (`null` when denominator is `0`).
- `needs_info_count`: Count of requests currently in `NEEDS_INFO` within the window.
- `policy_blocked_count`: Distinct `request_id` count with `POLICY_EVALUATION_BLOCKED` in `audit_logs`.
- `idempotency_record_count`: Count of `idempotency_records` in the window.

### Workflow Funnel (`GET /api/analytics/workflow-funnel`)
Explicitly separates:
- `current_state_counts`: Partition of requests in the window by their latest persisted status (`WORKFLOW_STATES`).
- `historical_event_counts`: Distinct `request_id` count with at least one matching audit event per stage. Because a request traverses multiple stages, **historical counts are non-additive**. For `COMPLETED`, both `EXECUTION_SUCCEEDED` and `EXECUTION_RETRY_SUCCEEDED` are unioned without double-counting.

### Category Analytics (`GET /api/analytics/categories`)
Includes `invoice`, `system_access`, `leave`, `equipment` (plus `unknown` / `unclassified` when present).
- `execution_success_rate`: `completed_executions / (completed_executions + failed_executions)` with explicit `success_rate_denominator`.

### Simulated Integration Analytics (`GET /api/analytics/integrations`)
Aggregates attempt-level metrics per `integration_name` from `tool_executions.result["attempts"]`:
- `failure_rate`: `failed_attempts / total_attempts` (`null` if `0`).
- `average_duration_ms`: Mean of valid non-negative attempt durations (`null` if unavailable).
- `most_recent_attempt_at`: Latest `completed_at` (or `started_at`) parsed as UTC.
- `top_failure_codes`: Frequency map of structured `error_code` values on failed attempts.
- Explicitly marked `simulated: true` with a disclaimer that metrics do not represent real external SLAs.

### Failure & Retry Analytics (`GET /api/analytics/failures`)
Distinguishes:
- `failed_attempts`: Individual attempt records with `status == "FAILED"`.
- `failed_logical_executions`: Distinct `tool_executions` that experienced at least one failed attempt or currently have `status == "FAILED"`.
- `recovered_executions`: Logical executions that had at least one failed attempt but later reached `SUCCEEDED`.
- `unresolved_failed_executions`: Logical executions currently in `FAILED`.
- `retry_recovery_rate`: `recovered_executions / failed_logical_executions` (`null` if `0`).
- `recovery_required_count`: Executions flagged `recovery_required: true`.
- `exhausted_retry_count`: Currently `FAILED` executions with `attempt_number >= max_attempts`.

### Approval Analytics (`GET /api/analytics/approvals`)
Privacy-safe aggregates only (no approval comments, employee IDs, names, or emails):
- `pending_count`, `approved_count`, `rejected_count`, `throughput_count` (`approved + rejected`).
- `by_category` and `by_approver_role` decision breakdowns.
- `average_decision_time_seconds`: Computed from `approved_at - created_at` for approvals and `extracted_data.approval_decision.decided_at - created_at` for rejections (only valid non-negative intervals).
- `oldest_pending_age_seconds`: Age of the oldest pending approval relative to current UTC time.

---

## 4. Audit Event Search & Timelines

### `GET /api/audit/events`
Filters: `request_id` (human-readable or UUID), `action`, `actor_id`, `category`, `outcome` (`success` | `failure` | `info`), `from`, `to`, `period`, `sort` (`asc` | `desc`), `page` (`>= 1`), `page_size` (`1..100`).

Guarantees:
- Read-only; append-only `audit_logs` listeners remain untouched.
- Deterministic ordering by `(timestamp, audit_logs.rowid)` on SQLite (fallback `id`), preventing scrambled same-millisecond events.
- Safe handling of historical records with missing optional JSON keys.
- Sensitive keys redacted from `safe_details`: `decision_comment`, `original_text`, `content_hash`, `password`, `token`, `secret`, `api_key`, and `previous_extraction`. Only scalar values and short string lists are exposed.

### `GET /api/audit/requests/{request_id}/timeline`
Chronological list of persisted `AuditLog` entries for the request. Missing lifecycle stages are never fabricated.

### `GET /api/audit/executions/{execution_id}/timeline`
Combines `EXECUTION_%` audit events scoped to the execution with attempt summaries from `tool_executions.result["attempts"]`, ordered chronologically without exposing raw simulation payloads.

---

## 5. Authorization & Privacy Rules

- Identity is resolved strictly from SQLite via the development `X-Employee-Id` header (`get_current_employee_dev`).
  - Missing or unknown `X-Employee-Id` -> **HTTP 401**.
  - Inactive employee -> **HTTP 403**.
- **Privileged roles** (`manager`, `finance_approver`, `it_admin`): allowed on all 6 `/api/analytics/*` endpoints, `GET /api/audit/events`, and `GET /api/audit/executions/{execution_id}/timeline`.
- **`staff` role**: denied (**HTTP 403**) on all 6 `/api/analytics/*` endpoints and `GET /api/audit/events`.
- **Request timeline**: restricted strictly to the **requester** or the **assigned approver** (**HTTP 403** for unrelated employees, including unrelated managers).
- **Execution timeline**: restricted to the **requester**, **assigned approver**, or **privileged roles** (**HTTP 403** for unrelated staff).
- **Forbidden override query params**:
  - On `/api/analytics/*` and timeline endpoints: `employee_id`, `approver_id`, `role`, `actor_id` -> **HTTP 403**.
  - On `GET /api/audit/events`: `employee_id`, `approver_id`, `role` -> **HTTP 403** (`actor_id` is an authorized search filter for privileged roles).

---

## 6. Query Performance & Limitations

- Aggregate counts (`requests_by_status`, `requests_by_category`, approval decisions, execution statuses, distinct `POLICY_EVALUATION_BLOCKED` requests, funnel counts, and pagination totals) run **database-side** in SQL via `GROUP BY`, `COUNT`, and `COUNT(DISTINCT ...)`.
- Python-side JSON parsing is isolated strictly to `tool_executions.result["attempts"]` for attempt-level metrics, avoiding full-table scans of `audit_logs`.
- Existing Stage 1 indexes (`ix_audit_logs_request_timestamp`, `ix_audit_logs_timestamp`, `ix_audit_logs_action`, `ix_audit_logs_actor_id`, `ix_requests_created_at`) cover all primary filter patterns; no schema migrations were required.
- **Known limitations:**
  - Historical `approval_decision.decided_at` for rejections is read from `request_extractions.extracted_data` because `approvals.approved_at` remains `NULL` for rejections by design.
  - Because `tool_executions.result` is stored as JSON in SQLite, attempt-level aggregations over tens of thousands of executions would benefit from a normalized `execution_attempts` table in a future production PostgreSQL deployment.
  - Synthetic `X-Employee-Id` auth is for assessment demonstration only.
