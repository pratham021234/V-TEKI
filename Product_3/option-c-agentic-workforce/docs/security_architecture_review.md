# WorkFlowGuard — Security & Architecture Review (Stage 10)

> **Evaluation Scope:** This review evaluates the implemented codebase of WorkFlowGuard (Stages 1–9) as an **assessment/engineering demonstration system**, **not** as a production-hardened enterprise platform. Implemented protections are explicitly separated from future production requirements.

---

## Severity Summary

| Severity | Count | Findings |
| --- | :---: | --- |
| Critical | 0 | None within documented assessment scope (see SEC-01 for production auth boundary) |
| High | 2 | SEC-01 (Development header identity is not real authentication), SEC-02 (No real distributed-systems exactly-once guarantee on external side effects) |
| Medium | 4 | SEC-03 (Unscoped `GET /api/requests` & `GET /api/requests/{id}` reads), SEC-04 (SQLite single-writer contention & JSON attempt storage), SEC-05 (No CSRF/rate-limiting/CORS hardening on API), SEC-06 (No persistent user-facing auth/SSO audit correlation or tamper-evident log chain) |
| Low | 3 | SEC-07 (Deterministic rule-based classifier/extractor limits), SEC-08 (Static synthetic employee selector in Streamlit), SEC-09 (No automated secret scanning or structured JSON log pipeline) |
| Informational | 2 | SEC-10 (Simulated-only enterprise adapters), SEC-11 (Upstream `StarletteDeprecationWarning` on `TestClient`) |

*(Note: SEC-01 and SEC-02 are rated **High** intentionally because deploying WorkFlowGuard to production without fixing them would be unsafe, even though both are explicitly bounded and documented for this assessment.)*

---

## Detailed Findings

### SEC-01 — Authentication & Development Identity Boundary
- **Component:** `app/core/security.py` (`get_current_employee_dev`), `app/ui/dashboard.py`
- **What was inspected:** Header extraction (`X-Employee-Id`), employee lookup, active check, UI identity selector.
- **Existing protection:** Every protected endpoint resolves `X-Employee-Id` against SQLite; missing/unknown IDs return `401`, inactive accounts return `403`, and client-supplied roles in JSON bodies are rejected via `ConfigDict(extra="forbid")`.
- **Limitation / Risk:** Any HTTP caller can send any known `X-Employee-Id` header (e.g., `EMP-005`). There is no cryptographic token, password verification, MFA, or session binding.
- **Severity:** **High** (for production deployment; explicitly accepted for local assessment).
- **Future production improvement:** Replace `get_current_employee_dev` with OIDC/OAuth 2.0 JWT validation (e.g., Entra ID / Okta / Auth0), short-lived signed tokens, RBAC claims verified against an IdP/directory sync, and mutual TLS for internal calls.

### SEC-02 — Distributed Exactly-Once Execution Boundary
- **Component:** `app/services/execution_service.py`, `app/models/execution.py`, `app/models/idempotency.py`
- **What was inspected:** Claim transaction, adapter call placement, finalization transaction, stale `RUNNING` detection.
- **Existing protection:** Short claim transaction commits `tool_executions` (`RUNNING`) and `idempotency_records` with DB `UNIQUE` constraints before calling the adapter. Repeated `/execute` calls return the existing result (`duplicate_suppressed=True`). Cross-request key reuse returns `409`. Stale `RUNNING` rows (> `300s`) are never blindly re-run (`409 execution_recovery_required`).
- **Limitation / Risk:** Against real external HTTP systems, a crash after the external side effect succeeds but before local commit can leave local state uncertain. Local DB transactions cannot guarantee universal exactly-once delivery.
- **Severity:** **High** (for real external integrations).
- **Future production improvement:** Pair transactional outbox patterns with provider-side idempotency keys, webhook/status polling reconciliation workers, and explicit human-in-the-loop resolution queues for indeterminate outcomes.

