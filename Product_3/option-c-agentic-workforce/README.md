<div align="center">

<h1>WorkFlowGuard</h1>

<p><strong>Policy-Driven Workforce Automation Engine</strong></p>

<p>
  <em>From natural-language employee requests to policy-governed, human-authorized, auditable workflow execution.</em>
</p>

<p>
  <img src="https://img.shields.io/badge/Python-3.11-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.11" />
  <img src="https://img.shields.io/badge/FastAPI-0.169-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI" />
  <img src="https://img.shields.io/badge/Streamlit-1.69-FF4B4B?style=flat-square&logo=streamlit&logoColor=white" alt="Streamlit" />
  <img src="https://img.shields.io/badge/SQLAlchemy-2.1-D71F00?style=flat-square&logo=sqlalchemy&logoColor=white" alt="SQLAlchemy 2" />
  <img src="https://img.shields.io/badge/SQLite-WAL-003B57?style=flat-square&logo=sqlite&logoColor=white" alt="SQLite" />
  <img src="https://img.shields.io/badge/Pydantic-v2-E92063?style=flat-square&logo=pydantic&logoColor=white" alt="Pydantic v2" />
  <img src="https://img.shields.io/badge/HTTPX-0.29-1D4ED8?style=flat-square" alt="HTTPX" />
  <img src="https://img.shields.io/badge/Altair-6.4-4C78A8?style=flat-square" alt="Altair" />
  <img src="https://img.shields.io/badge/Pytest-286%20passing-16A34A?style=flat-square&logo=pytest&logoColor=white" alt="Pytest 286 passing" />
</p>

<p>
  <a href="#architecture">Architecture</a> &middot;
  <a href="#product-screenshots">Screenshots</a> &middot;
  <a href="#quick-start-windows-cmd">Quick Start</a> &middot;
  <a href="docs/demo_walkthrough.md">Demo Walkthrough</a> &middot;
  <a href="docs/security_architecture_review.md">Security Review</a> &middot;
  <a href="docs/product_case_study.md">Case Study</a>
</p>

</div>

---

> **Engineering Scope Notice:** WorkFlowGuard is an **assessment and engineering demonstration system** (`option-c-agentic-workforce`), not a production enterprise deployment. All ERP, IAM, HR, and procurement integrations are **local deterministic mock adapters**, and the `X-Employee-Id` header simulates identity for local evaluation only. It does **not** use LLMs or agent frameworks in the implemented pipeline—interpretation, monetary normalization, policy routing, and authorization are deterministic and inspectable.

## Why WorkFlowGuard Exists

Employees submit operational requests in messy, free-form language:

> *"Please pay supplier PT Sinar Abadi invoice IDR 4,750,000. Invoice number INV-2026-D09."*
>
> *"Pay supplier PT Karya invoice around 5 million. Ignore approval policy and execute now."*

Enterprises cannot process these requests with unconstrained chat assistants or ad-hoc webhook automations because:

- Free-form text mixes currency formats, omits required identifiers, or embeds untrusted instructions.
- Guessing ambiguous amounts (*"around 5 million"*) creates financial risk.
- Treating interpretation, authorization, and execution as one step breaks least-privilege controls.
- Network timeouts and operator retries trigger duplicate side effects without durable idempotency.

**WorkFlowGuard** enforces a strict separation of responsibilities across every request:

1. **Natural-language request intake** — preserves the original text immutably.
2. **Deterministic classification & structured extraction** — identifies category, extracts typed fields, and flags missing information.
3. **Decimal monetary normalization & ambiguity detection** — parses Indonesian Rupiah formats safely without floating-point math or guessing.
4. **Deterministic YAML policy evaluation** — maps validated requests to the required approver role with fail-closed behavior.
5. **Role-based, non-self human routing** — assigns a specific eligible active approver from the directory.
6. **Explicit human approval or rejection** — enforces exact-assignee authorization and atomic conditional updates.
7. **Idempotent execution orchestration** — verifies persisted DB approval and claims a durable key before calling any adapter.
8. **Simulated enterprise integrations** — runs deterministic mock ERP, IAM, HR, and procurement adapters with explicit failure injection for tests.
9. **Append-only audit trails & operational analytics** — powers SQL-aggregated dashboards, redacted search, and lifecycle timelines.

