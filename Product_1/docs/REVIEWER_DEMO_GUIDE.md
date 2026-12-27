# RiskRadar — Five-Minute Reviewer Demonstration Guide

Start both servers before presenting:
- **FastAPI:** `uvicorn app.main:app --host 127.0.0.1 --port 8000` (`http://127.0.0.1:8000/docs`, `/api/v1/health`)
- **Streamlit:** `streamlit run app\ui\dashboard.py` (`http://127.0.0.1:8501`)

Sign in with your local `.env` `admin` account (`DEMO_ADMIN_PASSWORD`) unless noted otherwise.

## Timed Walkthrough

| Time | Screen / URL | What to Click / Show | Expected Result | Technical Point | Evidence File |
| --- | --- | --- | --- | --- | --- |
| **0:00–0:40** | **Executive Overview** (`:8501`) | Show 8 KPI cards, 5-band Risk Distribution donut, 7-state Case Status bar, and Risk Trend. | `300` total, `288` assessed, `12` unassessed separated from `253` low, `4` high, `10` critical, `131` quarantined. | Every metric is computed server-side via SQLAlchemy with deduplicated snapshots. | `evidence/prompt08/executive-overview.json` |
| **0:40–1:20** | **Data Quality & Ingestion** | Review run history (`ING-001`, `ING-002`), filter Quarantine Explorer by `MISSING_CUSTOMER_ID` / `NEGATIVE_OR_ZERO_AMOUNT` / `PRE_PERIOD_REVIEW_DATE`. | `6,506` raw → `6,290` inserted, `146` normalized, `85` dupes skipped, `131` quarantined; repeat run inserts `0`. | Idempotent ingestion prevents double counting; invalid rows stay traceable. | `evidence/ingestion-idempotency.json`, `evidence/quarantine-summary.json` |
| **1:20–2:10** | **Investigation Queue** | Filter by `critical` / `high`, leave `Include unassessed` unchecked, click **Investigate Customer →** on `CUST-1001`. | Deterministic band/score/ID order (`288` assessed); `CUST-1001` score `100/100`. | Assessment status (`assessed`/`limited`/`unassessed`) is separate from risk band. | `evidence/risk-queue.json` |
| **2:10–3:00** | **Customer Investigation** | Inspect `R01`–`R06` breakdown, activity timeline (`< as_of`), device analysis, and click **Open Full Enterprise Case →**. | Event-level evidence IDs, `Verify next` guidance, 7-state lifecycle & append-only human decision form. | Automated indicators stay strictly separated from human decisions. | `evidence/risk-explanation.json`, `evidence/case-decision-summary.json` |
| **3:00–3:40** | **Model Comparison** | Load comparison at `2026-10-31T23:59:59Z`; inspect scatter plot & side-by-side disagreement table. | Eligible `288`, Top-20 overlap `15/25 (60.0%)`, Spearman `0.6093`, `agreement: 26`, `rule_only: 9`, `anomaly_only: 15`. | Unsupervised statistical unusualness complements rules; **in-sample** limitation disclosed. | `evidence/model-comparison-summary.json` |
| **3:40–4:20** | **Customer Investigation** | Inspect `CUST-1059` (shared family device) and `CUST-1079` (`legacy_blocked=true`). | Both score **`0`** on rules when no qualifying suspicious signals exist. | Responsible safeguards prevent penalizing legitimate sharing or unverified legacy flags. | `evidence/risk-rule-validation.json` |
| **4:20–5:00** | **Methodology & Limitations** + **Case History & Audit** | Open **Methodology**, sign in as `analyst` to verify `403` on Audit Logs, review test report. | Public methodology renders `R01`–`R06`, 12 features, live Isolation Forest metadata; `140 passed, 0 failed`. | Strict `< as_of` temporal isolation, RBAC enforced server-side, honest label limits. | `evidence/test-results.txt`, `evidence/anomaly-temporal-check.json` |

---

## Concise Technical Project Explanation

RiskRadar uses a modular-monolith architecture (**FastAPI + SQLAlchemy/SQLite + Scikit-learn + Streamlit/Plotly**) to solve morning risk-triage prioritization without black-box verdicts. Raw synthetic CSVs (`seed=42`, `6,506` rows) flow through a normalization, validation, and quarantine pipeline into 24 normalized SQLite tables (`PRAGMA foreign_keys=1`). Twelve versioned point-in-time features enforce strict `< as_of` UTC cutoffs so future events and post-period `reviewed_outcomes` never contaminate historical assessments. A deterministic additive rule engine (`R01`–`R06`, capped 0–100) provides explainable prioritization alongside a persisted SHA-256-verified Isolation Forest (`isolation-forest-v1.0`) for unsupervised comparison — explicitly disclosing that current anomaly metrics are in-sample descriptive rankings. Authorized analysts manage investigations via a 7-state case lifecycle with optimistic concurrency, immutable note revisions, validated SHA-256 evidence records, append-only human decisions, calendar-hour UTC SLAs, and complete audit logging. Key trade-offs favor reproducibility, auditability, and zero infrastructure overhead (SQLite, deterministic heuristics, no streaming/payment integrations or automatic blocking) over production-scale ML pipelines.
