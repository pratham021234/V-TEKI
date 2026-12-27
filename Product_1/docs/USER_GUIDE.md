# RiskRadar User Guide

This guide describes how **Risk Analysts** and **Risk Administrators** operate all 9 screens of the RiskRadar Streamlit dashboard (`http://127.0.0.1:8501`).

## Signing In

1. Open `http://127.0.0.1:8501` in a browser (ensure FastAPI is running on `http://127.0.0.1:8000`).
2. Confirm the sidebar displays **API Connected** and the current customer count (`300`).
3. Sign in using a seeded local account (`admin`, `analyst`, or `analyst2`) with the password configured in your local `.env` (`DEMO_ADMIN_PASSWORD` / `DEMO_ANALYST_PASSWORD`).
4. **Methodology & Limitations** is accessible without signing in.

## Screen-by-Screen Guide

1. **Executive Overview** (`admin` / `analyst`)
   - Review the 8 primary KPI cards (`Total Customers`, `Assessed Customers`, `High Risk`, `Critical Risk`, `Open Cases`, `Overdue Cases`, `Pending Review`, `Quarantined Rows`).
   - Switch the **Assessment Cutoff (UTC)** selector to inspect historical snapshots without double counting.
   - Click **Open Data Quality & Quarantine Screen →** to inspect raw ingestion quality.
   - Recent Activity is automatically RBAC-scoped (`admin_full` vs `analyst_operational`).

2. **Risk Analytics** (`admin` / `analyst`)
   - Apply synchronized filters (`As-Of Cutoff`, `Risk Category`, `Assessment Status`, `Reason Code`, `Case Status`, `Assigned Analyst`, `Cases From/To UTC`).
   - Use **Reset Filters** to clear multi-selects.
   - Inspect **Overall SLA (Non-Breached)** alongside **Completed SLA Rate** and active overdue counts.

3. **Investigation Queue** (`admin` / `analyst`)
   - Filter by risk band, score range, `assessment_status`, case status, customer search, and `min_activity`.
   - Toggle **Include unassessed customers** (unchecked by default so `no_activity` accounts do not clutter active triage).
   - Click **Investigate Customer →** or **Open Case →** (pre-populates Case Management).

4. **Customer Investigation** (`admin` / `analyst`)
   - Inspect KPI summary, `legacy_blocked` historical notice (0 risk pts), Plotly rule contribution chart, `Verify next` guidance, point-in-time risk history, 12-feature vector, activity timeline (`< as_of`), and shared-device analysis.
   - Click **Open Full Enterprise Case in Case Management →** to create a case preserving the immutable assessment snapshot.
   - View post-period `reviewed_outcomes` strictly in the collapsed read-only retrospective expander.

5. **Case Management** (`admin` / `analyst`)
   - **Dashboard & SLA:** Track open, escalated, overdue, and pending-review cases.
   - **Case Queue:** Switch between Team, My Cases, Unassigned, and All Permitted queues.
   - **Case Workspace:** 7 tabs — *Overview* (edit details, execute valid transitions, Admin-only reopen), *Customer & Assessment*, *Evidence* (attach validated internal/external refs with SHA-256 hash), *Notes* (add notes & append-only revision corrections), *Timeline* (filtered chronological log), *Decisions* (human findings, rationale, evidence refs or `no_evidence_reason`), *Assignment & SLA*.
   - **Create Case:** Manual or pre-populated creation with duplicate-active-case warning (`409`) and explicit override reason.
   - **Team Workload:** Active case counts by assignee, priority, overdue, and unassigned bucket.

6. **Data Quality & Ingestion** (`admin` writes / `analyst` read-only summary)
   - View manifest counts, trigger full or single-dataset idempotent ingestion *(Admin)*, inspect run history, and filter the **Quarantine Explorer** *(Admin)* by dataset or reason code.

7. **Model Comparison** (`admin` / `analyst`)
   - Compare persisted rule scores (`R01`–`R06`) against persisted Isolation Forest (`isolation-forest-v1.0`) on the exact same 288 active customers.
   - Inspect Top-20 overlap (`|A∩B|/|A∪B|`), Spearman correlation, scatter plot, score histogram, disagreement groups, and side-by-side customer explanations.

8. **Case History & Audit** (`admin` / `analyst`)
   - Review Prompt 07 enterprise case histories, unified timelines, append-only decisions, RBAC-redacted evidence, legacy cases, and (Admin-only) filterable system `audit_logs`.

9. **Methodology & Limitations** (public)
   - Inspect live `R01`–`R06` rule definitions, 12 point-in-time features, persisted Isolation Forest configuration with explicit **in-sample evaluation disclosure**, safeguards, and responsible-use boundaries.