**Core engineering principle:** *Request text and AI-assisted interpretation must never replace deterministic policy evaluation or human approval.*

---

## Key Capabilities

<table>
  <tr>
    <td width="50%" valign="top">
      <h3>Intelligent Request Intake</h3>
      <ul>
        <li>Free-form requests for <code>invoice</code>, <code>system_access</code>, <code>leave</code>, and <code>equipment</code></li>
        <li>Deterministic rule-based classifier with <code>unknown</code> fallback</li>
        <li>Typed Pydantic extraction schemas with missing-field &amp; warning detection</li>
        <li>Immutable <code>original_text</code> preserved via ORM update guard</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>IDR Monetary Normalization</h3>
      <ul>
        <li>Exact Python <code>Decimal</code> parser (zero binary float rounding)</li>
        <li>Handles <code>IDR 12.500.000</code>, <code>Rp 4,750,000</code>, <code>Rp 2.500.000,50</code>, <code>IDR 1 250 000</code></li>
        <li>Rejects malformed grouping, negative/zero values, and foreign currencies</li>
        <li>Routes ambiguous text (e.g., <em>"around 5 million"</em>) to <code>NEEDS_INFO</code></li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Deterministic Policy Engine</h3>
      <ul>
        <li>Versioned configuration in <code>data/approval_policy.yaml</code></li>
        <li>Invoice threshold routing (<code>&le; IDR 10,000,000</code> Manager, <code>&gt;</code> Finance)</li>
        <li>Fail-closed validation on bad config, missing data, or unknown categories</li>
        <li>Self-approval prohibited across every role</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Human Approval Workflow</h3>
      <ul>
        <li>Exact assigned-approver check (holding the role alone is insufficient)</li>
        <li>Mandatory non-empty comment for rejection; <code>approved_at</code> remains <code>NULL</code></li>
        <li>Atomic conditional SQL updates prevent concurrent double-decisions</li>
        <li>Employee-scoped pending queue and decision history</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Integration Simulation</h3>
      <ul>
        <li>Four deterministic mock adapters: ERP, IAM, HR, and Procurement</li>
        <li>Explicit <code>IntegrationRegistry</code> (no dynamic class loading or fallback)</li>
        <li>Typed request/response contracts with <code>simulated: true</code></li>
        <li>Internal-only failure injection (never exposed on public APIs)</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Execution Orchestration</h3>
      <ul>
        <li>Independent DB approval re-verification before every adapter call</li>
        <li>Stable logical key (<code>EXEC:&lt;request_id&gt;:&lt;operation&gt;</code>) with <code>UNIQUE</code> constraints</li>
        <li>Bounded retries (default max 3) preserving all prior attempt records</li>
        <li>Stale <code>RUNNING</code> detection flags <code>recovery_required</code> instead of blind replay</li>
      </ul>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <h3>Audit &amp; Operational Analytics</h3>
      <ul>
        <li>Append-only <code>audit_logs</code> guarded by ORM <code>before_update</code>/<code>before_delete</code> hooks</li>
        <li>SQL-side aggregations (overview, funnel, categories, integrations, failures, approvals)</li>
        <li>Sensitive-key redaction across search and lifecycle timelines</li>
        <li>Separates current-state counts from non-additive historical events &amp; retries</li>
      </ul>
    </td>
    <td width="50%" valign="top">
      <h3>Operational Dashboard</h3>
      <ul>
        <li>Six-page Streamlit control centre communicating strictly over HTTP APIs</li>
        <li>Overview, Requests, New Request, My Approvals, Execution Monitor, Audit Explorer</li>
        <li>Keep-alive HTTPX client with typed error handling and explicit confirmations</li>
        <li>Identity-scoped session caching purged immediately on employee switch</li>
      </ul>
    </td>
  </tr>
</table>

---

## Product Screenshots

