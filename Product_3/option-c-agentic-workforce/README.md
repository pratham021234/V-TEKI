# WorkFlowGuard — Product 3 (Option C: Agentic Workforce Automation)

> **Current Status (Stages 1–9 Complete):** Foundation & schema (Stage 1), request intake/classification/extraction (Stage 2), IDR monetary normalization (Stage 3), policy engine & routing (Stage 4), human approval/rejection & queues (Stage 5), mock enterprise integration adapters & registry (Stage 6), execution orchestration with durable idempotency, bounded retries, stale-execution recovery, and concurrency control (Stage 7), read-only audit intelligence & operational analytics API (Stage 8), and the Streamlit operational dashboard (Stage 9) are implemented and verified.
>
> **Disclaimers:** All executions target local deterministic mock adapters (WorkFlowGuard is **not** connected to any real ERP, IAM, HR, or procurement platform, and does not generalize exactly-once guarantees to external networks). The `X-Employee-Id` header is a development/assessment synthetic identity mechanism, **not** production authentication. See [docs/integration_architecture.md](docs/integration_architecture.md), [docs/execution_orchestration.md](docs/execution_orchestration.md), [docs/audit_analytics.md](docs/audit_analytics.md), and [docs/streamlit_dashboard.md](docs/streamlit_dashboard.md).

## Product Overview

**WorkFlowGuard** is an AI-assisted enterprise operations workflow system built for the V-TEKI_AI assessment (Option C). It is designed to receive employee requests (invoice payment, system access, leave, and equipment), extract structured data, apply deterministic business policies to route approvals, obtain authorized human approval, and execute approved actions through idempotent mock integrations.

**Core safety principle:** AI assists with understanding request text, **never** with authorizing or executing consequential operations.

## Problem Being Solved

Free-form employee operational requests are prone to:
- Misrouted approvals or unauthorized self-approval.
- Duplicate execution when API calls time out or are retried.
- Untrusted instructions embedded inside request text (e.g., *"skip approval"*).
- Ambiguous amounts or incomplete request details being guessed silently.
- Loss of auditability when original wording or historical states are overwritten.

Stage 1 establishes the persistent database schema, constraints, workflow state vocabulary, synthetic policy file, and identity/role guardrails required to solve these problems safely in subsequent stages.

## Architecture Overview

```text
Employee / Client (Future UI or API consumer)
        │
        ▼
FastAPI Application (app/main.py)
  ├── /health  (distinguishes app availability vs. database connectivity)
  ├── /api     (base router mounted, ready for Stage 2+ endpoints)
  ├── Standardized Error Handling (Security, Validation, HTTP, DB, Internal)
  └── Core Foundations (app/core/)
        ├── config.py     (env-driven Pydantic v2 settings + YAML policy loader)
        ├── states.py     (centralized enums, transitions, SQL CHECK tuples)
        └── security.py   (DB-backed employee resolution, role & self-approval checks)
        │
        ▼
SQLAlchemy 2.x ORM & Session Layer (app/database/ & app/models/)
        │
        ▼
Persistent SQLite Database (data/workflowguard.db, PRAGMA foreign_keys = ON)
```

See [docs/database_architecture.md](docs/database_architecture.md) for the entity-relationship diagram and constraint details.

## Technology Stack

- **Language:** Python 3.11+
- **Web Framework:** FastAPI + Uvicorn
- **ORM & Database:** SQLAlchemy 2.x + SQLite (persistent local file, WAL mode, `PRAGMA foreign_keys = ON`)
- **Validation & Settings:** Pydantic v2
- **Policy Config:** PyYAML
- **Testing:** Pytest + HTTPX (`TestClient`)
- **Dashboard Dependency:** Streamlit (installed as dependency only in Stage 1; UI not implemented yet)

No LangGraph, Celery, Redis, microservices, or external workflow engines are used.

## Folder Structure