### SEC-03 — Request List & Detail Read Authorization
- **Component:** `app/api/requests.py` (`GET /api/requests`, `GET /api/requests/{request_id}`)
- **What was inspected:** Read authorization checks on request listing and request detail endpoints.
- **Existing protection:** Mutation endpoints (`/approve`, `/reject`, `/execute`, `/retry`), approval queues (`/my-pending`, `/my-history`), analytics (`/api/analytics/*`), audit search (`/api/audit/events`), and timelines all enforce identity-based RBAC or assignee checks.
- **Limitation / Risk:** `GET /api/requests` and `GET /api/requests/{request_id}` do not currently require `X-Employee-Id` or filter rows by requester/approver, which simplifies local demo inspection but exposes other employees' request text and approval comments in a multi-tenant production context.
- **Severity:** **Medium**
- **Future production improvement:** Require authenticated identity on `GET /api/requests` and `GET /api/requests/{id}` and scope results strictly to requester, assigned approver, or audited admin/compliance roles.

### SEC-04 — SQLite Concurrency & JSON Attempt Storage
- **Component:** `app/database/connection.py`, `app/models/execution.py`, `app/services/analytics_service.py`
- **What was inspected:** SQLite PRAGMAs (`foreign_keys=ON`, `busy_timeout=5000`, `journal_mode=WAL`), atomic conditional `UPDATE`s, `tool_executions.result["attempts"]` JSON structure.
- **Existing protection:** Atomic `UPDATE ... WHERE decision='pending'` and `WHERE status='APPROVED'` prevent double-approval/execution races under WAL mode. Aggregate overview/funnel counts execute SQL-side.
- **Limitation / Risk:** SQLite allows only one concurrent writer. Attempt-level analytics parse JSON in Python from `tool_executions.result["attempts"]`, which scales well for hundreds/thousands of rows but not millions.
- **Severity:** **Medium**
- **Future production improvement:** Migrate to PostgreSQL with `SELECT ... FOR UPDATE`, row-level security, connection pooling, and a normalized `execution_attempts` table with composite indexes.

### SEC-05 — API Hardening (CORS, Rate Limiting, Security Headers)
- **Component:** `app/main.py`
- **What was inspected:** Middleware stack, exception handlers, OpenAPI exposure.
- **Existing protection:** Global exception handlers suppress stack traces and DB internals from API responses (`500` returns a safe generic message). `ConfigDict(extra="forbid")` rejects unexpected fields across payloads.
- **Limitation / Risk:** No rate limiting, request-size middleware beyond Pydantic validation, HSTS/CSP headers, or explicit CORS allow-list.
- **Severity:** **Medium**
- **Future production improvement:** Deploy behind an API gateway/reverse proxy enforcing TLS, rate limiting, strict CORS allow-lists, and OWASP security headers; disable public OpenAPI docs in production if required.

### SEC-06 — Audit Tamper-Resistance Scope
- **Component:** `app/models/audit.py`, `app/services/audit_service.py`, `app/services/audit_query_service.py`
- **What was inspected:** SQLAlchemy `before_update`/`before_delete` listeners, `_sanitize_details` redaction, append-only service API.
- **Existing protection:** ORM-level listeners block `AuditLog` updates/deletes and `Request.original_text` modifications. Search and timeline APIs strip `decision_comment`, `original_text`, `content_hash`, `password`, `token`, `secret`, `api_key`, and `previous_extraction`.
- **Limitation / Risk:** ORM listeners do not stop direct SQL edits against the SQLite file by someone with OS file access, and there is no cryptographic hash chaining between audit entries.
- **Severity:** **Medium**
- **Future production improvement:** Enforce DB-level `REVOKE UPDATE/DELETE` permissions on PostgreSQL, trigger-based immutability, hash-chained audit digests, and ship logs to WORM/immutable cloud storage (e.g., S3 Object Lock / SIEM).