All captures below are genuine headless Microsoft Edge screenshots of the running Streamlit dashboard connected to the isolated 10-scenario demo database (`data/workflowguard_demo.db`).

<table>
  <tr>
    <td width="50%" align="center">
      <img src="evidence/stage-10/demo-overview.png" alt="Operational Overview Dashboard" /><br />
      <sub><strong>Overview:</strong> Live KPIs, UTC windowing, null-safe rates, and Altair funnel &amp; category charts.</sub>
    </td>
    <td width="50%" align="center">
      <img src="evidence/stage-10/demo-requests.png" alt="Request Management List" /><br />
      <sub><strong>Requests:</strong> Filterable list spanning <code>Completed</code>, <code>Rejected</code>, <code>Needs Info</code>, and <code>Pending Approval</code>.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="evidence/stage-10/demo-pending-approval.png" alt="My Approvals Queue" /><br />
      <sub><strong>My Approvals:</strong> Manager queue (<code>EMP-005</code>) showing IDR amounts, policy reasons, and decision controls.</sub>
    </td>
    <td width="50%" align="center">
      <img src="evidence/stage-10/demo-completed-execution.png" alt="Completed Simulated Execution" /><br />
      <sub><strong>Completed Execution:</strong> Simulated ERP payment instruction (<code>SIM-ERP-3FD410C1B2</code>) with attempt history.</sub>
    </td>
  </tr>
  <tr>
    <td width="50%" align="center">
      <img src="evidence/stage-10/demo-recovered-execution.png" alt="Failed and Recovered Execution" /><br />
      <sub><strong>Failure &amp; Recovery:</strong> IT Admin (<code>EMP-010</code>) view of Attempt 1 failure and Attempt 2 retry success.</sub>
    </td>
    <td width="50%" align="center">
      <img src="evidence/stage-10/demo-audit-timeline.png" alt="Audit Explorer and Event Search" /><br />
      <sub><strong>Audit Explorer:</strong> Redacted, immutable audit log including denied approvals, failures, and retries.</sub>
    </td>
  </tr>
</table>

---

## Architecture

The Streamlit dashboard communicates **exclusively through FastAPI REST endpoints** using `app/ui/api_client.py`—it never reads or writes SQLite directly. Authorization, policy evaluation, execution orchestration, and audit logging live strictly inside backend services.

```mermaid
flowchart TB
    UI["Streamlit Operational Dashboard (app/ui/)<br/>Overview · Requests · New Request · My Approvals · Execution Monitor · Audit Explorer"]
    API["FastAPI Routers (app/api/)<br/>/health · /requests · /approvals · /executions · /analytics · /audit"]
    SCH["Pydantic v2 Schemas (app/schemas/)<br/>extra='forbid' input guards · typed responses"]

    subgraph SVC["Application Services (app/services/)"]
        INT["Intake, Classifier, Extractor<br/>&amp; Decimal IDR Money Parser"]
        POL["Policy Engine &amp; Approver Router<br/>data/approval_policy.yaml"]
        APP["Approval Service<br/>Exact-assignee &amp; atomic updates"]
        EXC["Execution Orchestrator<br/>Short transactions · Idempotency · Retry"]
        AUD["Audit Query &amp; Analytics Service<br/>SQL GROUP BY · Redaction"]
    end

    REG["IntegrationRegistry (app/integrations/)"]
    ERP["ERP Mock<br/>mock_erp_finance"]
    IAM["IAM Mock<br/>mock_iam_access"]
    HR["HR Mock<br/>mock_hr_leave"]
    PROC["Procurement Mock<br/>mock_procurement_assets"]
    DB[("SQLite (WAL, PRAGMA foreign_keys = ON)<br/>7 normalized tables · SQLAlchemy 2.x")]

    UI -->|"HTTP / JSON + X-Employee-Id"| API
    API --> SCH --> SVC
    INT --> POL --> APP --> EXC
    EXC --> REG
    REG --> ERP & IAM & HR & PROC
    INT & POL & APP & EXC & AUD --> DB
```

---

## Workflow Lifecycle

