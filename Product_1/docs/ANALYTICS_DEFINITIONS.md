# RiskRadar — Analytics & KPI Definitions

Every metric below is computed strictly server-side in `app/services/analytics_service.py` using parameterized SQLAlchemy queries.

| KPI / Metric | Exact Definition | Numerator / Denominator | Missing / Edge Behavior |
|---|---|---|---|
| **Total Customers** | `COUNT(*) FROM customers` | All persisted accounts | `0` on empty DB |
| **Assessed Customers** | Latest deduplicated snapshot per customer (single `method_version` per `as_of`) where `derive_assessment_status(obs) != "unassessed"` | Excludes `no_activity` and unsnapped accounts | `0` when no snapshots exist |
| **Unassessed Customers** | Accounts with `observation_status == "no_activity"` OR no snapshot at `as_of` | Never silently folded into `low` | Equals `total_customers` if unscored |
| **High / Critical Risk** | Latest deduplicated assessed snapshots with `category == "high"` (60–79) / `"critical"` (80–100) | Single `method_version` at `as_of` | `0` when none qualify |
| **Open Cases** | `investigation_cases` in `OPEN`, `IN_PROGRESS`, `PENDING_INFORMATION`, `ESCALATED`, `PENDING_REVIEW` | Case records (not risk bands) | RBAC-scoped for Analysts |
| **Overdue Cases** | Active cases where `case_service._compute_sla()` returns `is_overdue == True` | Elapsed calendar hours UTC | Matches Prompt 07 SLA exactly |
| **Pending Review** | `investigation_cases` with `status == "PENDING_REVIEW"` | Case records | `0` if none |
| **Quarantined Rows** | `COUNT(*) FROM quarantine_records` | Current persisted invalid records | `0` if empty |
| **Reason `% of Assessed`** | `affected_customers / assessed_customers * 100` | Distinct snapshots triggering rule / assessed | `0.0` if `assessed_customers == 0` |
| **Avg Resolution Hours** | Mean `(resolved_at - opened_at)` in hours for cases with both valid UTC timestamps | Excluded if either timestamp is missing/invalid | `None` (`N/A` in UI) if count is `0` |
| **Completed SLA Compliance `%`** (`sla_compliance_pct` / `completed_sla_compliance_pct`) | `MET / (MET + CLOSED_LATE) * 100` | Completed (`RESOLVED`/`CLOSED`) cases only; **excludes** active overdue cases | `None` (`N/A` in UI) if `completed_cases_count == 0` |
| **Overall SLA Compliance `%`** (`overall_sla_compliance_pct`) | `(ON_TRACK + AT_RISK + MET) / total_cases * 100` | All cases incl. active `OVERDUE` and `CLOSED_LATE` in denominator (`elapsed_calendar_hours_utc`, no pause for `PENDING_INFORMATION` or reopens; `exact_rem_sec < 0` is overdue) | `None` (`N/A` in UI) if `total_cases == 0` |
| **Risk Trend** | Deduplicated latest snapshot per `(as_of, customer_id)` within highest `method_version` per cutoff | Stored UTC cutoffs only (no synthetic interpolation) | `trend_sufficient=false` if `< 2` cutoffs |
