# RiskRadar — Prompt 08 Implementation Plan

## 1. Pre-Implementation Inspection Findings

### Existing Functionality Reused
- **Database models (24 tables):** `Customer`, `Device`, `LoginEvent`, `Transaction`, `ReviewedOutcome`, `FeatureSnapshot`, `RiskSnapshot`, `RiskReason`, `AnomalyModel`, `AnomalyResult`, `Investigation`, `InvestigationHistory`, `InvestigationCase`, `InvestigationNote`, `InvestigationNoteRevision`, `InvestigationEvidence`, `InvestigationAssignmentHistory`, `InvestigationStatusHistory`, `InvestigationDecision`, `IngestionRun`, `QuarantineRecord`, `AuditLog`, `User`, `SchemaMetadata`.
- **Registries & services:** `app/services/reason_registry.py` (`R01`–`R06`, `derive_assessment_status`), `app/services/feature_registry.py` (`features-v1.0`, `hv-baseline-v1.0`), `app/services/case_service.py` (`_compute_sla`, `SLA_HOURS_BY_PRIORITY`, `_ensure_case_access`, redaction rules), `app/services/anomaly_service.py` (`_serialize_model`, `ISOLATION_FOREST_FEATURES`).
- **Auth & RBAC:** `app/api/dependencies.py` (`require_any_user`, `require_admin`, `authorization_denied` auditing).
- **UI shell:** `app/ui/dashboard.py`, `app/ui/api_client.py`, `app/ui/theme.py`, `app/ui/methodology.py`, `app/ui/investigation_history.py`.

### Defects / Gaps Identified During Inspection
1. `GET /api/v1/analytics/overview` counted legacy `investigations` (`0`) instead of Prompt 07 `investigation_cases`.
2. `overview` omitted `unassessed` as a distinct bucket (unassessed `no_activity` customers were folded into `low`).
3. `overview` `risk_trend` ran raw `GROUP BY category` without deduplicating `method_version` / revisions — double-counting 600 rows at `2026-10-31T23:59:59Z` where both `risk-rules-v1.0` and `risk-rules-v1.0-p05` exist.
4. `overview` iterated `s.reasons` per row inside a loop (N+1 SELECT pattern).
5. Invalid `as_of` on `overview` raised raw `ValueError` (HTTP `500`) instead of `422 invalid_timestamp`.
6. `get_methodology_payload()` in `reason_registry.py` listed stale Isolation Forest defaults (`n_estimators=100`, `contamination="auto"`) rather than actual persisted `isolation-forest-v1.0` metadata and in-sample evaluation disclosure.
7. `app/ui/investigation_history.py` only exposed legacy `/api/v1/investigations`, not Prompt 07 enterprise case history (status, assignment, note revisions, evidence, decisions, SLA).
8. Missing dedicated, filterable Prompt 08 analytics endpoints (`/risk-distribution`, `/risk-reasons`, `/investigations`, `/sla`, `/activity`).

## 2. Files to Create
- `app/schemas/analytics.py`
- `app/services/analytics_service.py`
- `app/ui/analytics.py` (Risk Operations Analytics screen with interactive filters + reset)
- `tests/unit/test_executive_analytics_prompt08.py`
- `tests/integration/test_dashboard_api_prompt08.py`
- `tests/integration/test_dashboard_ui_prompt08.py`
- `scripts/generate_prompt08_evidence.py`
- `docs/EXECUTIVE_DASHBOARD.md`, `docs/ANALYTICS_DEFINITIONS.md`, `docs/METHODOLOGY_AND_RESPONSIBLE_USE.md`, `docs/PROMPT_08_FINAL_AUDIT.md`

## 3. Files to Modify
- `app/api/routes/analytics.py` (upgrade `/overview` backward-compatibly + add `/risk-distribution`, `/risk-reasons`, `/investigations`, `/sla`, `/activity`, `/methodology`)
- `app/services/reason_registry.py` (sync `anomaly_detection` metadata defaults with actual Prompt 06 model)
- `app/ui/api_client.py` (add typed client methods for new analytics endpoints)
- `app/ui/dashboard.py` (upgrade Executive Overview KPIs, unassessed bucket, workload, data quality jump, recent activity, Risk Operations Analytics nav)
- `app/ui/methodology.py` (live persisted Isolation Forest metadata, `R01`–`R06` rule IDs, full 12-feature registry, explicit in-sample limitation & responsible-use panel)
- `app/ui/investigation_history.py` (consolidated Prompt 07 case history + RBAC-safe audit viewer)
- `docs/FINAL_ACCEPTANCE_CHECKLIST.md`

## 4. Security Considerations
- All aggregations execute server-side in SQLAlchemy with parameterized queries.
- Analysts see only permitted case aggregations (`assigned_to IS NULL`, `assigned_to == actor`, or `created_by == actor`) matching Prompt 07 horizontal RBAC.
- System `AuditLog` endpoint remains Admin-only (`403` audited for Analysts). `/analytics/activity` returns only non-sensitive high-level operational events to Analysts (excluding `authorization_denied`/admin internals) and full sanitized summaries to Admins.
- Invalid date/filter inputs return structured `422` errors.

## 5. Verification & Test Plan
- Direct independent SQL/Python expected counts vs API outputs across empty DB, customers-without-snapshots, multiple revisions per customer, unassessed customers, multiple cases per customer, missing timestamps, invalid filters, RBAC, N+1 SELECT count, refresh after ingestion/scoring/case mutations, registry consistency, and interactive Streamlit `AppTest`.
- Isolated temp DB evidence generation into `evidence/prompt08/` (zero mutation of `data/riskradar.db`).
- Full regression suite (`pytest`) saved UTF-8 to `evidence/prompt08/test-results.txt` and `evidence/test-results.txt`.
