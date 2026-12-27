# RiskRadar — Reviewer Demonstration Guide (5–7 Minutes)

Start both servers before presenting:
- **FastAPI:** `uvicorn app.main:app --host 127.0.0.1 --port 8000` (`http://127.0.0.1:8000/docs`, `/api/v1/health`)
- **Streamlit:** `streamlit run app\ui\dashboard.py` (`http://127.0.0.1:8501`)

Sign in with your local `.env` `admin` account (`DEMO_ADMIN_PASSWORD`) unless noted otherwise.

## Timed Demonstration Script

| Time | Screen / URL | What to Click / Show | Expected Output | Technical Point to Highlight | Supporting Evidence |
| --- | --- | --- | --- | --- | --- |
| **0:00–0:40** | **Executive Overview** (`:8501`) | Show 8 KPI cards, 5-band Risk Distribution donut, 7-state Case bar, Risk Trend, Data Quality card. | `300` total, `288` assessed, `12` unassessed separated from `253` low, `4` high, `10` critical, `131` quarantined, `6,506` processed. | Server-side SQLAlchemy truth; deduplicated snapshots; zero fake stats. | `evidence/prompt08/executive-overview.json` |
| **0:40–1:25** | **Data Quality & Ingestion** | Review `ING-001` & `ING-002`; filter Quarantine Explorer (`MISSING_CUSTOMER_ID`, `NEGATIVE_OR_ZERO_AMOUNT`, `PRE_PERIOD_REVIEW_DATE`). | Run 1 inserted `6,290` (`146` normalized, `85` dupes skipped, `131` quarantined); Run 2 inserted `0`, `0` new quarantine. | Idempotency prevents double counting; invalid rows stay traceable. | `evidence/ingestion-idempotency.json`, `evidence/quarantine-summary.json` |
| **1:25–2:10** | **Investigation Queue** | Filter `critical`/`high`, keep `Include unassessed` unchecked, click **Investigate Customer →** on `CUST-1001`. | Deterministic ordering (`288` assessed); `CUST-1001` score `100/100`. | Assessment coverage (`assessed`/`limited`/`unassessed`) is separate from risk band. | `evidence/risk-queue.json` |
| **2:10–3:10** | **Customer Investigation** & **Case Management** | Inspect `R01`–`R06` chart, timeline (`< as_of`), shared devices; click **Open Full Enterprise Case →** (note duplicate check if case already exists). | Event-level evidence IDs, `Verify next`, 7-state workflow, SHA-256 evidence hashes, append-only human decisions. | Automated indicators stay strictly separated from human decisions. | `evidence/risk-explanation.json`, `evidence/case-decision-summary.json` |
| **3:10–4:00** | **Model Comparison** | Load `2026-10-31T23:59:59Z`; inspect scatter plot, histogram, and side-by-side disagreement inspector. | `288` eligible, `15` flagged, Top-20 overlap `15/25 (60.0%)`, Spearman `0.6093`, `agreement: 26`, `rule_only: 9`, `anomaly_only: 15`. | Unsupervised ranking complements rules; **in-sample** limitation explicitly disclosed. | `evidence/model-comparison-summary.json` |
| **4:00–4:40** | **Customer Investigation** | Inspect `CUST-1059` (shared family device) and `CUST-1079` (`legacy_blocked=true`). | Both score **`0`** on rules when no qualifying suspicious signals exist. | Responsible safeguards avoid penalizing legitimate sharing or legacy blocks. | `evidence/risk-rule-validation.json` |
| **4:40–5:30** | **Risk Analytics** & **Methodology** | Open **Risk Analytics** (show dual SLA metrics & filter reset), then **Methodology** (public page), sign in as `analyst` to verify `403` on Audit Logs. | Live `R01`–`R06` registry, 12 features, persisted Isolation Forest metadata, `140 passed, 0 failed`. | Dual SLA transparency, strict `< as_of` temporal isolation, backend RBAC. | `evidence/prompt08/sla-analytics.json`, `evidence/test-results.txt` |

## Likely Reviewer Questions & Accurate Answers

1. **Why isn't `reviewed_outcomes.csv` used to train a supervised fraud classifier?**  
   Only `40` synthetic labels exist and all occur strictly **after** the Sep–Oct 2026 event window (Nov 2026). Training on them would leak future outcomes or overfit sparse targeted reviews.
2. **How do you prove future events cannot contaminate historical scores?**  
   Features enforce strict `lower_boundary <= ts < as_of` (UTC). DB-backed challenges (`evidence/temporal-leakage-check.json`, `evidence/risk-temporal-challenge-detailed.json`, `evidence/anomaly-temporal-check.json`) insert future failed logins, top-ups, and `confirmed_fraud` labels and prove historical snapshots remain identical while later cutoffs reflect new eligible events.
3. **Why does Isolation Forest flag `15` customers when `contamination=0.05` on `288` rows (`14.4`)?**  
   `iso.offset_ = -0.63447950` equals `np.percentile(score_samples, 5.0)`, placing the cutoff between sorted positions 15 (`CUST-1044`, `raw_dec=-0.000285`) and 16 (`CUST-1014`, `raw_dec=+0.000529`). Exactly `15` samples satisfy `score_samples < offset_`.
4. **Are the Isolation Forest comparison metrics out-of-sample?**  
   No — explicitly disclosed as **in-sample descriptive ranking** on the same `288` active training customers.
5. **Why can `completed_sla_compliance_pct` be `100.0%` while `overdue = 1`?**  
   `completed_sla_compliance_pct` measures resolved/closed cases only (`MET / (MET + CLOSED_LATE)`). RiskRadar also reports **`overall_sla_compliance_pct`** (`(ON_TRACK + AT_RISK + MET) / total_cases`, e.g., `50.0%` on the 2-case evidence DB) so active breaches are never obscured.
6. **What prevents an analyst from viewing another analyst's assigned case?**  
   `case_service._ensure_case_access` checks `assigned_to`/`created_by`/`admin` server-side on every case endpoint, returning HTTP `403 case_access_denied` and logging `authorization_denied` to `audit_logs`.
