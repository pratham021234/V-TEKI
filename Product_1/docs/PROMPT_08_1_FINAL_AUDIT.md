# RiskRadar — Prompt 08.1 Final Regression & KPI Integrity Audit

**Project:** `D:\Projects\V-TEKI\Product_1`  
**Audit Date:** 2026-12-27  
**Constraint Compliance:** Prompt 09 was **not** started. No Git commits or pushes were made. No Prompt 05/06 weights, models, artifacts, or seed-42 source datasets were modified. Live database `data/riskradar.db` remained unchanged.

---

## 1. Full Regression Suite Result (`PASS`)

One single complete run executed **after the final code change** from project root using `.venv\Scripts\python.exe -m pytest -v --tb=short` (captured UTF-8 to `evidence/test-results.txt` and `evidence/prompt08/test-results.txt`):

- **Collected:** `140`
- **Passed:** `140`
- **Failed:** `0`
- **Skipped:** `0`
- **Errors:** `0`
- **Warnings:** `1` (pre-existing third-party `starlette/testclient.py:40` `anyio.abc.BlockingPortal` `DeprecationWarning`)
- **Duration:** `521.18s (0:08:41)`
- Prompt 05 (`test_risk_scoring_prompt05.py`, `test_risk_scoring_prompt05_1.py`), Prompt 06 (`test_anomaly_prompt06.py`), Prompt 07 (`test_investigation_cases_prompt07.py` `test_01`–`test_52`), and Prompt 08 (`test_executive_analytics_prompt08.py`, `test_dashboard_api_prompt08.py`, `test_dashboard_ui_prompt08.py`) all passed within this single run.

---

## 2. SLA KPI Integrity Resolution (`PASS`)

### Why `overdue = 1` and `sla_compliance_pct = 100.0` Occurred
In `evidence/prompt08/sla-analytics.json`, the isolated evidence database contains `2` cases:
- **Case 1 (`CUST-1001`, `RESOLVED` on time):** `MET = 1`
- **Case 2 (`CUST-1002`, `OPEN`, `due_at` shifted 2h into past):** `OVERDUE = 1`

The previous single field `sla_compliance_pct = MET / (MET + CLOSED_LATE) * 100` evaluated **completed cases only** (`1 / 1 = 100.0%`), excluding active `OVERDUE` cases (`1`). While mathematically valid for completed cases, displaying it without a companion overall rate was misleading beside `overdue = 1`.

### Fixes Implemented
1. **Explicit dual SLA metrics** (`app/schemas/analytics.py`, `app/services/analytics_service.py`, `app/ui/analytics.py`, `docs/ANALYTICS_DEFINITIONS.md`):
   - `completed_sla_compliance_pct` (also retained in `sla_compliance_pct` with `sla_compliance_scope="completed_cases_only"`): `MET / (MET + CLOSED_LATE) * 100` = **`100.0%`** (`1/1`) on evidence DB; `None` (`N/A`) when `0` completed.
   - `overall_sla_compliance_pct`: `(ON_TRACK + AT_RISK + MET) / total_cases * 100` = **`50.0%`** (`1/2`) on evidence DB; `None` (`N/A`) when `0` total.
   - Added `evaluated_at_utc`, `active_cases_count`, `completed_cases_count`, `non_breached_cases`, `breached_cases`, and plain-English `sla_compliance_explanation`.
   - `Risk Analytics` UI KPI card now displays **Overall SLA (Non-Breached)** prominently alongside `Completed: X% (MET/completed) · Overdue: Y`.
2. **Exact sub-second overdue boundary fix** (`app/services/case_service.py` `_compute_sla`):
   - Replaced `int((due - ref_now).total_seconds()) < 0` (which truncated `-0.5s` to `0` and hid sub-second breaches) with floating-point `exact_rem_sec = (due - ref_now).total_seconds()`, `is_overdue = exact_rem_sec < 0`. `due_at == now` remains `is_overdue = False`.
   - Confirmed SLA clock policy: **elapsed calendar hours (UTC)**; does **not** pause for `PENDING_INFORMATION` or reopens; reopening preserves original immutable `due_at`.
3. **New regression test:** `test_sla_kpi_integrity_subsecond_boundaries_and_dual_rates` covering `due_at == now`, `due_at == now - 0.5s`, `PENDING_INFORMATION`, `MET`, `CLOSED_LATE`, dual rates, and reopen retaining original `due_at`.

