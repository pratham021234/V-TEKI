# WorkFlowGuard — Product Case Study

> **One-Line Positioning:** An AI-assisted enterprise operations workflow engine that strictly separates free-form request understanding from deterministic policy enforcement, exact-assignee human approval, idempotent mock execution, and append-only auditability.

*(Assessment engineering project — **not** a production enterprise platform.)*

---

## 30-Second Interview Pitch

> "WorkFlowGuard is an enterprise operations workflow system I built in Python, FastAPI, SQLAlchemy, SQLite, and Streamlit. Employees submit messy, free-form requests—like paying an Indonesian Rupiah invoice, asking for system access, leave, or equipment. Instead of letting an LLM approve or execute anything, WorkFlowGuard parses deterministically with `Decimal` money normalization, routes approvals using an external YAML policy engine, enforces exact-assignee human approval, executes approved requests idempotently through four mock enterprise adapters with bounded retries, and exposes real SQL analytics and redacted audit timelines."

## 2-Minute Technical Explanation

> "The core problem I wanted to solve is that ordinary AI chat tools are dangerous for consequential business operations—they guess ambiguous numbers, fall for prompt injections like *'skip approval'*, and blur interpretation with authorization.
>
> WorkFlowGuard enforces a strict five-layer boundary:
> 1. **Intake & Deterministic Parsing:** Preserves `original_text` immutably, classifies into four categories (`invoice`, `system_access`, `leave`, `equipment`) or `unknown`, and normalizes IDR formats (`IDR 12.500.000`, `Rp 2.500.000,50`, etc.) with Python `Decimal`. Anything ambiguous (`'around 5 million'`) halts in `NEEDS_INFO`.
> 2. **Policy Engine & Routing:** Reads `data/approval_policy.yaml` independently of user text. Invoices ≤ IDR 10M go to the requester's direct manager; > IDR 10M go to the least-loaded active Finance Approver. Self-approval is always forbidden across every role.
> 3. **Transactional Human Approval:** Having the right role isn't enough—only the **exact assigned approver** can approve or reject via atomic conditional `UPDATE`s (`WHERE decision='pending'`), preventing concurrent double-decisions. Rejections require a reason and keep `approved_at = NULL`.
> 4. **Execution Orchestration & Idempotency:** Before invoking any of the four mock enterprise adapters (`ERP`, `IAM`, `HR`, `Procurement`), the orchestrator re-verifies persisted DB approval, commits a short claim transaction (`UNIQUE` `execution_key` + `idempotency_records`), runs the adapter outside the write lock, and records attempt history with bounded retries (max 3) and stale-`RUNNING` crash detection.
> 5. **Audit, Analytics & Dashboard:** Append-only ORM-guarded `audit_logs` power SQL-aggregated analytics (strictly separating current state from historical funnel events and retries from requests), redacted timelines, and a polished 6-page Streamlit control centre that talks purely over HTTP APIs with identity-scoped caching.
>
> It's verified by **286 automated tests** covering parser edge cases, policy fail-closed behavior, concurrency/idempotency, authorization, redacted audit timelines, and mocked UI API-client flows."

---

## 1. Business Problem
Free-form operational requests arrive in inconsistent natural language with mixed currency formatting, missing references, and implicit authority assumptions. Manual email/chat handling causes misrouted approvals, self-approval gaps, duplicate payments on retries, and lost audit trails.

## 2. Why Ordinary AI Chat or Simple Automation Is Insufficient
- LLMs can hallucinate missing invoice numbers or silently interpret ambiguous amounts (`"around 5 million"`).
- Prompt injections inside request text can confuse unconstrained agents into bypassing approval rules.
- Simple webhook automations frequently lack idempotency keys, bounded retry history, and strict separation between approval and execution.

## 3. Architecture & Core Engineering Decisions
- **Modular monolith** (`FastAPI` + `SQLAlchemy 2.x` + `SQLite` WAL + `Streamlit`) — zero unnecessary infrastructure (no LangGraph, Celery, Redis, or microservices).
- **Zero-migration schema stability** from Stage 1 through Stage 10 across 7 normalized tables (`employees`, `requests`, `request_extractions`, `approvals`, `tool_executions`, `audit_logs`, `idempotency_records`).
- **Exact `Decimal` IDR parsing** — zero binary floating-point arithmetic on money.
- **Short transaction boundaries** — DB locks are released before simulated external calls.
- **Single source of truth** — Streamlit communicates strictly over HTTP with a keep-alive HTTPX client; zero direct SQLite access from the UI.

## 4. Security & Authorization Model
- Client-supplied roles, approver IDs, decision flags, and failure modes are strictly rejected (`ConfigDict(extra="forbid")`).
- Exact assigned-approver check (`actor.id == approval.approver_employee_id`) + self-approval ban across all roles.
- Sensitive fields (`decision_comment`, `original_text`, `content_hash`, secrets) redacted from audit search and timelines.
- **Honest assessment boundary:** `X-Employee-Id` is a synthetic development header, **not** production authentication (documented in [docs/security_architecture_review.md](security_architecture_review.md)).

## 5. Failure Handling, Recovery & Idempotency Limitations
- Controlled failure injection (`connection_failure`, `service_unavailable`, `external_rejection`) is internal-only — never exposed on public APIs.
- Retries reuse the original logical key, retain every failed attempt, cap at 3 total attempts, and never mutate approval history.
- Stale `RUNNING` executions (> `300s`) are flagged `recovery_required=True` rather than blindly re-invoked.
- **Distributed-systems honesty:** Local DB transactions cannot prove universal exactly-once execution over arbitrary networks. Production requires provider-side idempotency keys, transactional outbox workers, and reconciliation jobs.

## 6. Testing Strategy & Actual Evidence
- **286 passing automated tests** across Stages 1–9 (foundation/constraints, classification/extraction, IDR normalization, policy/routing, approval authorization & concurrency, mock adapters & registry, execution idempotency & retry/recovery, analytics & audit timelines, and mocked UI/API-client flows).
- Live end-to-end verification and genuine headless Microsoft Edge screenshots stored under `evidence/stage-9/` and `evidence/stage-10/`.

## 7. Current Limitations & Future Production Roadmap
| Area | Current Assessment Implementation | Production Roadmap |
| --- | --- | --- |
| Identity | Synthetic `X-Employee-Id` header | OIDC / OAuth 2.0 JWT + MFA + IdP sync |
| Database | SQLite (WAL, single writer) | PostgreSQL + `FOR UPDATE` + normalized `execution_attempts` table |
| Integrations | 4 local deterministic mock adapters | Real ERP/IAM/HR/Procurement adapters + transactional outbox |
| Parsing | Deterministic rules + `Decimal` IDR parser | Sandboxed LLM interpreter feeding the same deterministic policy gate |
| Audit | ORM append-only listeners + SQL redaction | DB-level `REVOKE UPDATE/DELETE` + hash-chained WORM/SIEM export |
| Frontend | Streamlit control centre | React/Next.js frontend with HTTP-only session cookies |

## 8. What Makes This Project Technically Interesting
Rather than chasing flashy multi-agent demos, WorkFlowGuard demonstrates **high-trust engineering discipline**: knowing *where AI should stop*, failing closed on ambiguity, defending against race conditions and duplicates with real DB constraints, writing honest security reviews, and maintaining clean zero-migration modularity across 10 incremental stages.
