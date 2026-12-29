# WorkFlowGuard Streamlit Operational Dashboard (Stage 9)

The Stage 9 dashboard provides a clean, enterprise SaaS operational control centre over the existing WorkFlowGuard FastAPI backend (Stages 1–8). It communicates **exclusively through HTTP APIs** — it never reads or writes SQLite directly and never duplicates authorization, policy evaluation, classification, extraction, or integration logic.

> **Important Disclaimers**
> - **Development Identity:** The sidebar selector sends the synthetic `X-Employee-Id` header populated from the 10 fictional seeded records (`EMP-001`–`EMP-010`). This is **not** production authentication.
> - **Simulated Integrations:** All execution actions (`mock_erp_finance`, `mock_iam_access`, `mock_hr_leave`, `mock_procurement_assets`) are deterministic local simulations. No real payments, accounts, leave entries, or purchase orders occur.

---

## Architecture

```text
app/ui/
├── __init__.py          # Package exports
├── config.py            # Environment settings & seeded dev employee list
├── api_client.py        # HTTPX client, timeouts, typed errors, X-Employee-Id propagation
├── formatting.py        # IDR money, UTC timestamps, null-safe rates, status labels
├── styles.py            # Restrained enterprise CSS theme (light SaaS palette)
├── state.py             # Identity-scoped session state & cache invalidation
├── components.py        # KPI cards, status badges, disclaimers, Altair charts
├── dashboard.py         # Main Streamlit entrypoint
└── pages/
    ├── overview.py      # KPIs, funnel/category/integration/failure charts, recent audit
    ├── requests.py      # Filtered list & Request Detail (classify, evaluate, timeline)
    ├── new_request.py   # Free-form intake w/ examples & optional Idempotency-Key
    ├── approvals.py     # My Approvals queue, confirm approve/reject, decision history
    ├── executions.py    # Execution Monitor, lookup, confirm execute/retry
    └── audit.py         # Paginated audit search & request/execution timelines
```

Theme defaults live in [.streamlit/config.toml](../.streamlit/config.toml).

---

## Navigation Sections

1. **Overview:** Operational KPIs, UTC time-window selector, workflow funnel (current state vs. non-additive historical distinct requests), category distribution, simulated integration outcomes, failure/recovery breakdown, and recent audit activity. Null/undefined rates display `N/A`, never `0%`. Restricted to `manager`, `finance_approver`, and `it_admin` by backend RBAC (`HTTP 403` handled cleanly for `staff`).
2. **Requests:** Filterable, paginated request list (`category`, `status`, `employee_id`, `date_from`, `date_to`) and full Request Detail view with immutable original text, extraction/normalization, missing fields/warnings, policy decision, approval record, execution summary, and audit timeline.
3. **New Request:** Natural-language submission with realistic example templates for invoice payment, system access, leave, and equipment plus optional `Idempotency-Key`. Entered text is preserved on validation errors.
4. **My Approvals:** Strictly employee-scoped pending queue and decision history. Approve requires explicit confirmation; Reject requires a non-empty comment plus explicit confirmation. Backend authorization enforces exact assignee matching.
5. **Execution Monitor:** Direct lookup by Execution ID or Request ID, approved requests awaiting execution, and accessible `FAILED` / `EXECUTING` / `COMPLETED` executions. Execute and Retry actions show explicit confirmation and are enabled only for the assigned approver.
6. **Audit Explorer:** Paginated, redacted audit event search (privileged roles) plus Request and Execution Lifecycle Timeline lookup (accessible to authorized requesters/approvers even with `staff` role).

---

## Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `WORKFLOWGUARD_API_BASE_URL` | `http://127.0.0.1:8003` | Base URL of the running FastAPI backend (`API_BASE_URL` also accepted) |
| `API_PREFIX` | `/api` | Backend API route prefix |
| `WORKFLOWGUARD_API_TIMEOUT_SECONDS` | `15` | HTTPX timeout in seconds |
| `DEV_IDENTITY_HEADER` | `X-Employee-Id` | Development identity header name |

---

## Running Locally on Windows (CMD)

Start the backend in Terminal 1:

```cmd
cd /d D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\activate
uvicorn app.main:app --host 127.0.0.1 --port 8003
```

Start the dashboard in Terminal 2:

```cmd
cd /d D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\activate
streamlit run app/ui/dashboard.py --server.port 8501
```

Open `http://127.0.0.1:8501` in your browser.

---

## Identity-Scoped Caching & Error Handling

- Cached read-only payloads are keyed by `(employee_id, cache_epoch, cache_key)`. Switching the selected employee in the sidebar immediately purges cached payloads, active confirmations, last submission results, and selected execution IDs.
- All backend failures (`ConnectionError`, `Timeout`, `401`, `403`, `404`, `409`, `422`, `500`, malformed JSON) are converted to structured `ApiClientError` instances and surfaced clearly in the UI — errors are never masked as empty successes.

---

## Known Limitations (Preserved Backend Contracts)

- **No `/api/employees` list endpoint:** The development identity selector uses the documented synthetic records from `scripts/seed_employees.py`.
- **No global `/api/executions` list endpoint:** Execution Monitor discovers executions through `GET /api/requests` by status plus direct Request ID / Execution ID lookup, strictly respecting backend authorization.
- **Request list summary fields:** `GET /api/requests` does not include `assigned_approver` or normalized `amount`; those are fetched on demand inside Request Detail.
- **Staff view on Overview & global Audit Search:** Backend RBAC denies `staff` (`HTTP 403`). The dashboard surfaces that restriction clearly without fabricating data.
