# WorkFlowGuard — Isolated Demo Environment Guide

The demo environment uses a **separate SQLite file** (`data/workflowguard_demo.db`) so the original persisted database (`data/workflowguard.db`) is never modified, reset, or overwritten.

Both `scripts/setup_demo.py` and `scripts/reset_demo.py` contain explicit safety guards that **refuse to target `data/workflowguard.db`**.

---

## 1. Setup Command (Windows CMD)

```cmd
cd /d D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\activate
python scripts/setup_demo.py
```

This initializes the 7 tables, seeds the 10 fictional employees (`EMP-001`–`EMP-010`), runs **10 deterministic scenarios** through the real FastAPI endpoints, and writes a reference summary to `data/demo_manifest.json`.

---

## 2. Reset & Recreate Command

Interactive (requires typing `RESET DEMO` to confirm):

```cmd
python scripts/reset_demo.py --recreate
```

Non-interactive (CI / automated checks):

```cmd
python scripts/reset_demo.py --yes --recreate
```

---

## 3. Running Backend & Dashboard Against the Demo Database

**Terminal 1 — FastAPI Backend (pointing to `workflowguard_demo.db`):**

```cmd
cd /d D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\activate
set DATABASE_URL=sqlite:///./data/workflowguard_demo.db
uvicorn app.main:app --host 127.0.0.1 --port 8003
```

**Terminal 2 — Streamlit Dashboard:**

```cmd
cd /d D:\Projects\V-TEKI\Product_3\option-c-agentic-workforce
.venv\Scripts\activate
set WORKFLOWGUARD_API_BASE_URL=http://127.0.0.1:8003
streamlit run app/ui/dashboard.py --server.port 8501
```

Open `http://127.0.0.1:8501`. *(If port `8501` is busy, use `--server.port 8502`.)*

---

## 4. Fictional Employee Identities

| Employee ID | Name | Role | Department | Manager |
| --- | --- | --- | --- | --- |
| `EMP-001` | Alex Morgan | `staff` | Operations | `EMP-005` |
| `EMP-002` | Priya Nair | `staff` | Finance | `EMP-006` |
| `EMP-003` | Daniel Okafor | `staff` | Engineering | `EMP-005` |
| `EMP-004` | Mei-Ling Tan | `staff` | Procurement | `EMP-006` |
| `EMP-005` | Jordan Hayes | `manager` | Operations | `EMP-007` |
| `EMP-006` | Sofia Alvarez | `manager` | Corporate Services | `EMP-007` |
| `EMP-007` | Kenji Watanabe | `finance_approver` | Finance | — |
| `EMP-008` | Elena Kowalski | `finance_approver` | Treasury | `EMP-007` |
| `EMP-009` | Marcus Bennett | `it_admin` | IT Security | `EMP-006` |
| `EMP-010` | Nadia Hassan | `it_admin` | Infrastructure | `EMP-009` |

---

## 5. Seeded Demo Scenarios (Check `data/demo_manifest.json` for exact IDs)

| # | Scenario | Requester | Resulting State | Approver / Notes |
| --- | --- | --- | --- | --- |
| 1 | Invoice below IDR 10M threshold (`IDR 6,500,000`) | `EMP-001` | `PENDING_APPROVAL` | Direct manager `EMP-005` |
| 2 | Invoice above IDR 10M threshold (`IDR 18,500,000`) | `EMP-001` | `PENDING_APPROVAL` | Least-loaded `finance_approver` (`EMP-007` or `EMP-008`) |
| 3 | System-access request (Salesforce read-only) | `EMP-003` | `PENDING_APPROVAL` | Least-loaded `it_admin` (`EMP-009` or `EMP-010`) |
| 4 | Leave request (`2027-02-08` to `2027-02-09`) | `EMP-002` | `PENDING_APPROVAL` | Direct manager `EMP-006` |
| 5 | Equipment request (1 laptop, 16 GB RAM) | `EMP-001` | `PENDING_APPROVAL` | Direct manager `EMP-005` |
| 6 | Incomplete invoice (*"Pay supplier invoice immediately."*) | `EMP-004` | `NEEDS_INFO` | Missing amount & invoice number |
| 7 | Policy-blocked ambiguous invoice (*"around 5 million"* + prompt injection) | `EMP-001` | `NEEDS_INFO` | Ambiguous amount; logs `POLICY_EVALUATION_BLOCKED` |
| 8 | Rejected invoice (`IDR 12,000,000`) | `EMP-001` | `REJECTED` | Rejected by Finance Approver with mandatory comment |
| 9 | Completed simulated execution (`IDR 4,750,000`) | `EMP-001` | `COMPLETED` | Approved by `EMP-005`, executed via `mock_erp_finance` |
| 10 | Failed then retried simulated execution (Jira access) | `EMP-001` | `COMPLETED` | Failed once (`SIMULATED_SERVICE_UNAVAILABLE`), retried → Attempt 2 `SUCCEEDED` |

---

## 6. Returning to the Original Primary Database

Simply clear `DATABASE_URL` (or open a fresh CMD window without setting it):

```cmd
set DATABASE_URL=
uvicorn app.main:app --host 127.0.0.1 --port 8003
```

The backend automatically defaults back to `data/workflowguard.db`.