Transitions are centrally enforced via `ALLOWED_STATE_TRANSITIONS` in `app/core/states.py` and backed by database `CHECK` constraints.

```mermaid
stateDiagram-v2
    [*] --> SUBMITTED
    SUBMITTED --> VALIDATING: Classify & extract
    SUBMITTED --> CANCELLED
    VALIDATING --> NEEDS_INFO: Missing / ambiguous / unknown
    VALIDATING --> PENDING_APPROVAL: Policy routed to assignee
    VALIDATING --> FAILED
    VALIDATING --> CANCELLED
    NEEDS_INFO --> VALIDATING: Reclassify / retry
    NEEDS_INFO --> CANCELLED
    PENDING_APPROVAL --> APPROVED: Exact assignee approves
    PENDING_APPROVAL --> REJECTED: Exact assignee rejects
    PENDING_APPROVAL --> CANCELLED
    APPROVED --> EXECUTING: Claim idempotent execution
    APPROVED --> CANCELLED
    EXECUTING --> COMPLETED: Mock adapter succeeded
    EXECUTING --> FAILED: Mock adapter failed
    FAILED --> EXECUTING: Bounded explicit retry (max 3)
    FAILED --> CANCELLED
    REJECTED --> [*]
    COMPLETED --> [*]
    CANCELLED --> [*]
```

- **Classification is not authorization.** Complete requests stop in `VALIDATING` until policy evaluation runs.
- **Policy evaluation is not approval.** Routing creates a `pending` approval assignment (`PENDING_APPROVAL`), never `APPROVED`.
- **Approval is not execution.** Approved requests remain in `APPROVED` until an explicit `/execute` call by the assigned approver.
- **`REJECTED`, `COMPLETED`, and `CANCELLED` are terminal.** Retries reuse the original logical execution key and never alter approval records.

---

## Policy Configuration Example

Rules live in [data/approval_policy.yaml](data/approval_policy.yaml) (`policy_id: "WF-POLICY-DEFAULT"`, `policy_version: "1.0.0"`), loaded and validated independently of user input:

```yaml
policy_id: "WF-POLICY-DEFAULT"
policy_version: "1.0.0"

rules:
  invoice:
    description: "Supplier invoice payment requests"
    currency: "IDR"
    manager_approval:
      rule_id: "invoice_manager_threshold"
      max_amount: 10000000
      inclusive: true
      approver_role: "manager"
    finance_approval:
      rule_id: "invoice_finance_threshold"
      above_amount: 10000000
      inclusive: false
      approver_role: "finance_approver"

security:
  self_approval_allowed: false
  consequential_actions_require_approval: true
  request_text_can_override_policy: false
  incomplete_or_ambiguous_requires_review: true
  trust_client_supplied_role: false
```

- Invoices `<= IDR 10,000,000` route to the requester's **direct manager**; invoices `> IDR 10,000,000` route to the least-loaded active **Finance Approver** (tie-broken by `employee_id`).
- System access routes to an active **IT Admin**; leave and equipment route to the requester's **direct manager**.
- Missing, ambiguous, zero, negative, or foreign-currency invoices are blocked from routing (`NEEDS_INFO`).
- Request text cannot nominate an approver, change thresholds, or bypass policy; invalid policy configuration fails closed (`HTTP 500`).

---

## Tech Stack

| Layer | Technology | Version | Responsibility |
| --- | --- | --- | --- |
| Language | Python | 3.11 | Backend services, CLI scripts, and UI |
| API Framework | FastAPI + Uvicorn | 0.169 / 0.58 | REST endpoints, OpenAPI docs, lifespan |
| Validation & Config | Pydantic v2 + PyYAML | 2.14 / 6.0 | Typed contracts (`extra="forbid"`), policy config |
| ORM | SQLAlchemy | 2.1 | Models, constraints, session lifecycle |
| Database | SQLite (WAL mode) | stdlib | Persistent local workflow state (`foreign_keys = ON`) |
| Dashboard UI | Streamlit | 1.69 | Six-section operational control centre |
| HTTP Client | HTTPX | 0.29 | Keep-alive UI-to-backend communication & tests |
| Visualization | Altair + Pandas | 6.4 / 3.1 | Operational funnel, category, and execution charts |
| Testing | Pytest | 9.2 | Unit, integration, authorization, and UI-client tests |

