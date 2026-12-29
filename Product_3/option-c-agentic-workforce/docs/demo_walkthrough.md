# WorkFlowGuard — 8–12 Minute Technical Demo Walkthrough

> **Prerequisites:** Follow [docs/demo_environment.md](demo_environment.md) so the FastAPI backend is running against `data/workflowguard_demo.db` on `http://127.0.0.1:8003` and Streamlit is running on `http://127.0.0.1:8501`. Open `data/demo_manifest.json` alongside this guide for exact generated Request IDs.

---

### Chapter 1 — Product Introduction (1 min)
- **Where:** Sidebar + **Overview** (as `EMP-005`, Jordan Hayes — Manager)
- **Action:** Point out the subtle **Development Environment** notice (`X-Employee-Id` is synthetic, not production auth) and the amber **Simulation Notice** (all integrations are local deterministic mocks).
- **Expected visible result:** Clean enterprise SaaS dashboard populated from the 10 live demo scenarios (`Total Requests: 10`, `Pending Approvals: 5`, `Completed: 2`, `Needs Info: 2`, `Rejected: 1`, `Unresolved Failures: 0`, `Retry Recovery Rate: 100.0%`).
- **What it proves:** Clear separation between five distinct concerns: (1) natural-language request understanding, (2) deterministic policy enforcement, (3) human authorization, (4) idempotent execution, and (5) append-only auditability.

### Chapter 2 — Employee Request Submission (1.5 min)
- **Where:** **New Request**
- **Employee Identity:** Switch sidebar selector to **`EMP-001` (Alex Morgan — Staff)**
- **Action:** Click **Use Invoice Payment Example** (or enter `"Please pay supplier PT Sinar Abadi invoice IDR 9,250,000. Invoice number INV-2026-DEMO."`), optionally set an `Idempotency-Key` (e.g., `walkthrough-1`), and click **Submit Request**. Then click **Classify & Open Detail**.
- **Expected visible result:** `HTTP 201` with generated `REQ-2026-00011`, immutable `original_text`, extracted `category = invoice`, normalized `IDR 9,250,000` (`NORMALIZED`), status `VALIDATING` (never auto-approved!).
- **What it proves:** Natural-language text is parsed deterministically using `Decimal` arithmetic without modifying original wording or prematurely routing/approving.

### Chapter 3 — Policy Evaluation & Routing (1 min)
- **Where:** **Requests → Request Detail** (still `EMP-001`)
- **Action:** Click **Evaluate Policy & Route** on `REQ-2026-00011`. Also inspect Scenario 7 (`demo_manifest.json` → `7_policy_blocked_ambiguous`) to show prompt injection + `"around 5 million"` safely trapped in `NEEDS_INFO`.
- **Expected visible result:** `policy_version: 1.0.0`, rule `invoice_manager_threshold`, `required_approver_role: manager`, `assigned_approver_id: EMP-005`, status `PENDING_APPROVAL`.
- **What it proves:** Deterministic YAML policy controls who must approve, monetary ambiguity never guesses, and request text cannot override policy.

### Chapter 4 — Human Approval & Unauthorized Rejection (1.5 min)
- **Where:** **My Approvals**
- **Employee Identity:** First try switching to **`EMP-006` (Sofia Alvarez — Manager)** — verify `REQ-2026-00011` is **NOT** in Sofia's queue even though she is a manager! Then switch to **`EMP-005` (Jordan Hayes — Manager)**.
- **Action:** Find `REQ-2026-00011` in **Pending Queue**, enter an optional review comment, click **Approve**, and click **Confirm Approve**.
- **Optional API proof (unauthorized caller gets `403`):**
  ```cmd
  curl -X POST http://127.0.0.1:8003/api/requests/REQ-2026-00011/approve -H "X-Employee-Id: EMP-006" -H "Content-Type: application/json" -d "{}"
  ```
- **Expected visible result:** `REQ-2026-00011` moves to `APPROVED` (NOT executed automatically!).
- **What it proves:** Exact assigned-approver authorization (`role` alone is insufficient) and explicit separation between human approval and execution.

### Chapter 5 — Simulated Execution (1.5 min)
- **Where:** **Execution Monitor** (as **`EMP-005`**)
- **Action:** Locate `REQ-2026-00011` under **Approved Requests Awaiting Execution** (notice `REQ-2026-00002` assigned to Finance Approver shows `"Only assigned approver may execute."`). Click **Execute (Simulated)** → **Confirm Execute**.
- **Expected visible result:** Status transitions `APPROVED → EXECUTING → COMPLETED`, displays `execution_id`, adapter `mock_erp_finance`, `Attempts: 1/3`, deterministic reference `SIM-ERP-...`.
- **Explicit disclaimer to state aloud:** *"No real payment or external ERP call occurs; this targets a local deterministic mock adapter with SHA-256 simulated references."*
- **What it proves:** Execution independently re-verifies DB approval, claims a durable `UNIQUE` idempotency key before invoking the adapter, and prevents duplicate side effects.

### Chapter 6 — Controlled Failure & Retry Recovery (1.5 min)
- **Where:** **Execution Monitor** (or **Audit Explorer → Lifecycle Timelines**)
- **Employee Identity:** Switch to **`EMP-009` or `EMP-010`** (whichever `assigned_approver_id` is listed under `10_failed_then_retried_execution` in `data/demo_manifest.json`).
- **Action:** Inspect the completed Jira system-access execution card (`mock_iam_access`).
- **Expected visible result:** Two attempt rows preserved under one logical execution: Attempt 1 `FAILED` (`SIMULATED_SERVICE_UNAVAILABLE`) and Attempt 2 `SUCCEEDED` (`SIM-IAM-...`).
- **What it proves:** Bounded retries reuse the original logical idempotency key, preserve every failed attempt, and never alter or duplicate the human approval record.

### Chapter 7 — Audit Explorer & Operational Analytics (1.5 min)
- **Where:** **Audit Explorer** & **Overview** (as **`EMP-005`**)
- **Action:** Search `REQ-2026-00009` in **Audit Event Search** (note redacted `safe_details`), then switch to **Lifecycle Timelines** and paste Scenario 10's `execution_id` from `demo_manifest.json`. Return to **Overview**.
- **Expected visible result:** Chronological audit trail with zero sensitive comment/secret leakage; Overview clearly distinguishes `Total Requests` from `Attempts` and `Retry Recovery Rate` (retries never inflate request count!).
- **Optional staff RBAC check:** Switch to **`EMP-001`** and visit **Overview** → shows clean `HTTP 403 Access Restricted` banner with zero fake metrics.

### Chapter 8 — Technical Architecture Wrap-Up (1 min)
- **Key talking points:** Walk through [docs/architecture_overview.md](architecture_overview.md) and [docs/security_architecture_review.md](security_architecture_review.md) — highlight why policy evaluation, routing, human approval, and execution are isolated layers, and be transparent about production upgrades (OIDC/JWT auth, PostgreSQL + outbox pattern, provider-side idempotency keys, WORM audit storage).
