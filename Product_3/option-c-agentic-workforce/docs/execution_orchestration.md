# WorkFlowGuard — Execution Orchestration, Idempotency & Failure Recovery (Stage 7)

> **Important Notice:** All executions target Stage 6's **local deterministic mock adapters**. No real ERP payment, IAM account provisioning, HR leave registration, or procurement purchase order is ever executed.
>
> The `X-Employee-Id` header remains a **development/assessment synthetic identity mechanism**, not production authentication.

## Execution Lifecycle

```text
APPROVED ──► EXECUTING ──► COMPLETED   (terminal)
                 │
                 ▼
               FAILED ──► (explicit bounded retry, max 3 attempts) ──► EXECUTING ──► COMPLETED | FAILED
```

`SUBMITTED`, `VALIDATING`, `NEEDS_INFO`, `PENDING_APPROVAL`, `REJECTED`, and `COMPLETED` requests can never execute as new operations. `REJECTED` and `COMPLETED` are strictly terminal.

## Eligibility & Authorization Checks

Before claiming an execution or invoking any adapter, `execution_service.py` independently verifies against SQLite:

1. Request exists and status is `APPROVED` (or `FAILED` for retry).
2. Persisted `Approval` exists with `decision == "approved"`, non-null `approved_at`, and non-empty `approval_policy_version`.
3. Approver is active, differs from the requester (self-approval forbidden), and still holds `approval.required_role`.
4. Caller (`X-Employee-Id`) is the **exact assigned approver** (`actor.id == approval.approver_employee_id`). Requesters and unrelated employees receive `403`.
5. Request category is registered in `IntegrationRegistry`.
6. Persisted extraction satisfies the Stage 6 adapter payload contract without fabricating missing fields.

## Short Transaction Boundaries

1. **Claim transaction (short write):** Atomically updates `requests.status` (`APPROVED -> EXECUTING`), inserts `tool_executions` (`status='RUNNING'`) and `idempotency_records`, appends `EXECUTION_REQUESTED` & `EXECUTION_STARTED`, and **commits** before calling the adapter.
2. **Adapter simulation (no DB write lock):** Calls `adapter.simulate(payload)` strictly outside any write transaction.
3. **Finalization transaction (short write):** Appends the attempt entry to `tool_executions.result["attempts"]`, updates `status`, `external_reference` (`None` on failure), `idempotency_records.response_data`, `requests.status`, and appends the outcome audit event.

## Durable Idempotency & Distributed-Systems Boundary

- Default logical execution key: `EXEC:<request_id>:<operation_name>`.
- Enforced by database `UNIQUE` constraints on both `tool_executions.execution_key` and `idempotency_records.idempotency_key`.
- Repeated `/execute` calls after `SUCCEEDED` or `FAILED` return the existing record (`duplicate_suppressed=True`) and emit `EXECUTION_DUPLICATE_SUPPRESSED`.
- Cross-request reuse of an `Idempotency-Key` header is rejected with `409` (`cross_request_idempotency_conflict`).
- **Distributed-systems limitation:** A database transaction cannot provide universal exactly-once execution against an arbitrary external network if a process crashes after an external side effect but before committing the result locally. WorkFlowGuard provides deterministic simulation safety via stable keys, idempotent SHA-256 simulated references, persisted execution claims, and stale-execution detection. Real production integrations require external idempotency keys, transactional outbox patterns, and reconciliation jobs.

## Controlled Retry & Crash Recovery

- Default `EXECUTION_MAX_ATTEMPTS = 3` (configurable via env var).
- Retries require explicit `POST /api/requests/{request_id}/retry` by the assigned approver.
- Reuses the original logical `execution_key`, never modifies or creates `Approval` records, and retains every prior failed attempt in `tool_executions.result["attempts"]`.
- **Stale execution recovery:** Any `RUNNING` execution older than `EXECUTION_STALE_TIMEOUT_SECONDS` (default `300s`) is **never** blindly re-invoked; it is flagged `recovery_required=True`, audited as `EXECUTION_RECOVERY_REQUIRED`, and returns `409` (`execution_recovery_required`) for manual inspection.

## API Routes

| Method | Path | Purpose | Access |
| --- | --- | --- | --- |
| `POST` | `/api/requests/{request_id}/execute` | Execute an `APPROVED` request | Assigned approver (`X-Employee-Id`) |
| `POST` | `/api/requests/{request_id}/retry` | Retry a `FAILED` execution (bounded) | Assigned approver (`X-Employee-Id`) |
| `GET` | `/api/requests/{request_id}/execution` | Read execution record by request ID | Requester or assigned approver |
| `GET` | `/api/executions/{execution_id}` | Read execution record by execution ID | Requester or assigned approver |

All request bodies use `ConfigDict(extra="forbid")`; callers cannot supply `approved`, `approver_id`, `adapter`, `external_reference`, or `failure_mode`.
