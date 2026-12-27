# RiskRadar — Executive Intelligence Dashboard (`Prompt 08`)

## Navigation & Screens

All screens consume live FastAPI endpoints under `/api/v1` — **zero** frontend business calculations, mock data, or direct database imports:

1. **Executive Overview** (`app/ui/dashboard.py`): 8 primary KPI cards, 5-category Risk Distribution donut (`Low`, `Medium`, `High`, `Critical`, `Unassessed`), 7-state Investigation Case Status bar, Operational Workload & SLA snapshot, Deduplicated Risk-Assessment Trend, Reason Code frequency, Data Quality summary with direct navigation button, and RBAC-scoped Recent Activity.
2. **Risk Analytics** (`app/ui/analytics.py`): Synchronized filters (`As-Of`, `Risk Category`, `Assessment Status`, `Reason Code`, `Case Status`, `Assigned Analyst`, `Date From/To`) with **Reset Filters**, Risk Population & Score Histogram, Reason Code Frequency table/chart, Historical Snapshot Trend, Investigation Outcomes, and SLA Breakdown.
3. **Methodology & Limitations** (`app/ui/methodology.py`): Public live transparency page rendering `R01`–`R06` from the central registry, all 12 point-in-time features from `feature_registry.py`, live persisted Isolation Forest metadata with explicit **in-sample evaluation disclosure**, and responsible-use non-goals.
4. **Case History & Audit Viewer** (`app/ui/investigation_history.py`): Consolidated Prompt 07 `InvestigationCase` table with expandable unified timeline, append-only human decisions, RBAC-redacted evidence records, Admin-only system `audit_logs`, and collapsible legacy investigations tab.

Existing screens (**Investigation Queue**, **Customer Investigation**, **Case Management**, **Data Quality & Ingestion**, **Model Comparison**) remain integrated and unchanged in business logic.