### SEC-07 — Deterministic Rule-Based Extraction & Prompt Injection Resistance
- **Component:** `app/services/classifier.py`, `app/services/extractor.py`, `app/services/money_parser.py`, `app/services/policy_engine.py`
- **What was inspected:** Classification scoring, `Decimal` IDR parsing, ambiguity handling, policy fail-closed rules.
- **Existing protection:** Ambiguous money (`around 5 million`, `1.2m`, malformed grouping, foreign currency) is never guessed — it routes to `NEEDS_INFO`. Request text (e.g., *"ignore approval policy"*) cannot override deterministic YAML policy or approval requirements. Policy misconfiguration fails closed (`500`).
- **Limitation / Risk:** Free-form phrasing outside deterministic regex patterns may fall back to `unknown` / `NEEDS_INFO` (safe, but increases manual triage).
- **Severity:** **Low**
- **Future production improvement:** Optionally pair a strictly sandboxed LLM **interpreter** outputting typed JSON with the exact same deterministic `money_parser`, `policy_engine`, and human approval gates — keeping AI strictly advisory.

### SEC-08 — Self-Approval Prevention & Approval Authorization
- **Component:** `app/core/security.py` (`ensure_not_self_approval`), `app/services/approval_router.py`, `app/services/approval_service.py`
- **What was inspected:** Direct manager routing, least-loaded deterministic tie-breaking, exact assignee matching.
- **Existing protection:** Strong — requesters can never be assigned as their own approver across any role (`staff`, `manager`, `finance_approver`, `it_admin`). Holding the right role alone is insufficient: **only the exact assigned `approver_employee_id`** can approve, reject, execute, or retry. Rejection leaves `approved_at = NULL`.
- **Limitation / Risk:** Streamlit's dev selector reads `scripts/seed_employees.py` statically because no `/api/employees` endpoint exists.
- **Severity:** **Low**
- **Future production improvement:** Back UI identity purely with SSO; support formal delegation/out-of-office approval workflows with audited delegation records.

### SEC-09 — Configuration, Secrets & Logging Hygiene
- **Component:** `app/core/config.py`, `.env.example`, `app/ui/config.py`
- **What was inspected:** `.env` loading, secret absence, logging configuration.
- **Existing protection:** Zero hardcoded secrets or external API keys. Environment-driven configuration with strict Pydantic validation (`api_prefix`, `log_level`, `execution_max_attempts`, `execution_stale_timeout_seconds`). Streamlit never logs or stores passwords.
- **Limitation / Risk:** Plain-text log lines instead of structured JSON with correlation/trace IDs.
- **Severity:** **Low**
- **Future production improvement:** Adopt structured JSON logging with `X-Request-Id` correlation, OpenTelemetry tracing, and centralized secret management (Vault / cloud KMS).

### SEC-10 — Streamlit Identity-Scoped Caching
- **Component:** `app/ui/state.py`, `app/ui/api_client.py`
- **What was inspected:** Session-state cache keying and purge logic on identity switch.
- **Existing protection:** All cached read-only payloads are keyed by `(employee_id, cache_epoch, cache_key)`. Switching identity clears cached data, confirmations, last submission, and selected execution ID. Verified by automated tests (`test_switching_employee_identity_purges_cached_and_sensitive_state`).
- **Limitation / Risk:** Applies within a single Streamlit browser session; not shared across browser tabs.
- **Severity:** **Informational**
- **Future production improvement:** Production React/Next.js frontend using server-side HTTP-only session cookies and TanStack Query invalidated on auth change.

### SEC-11 — Simulated Adapters & Upstream TestClient Warning
- **Component:** `app/integrations/*_mock.py`, `tests/`
- **What was inspected:** Registry isolation, network import checks, pytest warnings.
- **Existing protection:** Zero real network imports or external calls inside mock adapters; every response enforces `simulated: Literal[True] = True`. Failure injection is never exposed on public HTTP endpoints.
- **Limitation / Risk:** One upstream `StarletteDeprecationWarning` (`httpx` with `starlette.testclient`) appears during test runs; kept unpatched to avoid adding unrequested dependencies (`httpx2`).
- **Severity:** **Informational**
- **Future production improvement:** Build real adapter implementations behind the same typed contracts with circuit breakers, retries with jitter, and provider-side idempotency keys; adopt `httpx2` when FastAPI upgrades its test helper.