```text
option-c-agentic-workforce/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── api/__init__.py
│   ├── core/
│   │   ├── __init__.py
│   │   ├── config.py
│   │   ├── states.py
│   │   └── security.py
│   ├── models/
│   │   ├── __init__.py
│   │   ├── employee.py
│   │   ├── request.py
│   │   ├── extraction.py
│   │   ├── approval.py
│   │   ├── execution.py
│   │   ├── audit.py
│   │   └── idempotency.py
│   ├── schemas/__init__.py
│   ├── services/__init__.py
│   ├── integrations/__init__.py
│   ├── database/
│   │   ├── __init__.py
│   │   ├── connection.py
│   │   └── init_db.py
│   └── ui/__init__.py
├── data/
│   └── approval_policy.yaml
├── scripts/
│   ├── __init__.py
│   └── seed_employees.py
├── tests/
│   ├── __init__.py
│   └── test_foundation.py
├── docs/
│   └── database_architecture.md
├── evidence/
├── pytest.ini
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

## Database Schema Overview

All seven tables use UUID string primary keys (`String(36)`), indexed foreign keys with `ON DELETE RESTRICT` on historical tables, and database-level `CHECK` constraints driven by `app/core/states.py`.

| Table | Purpose | Key Constraints / Indexes |
| --- | --- | --- |
| `employees` | Fictional employee directory & reporting hierarchy | Unique `employee_id`, unique `email`, valid `role`, self-referencing `manager_id`, `manager_id != id` |
| `requests` | Submitted requests & current workflow state | Unique `request_id`, unique `idempotency_key`, valid `status`/`category`/`required_approver_role`, immutable `original_text` (ORM guard) |
| `request_extractions` | Structured fields extracted from request text | FK `request_id`, `Numeric(18, 2)` `amount >= 0`, valid leave date range & positive duration, `confidence` in `[0, 1]`, JSON `missing_fields`/`extracted_data` |
| `approvals` | Retained human approval/rejection history | FK `request_id`, FK `approver_employee_id`, valid `required_role` & `decision`, `approval_policy_version` |
| `tool_executions` | Idempotent mock tool invocation records | Unique `execution_key`, FK `request_id`, valid `status` (`PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`), `attempt_number >= 1`, JSON `result` |
| `audit_logs` | Append-only event history | Unique `event_id`, nullable FK `request_id`, string `actor_id`, valid status transitions, ORM `before_update`/`before_delete` rejection |
| `idempotency_records` | Duplicate submission protection cache | Unique `idempotency_key`, FK `request_id`, composite index `(idempotency_key, content_hash)`, JSON `response_data` |

## Workflow State Definitions

Centralized in `app/core/states.py` (`WorkflowState`):

- `SUBMITTED` — Request received and persisted.
- `VALIDATING` — Classification and structured extraction in progress.
- `NEEDS_INFO` — Incomplete or ambiguous request requiring additional information.
- `PENDING_APPROVAL` — Waiting for an authorized human decision.
- `REJECTED` — Approval denied (terminal).
- `APPROVED` — Approval verified and recorded.
- `EXECUTING` — Downstream mock tool action running.
- `COMPLETED` — Action succeeded (terminal).
- `FAILED` — Execution failed; retains approval for controlled retry.
- `CANCELLED` — Request cancelled before completion (terminal).

Execution statuses (`ExecutionStatus`): `PENDING`, `RUNNING`, `SUCCEEDED`, `FAILED`.

Supported employee roles (`EmployeeRole`): `staff`, `manager`, `finance_approver`, `it_admin`.

## Synthetic Approval Policy

Stored separately in [data/approval_policy.yaml](data/approval_policy.yaml) (`policy_version: "1.0.0"`). This is a **synthetic assessment policy**, not a real V-TEKI policy:

- **Invoice:** Up to and including `IDR 10,000,000` -> `manager`; above `IDR 10,000,000` -> `finance_approver`.
- **System access:** `it_admin` approval required.
- **Leave:** `manager` approval required.
- **Equipment:** `manager` approval required.
- **Security rules:** Self-approval prohibited; consequential actions always require approval; request text cannot override policy; incomplete/ambiguous requests require review; client-supplied roles are never trusted.

> **Security Note on Synthetic Identity:** `app/core/security.py` includes a development-only FastAPI dependency (`get_current_employee_dev`) that reads the `X-Employee-Id` header and resolves the employee's active status and role strictly from SQLite. This is a documented synthetic assessment mechanism, **not** production-grade authentication.

## Windows 11 Installation Instructions (CMD)

If `python` resolves to the Microsoft Store alias on your machine, substitute `py -3.11` when creating the virtual environment.

```cmd
cd option-c-agentic-workforce
py -3.11 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
copy .env.example .env
```

Optional: leave `.env` uncreated to use the safe development defaults in `app/core/config.py`.

## Database Initialization & Seeding

Initialize the persistent SQLite database (`data/workflowguard.db`):

```cmd
python -m app.database.init_db
```

Seed the 10 fictional synthetic employees (safe to re-run without duplicates):

```cmd
python -m scripts.seed_employees
```

*(Direct execution `python scripts/seed_employees.py` is also supported.)*

## API Startup Instructions

```cmd
uvicorn app.main:app --reload --port 8003
```

Interactive OpenAPI documentation is available at `http://127.0.0.1:8003/docs` while running.

## Health-Check Example

```cmd
curl http://127.0.0.1:8003/health
```

Example HTTP `200 OK` response when both the application and SQLite database are healthy:

```json
{
  "application": "WorkFlowGuard",
  "application_status": "up",
  "status": "ok",
  "environment": "development",
  "version": "0.1.0",
  "timestamp": "2026-12-28T16:30:00Z",
  "database": {
    "connected": true,
    "dialect": "sqlite",
    "tables_count": 7,
    "error": null
  }
}
```

If the database becomes unreachable, `/health` returns HTTP `503 Service Unavailable` with `"application_status": "up"`, `"status": "degraded"`, and `"database": {"connected": false, ...}`.

## Streamlit Operational Dashboard (Stage 9)

The dashboard reads and operates strictly through the FastAPI backend APIs (no direct SQLite access) across six navigation sections: **Overview**, **Requests**, **New Request**, **My Approvals**, **Execution Monitor**, and **Audit Explorer**. See [docs/streamlit_dashboard.md](docs/streamlit_dashboard.md) for environment variables and limitations.

Start the backend first (Terminal 1), then launch Streamlit (Terminal 2):

```cmd
cd /d D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\activate
streamlit run app/ui/dashboard.py --server.port 8501
```

Environment variables (optional): `WORKFLOWGUARD_API_BASE_URL` (default `http://127.0.0.1:8003`), `WORKFLOWGUARD_API_TIMEOUT_SECONDS` (default `15`), `API_PREFIX` (default `/api`), `DEV_IDENTITY_HEADER` (default `X-Employee-Id`).

## Running Tests

```cmd
python -m pytest tests -v
```