---

## 3. Analytics Consistency Audit

| Check | Status | Verified Result |
|---|---|---|
| `assessed + unassessed == total_customers` | **PASS** | `288 + 12 == 300` (live API & isolated evidence DB) |
| `low + medium + high + critical == assessed` | **PASS** | `253 + 21 + 4 + 10 == 288` |
| One latest snapshot per customer per cutoff | **PASS** | Single `method_version` + max `id` per customer; no double-counting in `risk_trend` (`300` at every stored cutoff) |
| `data_quality_summary.records_received` | **PASS** | Fixed & verified `6506` (matches `total_rows_processed`) |
| Reason counts match central registry | **PASS** | All 6 rules (`R01`–`R06`) match `REASON_CODES` |
| Multi-case customer deduplication | **PASS** | `3` cases across `2` customers reports `unique_customers_with_cases = 2` |
| Analyst RBAC & activity scoping | **PASS** | Analyst `/audit-logs` → `403`; Analyst `/analytics/activity` → `analyst_operational` (no `authorization_denied` leak) |
| Dual SLA reconciliation | **PASS** | `MET=1`, `OVERDUE=1`, `completed=100.0% (1/1)`, `overall=50.0% (1/2)`, `evaluated_at_utc` included |

---

## 4. Before / After Live Database Integrity (`data/riskradar.db`)

| Table | Before Audit | After Audit | Identical |
|---|---:|---:|---|
| `customers` | 300 | 300 | Yes |
| `devices` | 450 | 450 | Yes |
| `login_events` | 3,000 | 3,000 | Yes |
| `transactions` | 2,500 | 2,500 | Yes |
| `reviewed_outcomes` | 40 | 40 | Yes |
| `ingestion_runs` | 2 | 2 | Yes |
| `quarantine_records` | 131 | 131 | Yes |
| `feature_snapshots` | 1,500 | 1,500 | Yes |
| `risk_snapshots` | 1,800 | 1,800 | Yes |
| `risk_reasons` | 278 | 278 | Yes |
| `anomaly_models` | 1 | 1 | Yes |
| `anomaly_results` | 288 | 288 | Yes |
| `investigations` | 0 | 0 | Yes |
| `investigation_cases` | 0 | 0 | Yes |
| `investigation_case_decisions` | 0 | 0 | Yes |

*(Note: `audit_logs` grows on live login/RBAC read-check events only, as designed by the append-only audit policy.)*

---

## 5. Live API & 9-Page Streamlit Verification

- Live FastAPI (`http://127.0.0.1:8000`): `/analytics/overview` → `200` (`X-Request-ID` present), `/analytics/sla` → `200`, Analyst `/audit-logs` → `403`, Analyst `/activity` → `analyst_operational`, zero `500` responses.
- All **9/9** Streamlit pages passed `AppTest` against live `:8000` with **`exceptions=0, errors=0`**.

---

## 6. Isolated Evidence Files

- `evidence/prompt08/executive-overview.json`
- `evidence/prompt08/risk-distribution.json`
- `evidence/prompt08/risk-reasons.json`
- `evidence/prompt08/investigation-analytics.json`
- `evidence/prompt08/sla-analytics.json`
- `evidence/prompt08/methodology-registry.json`
- `evidence/prompt08/prompt08-performance-summary.json` (`ov_ms=126.49`, `ov_q=25`, `rd_q=7`, `rr_q=4`, `ia_q=2`, `sl_q=1`)
- `evidence/prompt08/dashboard-interaction-results.json`
- `evidence/prompt08/test-results.txt` & `evidence/test-results.txt` (`140 passed, 0 failed, 1 warning`)

---

## 7. Remaining Limitations

- **`RR-29` visual PNG screenshots:** `NOT VERIFIED` / **`Partial`** (Chrome DevTools remote debugging unavailable; no screenshots fabricated).
- **Pre-existing third-party deprecation warning:** `starlette`/`anyio` `BlockingPortal`.
- **In-sample Isolation Forest ranking & synthetic seed-42 data** (explicitly disclosed in methodology docs & UI).
- **Elapsed calendar-hour UTC SLA** without a regional holiday calendar.

---

## 8. Final Verdict

**`PASS` — Ready for acceptance.** Prompt 09 has **not** been started, and no Git commits or pushes were made.
