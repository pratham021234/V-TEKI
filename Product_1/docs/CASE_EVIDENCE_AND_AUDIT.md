# RiskRadar — Case Evidence Integrity, Notes & Audit Trail

## Structured Evidence (`investigation_case_evidence`)

Supported types: `TRANSACTION_PATTERN`, `LOGIN_ACTIVITY`, `DEVICE_ACTIVITY`, `SHARED_DEVICE`, `RISK_RULE`, `ANOMALY_RESULT`, `FEATURE_SNAPSHOT`, `ANALYST_OBSERVATION`, `EXTERNAL_REFERENCE`, `OTHER`.

- Internal evidence references (`RISK_RULE`, `ANOMALY_RESULT`, `FEATURE_SNAPSHOT`, `LOGIN_ACTIVITY`, `TRANSACTION_PATTERN`, `DEVICE_ACTIVITY`, `SHARED_DEVICE`) are validated directly against live SQLite tables before persistence; nonexistent or wrong-customer references return HTTP `404`/`422`.
- Every evidence item receives a unique reference (`EVD-000001`) and a canonical SHA-256 `integrity_hash`.
- Historical assessment snapshots attached on case creation are never silently overwritten when newer scoring runs occur.

## Immutable Notes & Corrections

- Notes are persisted in `investigation_case_notes` with immutable `original_content`.
- Corrections (`POST /cases/{id}/notes/{note_id}/corrections`) append a numbered revision in `investigation_case_note_revisions` recording `previous_content`, `new_content`, `correction_reason`, `corrected_by`, and `corrected_at`.

## Chronological Timeline (`GET /cases/{id}/timeline`)

Unifies case creation, status changes, escalations, assignments, notes, note corrections, evidence additions, decisions, resolutions, closures, and reopens with UTC timestamps, event-type filtering, and pagination.

## Audit Events

All material actions emit append-only rows in `audit_logs` carrying `actor`, `actor_role`, `entity_type`, `entity_id`, `status`, sanitized `details_json`, and `request_id` correlation:

`CASE_CREATED`, `CASE_UPDATED`, `CASE_ASSIGNED`, `CASE_REASSIGNED`, `CASE_UNASSIGNED`, `CASE_STATUS_CHANGED`, `CASE_ESCALATED`, `CASE_NOTE_ADDED`, `CASE_NOTE_CORRECTED`, `CASE_EVIDENCE_ADDED`, `CASE_DECISION_RECORDED`, `CASE_RESOLVED`, `CASE_CLOSED`, `CASE_REOPENED`, plus `authorization_denied` on denied privileged/horizontal access attempts.
