# WorkFlowGuard — Architecture Overview

WorkFlowGuard is a single-repository, modular Python enterprise operations workflow system demonstrating **separation of concerns between request interpretation, deterministic policy enforcement, human authorization, idempotent execution, and append-only auditability**.

## High-Level System Architecture

```text
┌─────────────────────────────────────────────────────────────────────────┐
│ Streamlit Operations Dashboard (Stage 9) — app/ui/                      │
│  Overview · Requests · New Request · My Approvals · Executions · Audit  │
│  (HTTPX keep-alive client, X-Employee-Id header, zero direct DB access) │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │ HTTP / JSON (REST)
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ FastAPI Backend (app/main.py, app/api/)                                 │
│  /health · /api/requests · /api/approvals · /api/executions             │
│  /api/analytics/* · /api/audit/*                                        │
└───────────────────────────────┬─────────────────────────────────────────┘
                                │
        ┌───────────────────────┼───────────────────────┐
        ▼                       ▼                       ▼
┌───────────────┐      ┌─────────────────┐     ┌──────────────────┐
│ Intake & Parse│      │ Policy & Human  │     │ Execution & Mock │
│ (Stages 2–3)  │─────►│ Approval (S4–5) │────►│ Integrations S6–7│
│ classifier.py │      │ policy_engine.py│     │ execution_svc.py │
│ extractor.py  │      │ approval_rtr.py │     │ registry.py      │
│ money_parser  │      │ approval_svc.py │     │ 4 mock adapters  │
└───────┬───────┘      └────────┬────────┘     └────────┬─────────┘
        └───────────────────────┼───────────────────────┘
                                ▼
┌─────────────────────────────────────────────────────────────────────────┐
│ SQLAlchemy 2.x + Persistent SQLite (WAL, PRAGMA foreign_keys = ON)      │
│  7 tables · CHECK constraints · UNIQUE idempotency keys · append-only   │
│  audit_logs (ORM listeners) · Stage 8 SQL analytics & audit timelines   │
└─────────────────────────────────────────────────────────────────────────┘
```

## Key Architectural Invariants

1. **No AI Authority:** Request text is untrusted input. Classification/extraction cannot select an approver, waive policy, or trigger execution.
2. **Centralized State Machine (`app/core/states.py`):** Every transition is validated against `ALLOWED_STATE_TRANSITIONS`. `REJECTED`, `COMPLETED`, and `CANCELLED` are terminal.
3. **Policy vs. Routing vs. Approval vs. Execution Separation:**
   - `policy_engine.py` decides *whether* and *which role* is required.
   - `approval_router.py` assigns an eligible, active, non-self human approver.
   - `approval_service.py` enforces exact assignee approval/rejection.
   - `execution_service.py` re-verifies persisted DB approval before claiming an idempotent execution and invoking a mock adapter.
4. **Short Transaction Boundaries:** Database write locks are never held during mock adapter execution.
5. **Read-Only Analytics & Redacted Audit:** Stage 8 aggregates strictly from persisted SQLite data via SQL `GROUP BY`/`COUNT`, strips sensitive keys on search/timeline views, and marks all integration metrics as simulated.

## Detailed Component Docs

- [Database Architecture & ERD](database_architecture.md)
- [Mock Enterprise Integration Architecture (Stage 6)](integration_architecture.md)
- [Execution Orchestration, Idempotency & Recovery (Stage 7)](execution_orchestration.md)
- [Audit Intelligence & Operational Analytics API (Stage 8)](audit_analytics.md)
- [Streamlit Operational Dashboard (Stage 9)](streamlit_dashboard.md)
- [Security & Architecture Review (Stage 10)](security_architecture_review.md)
- [Demo Environment Guide](demo_environment.md)
- [8–12 Minute Demo Walkthrough](demo_walkthrough.md)
- [Product Case Study](product_case_study.md)