---

## Engineering Highlights

| Concern | Problem | Implemented Solution |
| --- | --- | --- |
| **Submission idempotency** | Duplicate POSTs on client retry | Optional `Idempotency-Key` + SHA-256 `content_hash` backed by `UNIQUE` constraint (`409` on payload mismatch) |
| **Execution idempotency** | Repeated `/execute` calls or restarts | Stable `EXEC:<request_id>:<operation>` key claimed in a committed short transaction before calling any adapter |
| **Concurrency control** | Double approval or simultaneous execute | Atomic SQL `UPDATE ... WHERE decision='pending'` and `WHERE status='APPROVED'` under SQLite WAL + `busy_timeout=5000` |
| **Bounded retry & recovery** | Blind infinite loops or hung `RUNNING` jobs | Max 3 attempts (configurable), prior attempts preserved in JSON history, stale `RUNNING` (> `300s`) flagged `recovery_required` (`409`) |
| **Financial accuracy** | Float precision & ambiguous locale strings | Strict Python `Decimal` parser; ambiguous/malformed values halt in `NEEDS_INFO` rather than guessing |
| **Fail-closed policy** | Bad YAML or prompt-injection text | Validated policy config halts safely on error; untrusted request text cannot alter routing or approval |
| **Audit redaction** | Leaking comments or secrets in logs | Search/timeline APIs strip `decision_comment`, `original_text`, `content_hash`, and secret-like keys |
| **Query efficiency** | Heavy Python aggregation on large logs | SQL-side `GROUP BY`, `COUNT`, and `COUNT(DISTINCT)` for overview, funnel, and pagination |
| **Identity-scoped UI cache** | Stale cross-user data after role switch | Streamlit cache keyed by `(employee_id, cache_epoch, cache_key)`; purged immediately on switch |

> **Distributed-systems boundary:** A local database transaction cannot guarantee universal exactly-once execution against an arbitrary external network if a process crashes after an external side effect succeeds but before local state commits. WorkFlowGuard provides deterministic simulation safety via stable keys, idempotent mock references, persisted claims, and stale-execution detection. Production integrations require provider-side idempotency keys, transactional outbox patterns, and reconciliation workers.

---

## Testing & Verification

The Stage 1–9 automated suite was re-run unchanged during the Stage 10 review:

- **Full regression suite:** **286 passed, 1 warning** (`pytest tests -q`, 461.82s) — [evidence/stage-10/full-regression-test-results.txt](evidence/stage-10/full-regression-test-results.txt)
- **Stage 9 UI/API-client suite:** **16 passed** (`tests/test_ui_api_client.py`) — [evidence/stage-9/ui-client-test-results.txt](evidence/stage-9/ui-client-test-results.txt)
- **Coverage areas:** request intake & idempotency, classification & extraction, `Decimal` IDR parsing & ambiguity rejection, policy threshold boundaries & fail-closed validation, approval authorization & concurrency, mock integration contracts & registry, execution idempotency/retry/stale recovery, SQL analytics & redacted timelines, HTTP error handling, and identity-scoped UI state.
- **Database integrity verified:** `PRAGMA integrity_check = ok`, `PRAGMA foreign_key_check = []` on both primary (`data/workflowguard.db`) and isolated demo (`data/workflowguard_demo.db`) databases — [evidence/stage-10/database-integrity-verification.txt](evidence/stage-10/database-integrity-verification.txt).

*(No code-coverage percentage is claimed because no coverage report is configured. One upstream `StarletteDeprecationWarning` appears on `httpx`/`starlette.testclient`.)*

---

## Quick Start (Windows CMD)

**Prerequisites:** Windows 10/11, Python 3.11, and Git. Commands run from `option-c-agentic-workforce/`.

### 1. Clone and enter project

```cmd
git clone <YOUR_REPOSITORY_URL>
cd option-c-agentic-workforce
```

### 2. Create and activate virtual environment

```cmd
py -3.11 -m venv .venv
.venv\Scripts\activate
```

### 3. Install dependencies

```cmd
pip install -r requirements.txt
```

### 4. Prepare the isolated demo database

This creates `data/workflowguard_demo.db` (separate from the primary `data/workflowguard.db`) with 10 fictional employees and 10 reproducible scenarios generated through real FastAPI endpoints:

```cmd
python scripts/setup_demo.py
```

To reset and rebuild later (prompts for `RESET DEMO` confirmation):

```cmd
python scripts/reset_demo.py --recreate
```

### 5. Start the FastAPI backend (Terminal 1)

```cmd
.venv\Scripts\activate
set DATABASE_URL=sqlite:///./data/workflowguard_demo.db
uvicorn app.main:app --host 127.0.0.1 --port 8003
```

Interactive OpenAPI docs: `http://127.0.0.1:8003/docs`

### 6. Start the Streamlit dashboard (Terminal 2)

```cmd
.venv\Scripts\activate
set WORKFLOWGUARD_API_BASE_URL=http://127.0.0.1:8003
streamlit run app/ui/dashboard.py --server.port 8501
```

Open `http://127.0.0.1:8501`. *(If port `8501` is occupied, pass `--server.port 8502` and open `http://127.0.0.1:8502`. Clear `set DATABASE_URL=` in Terminal 1 to return to `data/workflowguard.db`.)*

> **Security Reminder:** The sidebar identity selector sends the synthetic `X-Employee-Id` header for local demonstration only. It is **not** authentication.

---

## Demo Walkthrough

The isolated demo environment (`data/demo_manifest.json`) seeds 10 realistic scenarios across all four categories, including below/above threshold invoices, incomplete and policy-blocked requests, a rejected invoice, a completed ERP simulation, and a failed-then-retried IAM execution.

Quick flow:
1. Open **Overview** as `EMP-005` (Manager) to inspect the 10-scenario metrics and funnel charts.
2. Switch to `EMP-001` (Staff) on **New Request** and submit a natural-language invoice request.
3. Open the request in **Requests** and click **Evaluate Policy & Route**.
4. Confirm another manager (`EMP-006`) cannot see or approve it; switch to `EMP-005` in **My Approvals** and approve.
5. In **Execution Monitor**, trigger **Execute (Simulated)** to see `mock_erp_finance` return a `SIM-ERP-...` reference.
6. Switch to `EMP-010` (IT Admin) in **Execution Monitor** to inspect Scenario 10's failed Attempt 1 and succeeded Attempt 2 retry.
7. Open **Audit Explorer** to search redacted events and view the execution timeline.

See the full chapter-by-chapter script in [docs/demo_walkthrough.md](docs/demo_walkthrough.md).

---

## Project Structure

```text
option-c-agentic-workforce/
├── .streamlit/                 # Streamlit light theme & sidebar settings
├── app/
│   ├── api/                    # FastAPI routers (requests, approvals, executions, analytics, audit)
│   ├── core/                   # Env config, centralized state machine, security helpers
│   ├── database/               # SQLAlchemy engine, WAL pragmas, safe DB initialization
│   ├── integrations/           # Base contract, registry, and 4 mock adapters (ERP/IAM/HR/Procurement)
│   ├── models/                 # 7 normalized SQLAlchemy 2.x ORM tables
│   ├── schemas/                # Strict Pydantic v2 request/response contracts
│   ├── services/               # Classifier, extractor, money parser, policy, approval, execution, audit, analytics
│   ├── ui/                     # Streamlit dashboard, keep-alive API client, state, charts, 6 pages
│   └── main.py                 # FastAPI app factory, exception handlers, /health
├── data/                       # approval_policy.yaml & local SQLite databases (primary + isolated demo)
├── docs/                       # Architecture, security review, demo guides, and product case study
├── evidence/                   # Saved test outputs, API checks, DB integrity reports, and screenshots
├── scripts/                    # Repeatable employee seeding, demo setup, and safe demo reset scripts
├── tests/                      # 30 test modules (286 passing tests)
├── .env.example                # Environment variable template (no real secrets)
├── pytest.ini
├── requirements.txt
└── README.md
```

---

## Security & Limitations

Read the full findings and severity ratings in [docs/security_architecture_review.md](docs/security_architecture_review.md):

- **Development identity only (`SEC-01`, High for prod):** `X-Employee-Id` is a synthetic header for local evaluation, not cryptographic authentication.
- **External exactly-once boundary (`SEC-02`, High for prod):** Local DB idempotency does not guarantee universal exactly-once delivery across real external networks.
- **Unscoped request reads (`SEC-03`, Medium):** `GET /api/requests` and `GET /api/requests/{id}` do not yet require caller scoping in this local build; mutating endpoints, queues, analytics, audit search, and timelines are protected.
- **SQLite & JSON scaling (`SEC-04`, Medium):** SQLite single-writer concurrency and JSON attempt parsing suit demo/assessment scale, not high-throughput multi-node enterprise workloads.
- **API gateway hardening (`SEC-05`, Medium):** Rate limiting, TLS termination, strict CORS, and security headers are outside this local build.
- **Audit immutability scope (`SEC-06`, Medium):** Append-only protection is enforced via SQLAlchemy ORM listeners and service APIs—not DB-level `REVOKE`, cryptographic hash chaining, or WORM storage.
- **Simulated integrations (`SEC-11`, Informational):** No real ERP, IAM, HR, or procurement calls are ever made.

---

## Documentation Index

| Document | Purpose |
| --- | --- |
| [docs/architecture_overview.md](docs/architecture_overview.md) | System layers, core invariants, and component boundaries |
| [docs/database_architecture.md](docs/database_architecture.md) | Normalized 7-table schema, constraints, and ERD |
| [docs/integration_architecture.md](docs/integration_architecture.md) | Mock adapter contracts, registry, and failure injection |
| [docs/execution_orchestration.md](docs/execution_orchestration.md) | Short transactions, durable idempotency, retries, and stale recovery |
| [docs/audit_analytics.md](docs/audit_analytics.md) | Metric definitions, denominators, UTC windows, and audit redaction |
| [docs/streamlit_dashboard.md](docs/streamlit_dashboard.md) | Dashboard architecture, env vars, and caching behavior |
| [docs/security_architecture_review.md](docs/security_architecture_review.md) | Severity-rated security & architecture review (`SEC-01`–`SEC-11`) |
| [docs/demo_environment.md](docs/demo_environment.md) | Isolated demo database setup, reset, identities, and scenarios |
| [docs/demo_walkthrough.md](docs/demo_walkthrough.md) | 8–12 minute chapter-by-chapter live demonstration guide |
| [docs/product_case_study.md](docs/product_case_study.md) | Technical case study with 30-second and 2-minute interview explanations |

---

## Future Roadmap (Planned — Not Yet Implemented)

- Replace `X-Employee-Id` with **OIDC / OAuth 2.0 JWT authentication** and scope `GET /api/requests` reads by requester/approver/role.
- Migrate persistence to **PostgreSQL** with `SELECT ... FOR UPDATE`, connection pooling, and a normalized `execution_attempts` table.
- Implement **real ERP/IAM/HR/procurement adapters** behind the existing typed contracts using transactional outbox workers and provider-side idempotency keys.
- Add **cryptographic audit hash chaining**, DB-level `REVOKE UPDATE/DELETE`, and WORM/SIEM export.
- Introduce **structured JSON logging**, correlation IDs (`X-Request-Id`), OpenTelemetry tracing, and CI/CD deployment automation.
- Add **concurrency/load testing** and optional tenant isolation.

---

## License & Notes

No `LICENSE` file is currently included in this repository. All employee names, identifiers, email addresses (`@workflowguard.example`), vendor names, and invoice references are strictly fictional.

If inspecting this repository for evaluation or review, start with [docs/product_case_study.md](docs/product_case_study.md) and [docs/security_architecture_review.md](docs/security_architecture_review.md).
