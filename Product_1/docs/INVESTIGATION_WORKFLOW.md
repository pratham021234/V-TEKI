# RiskRadar — Enterprise Investigation Workflow (`Prompt 07`)

## Overview

RiskRadar's Investigation Workflow & Case Management subsystem (`app/models/case.py`, `app/services/case_service.py`, `app/api/routes/cases.py`, `app/ui/cases.py`) enables authorized analysts and administrators to manage end-to-end risk investigations while maintaining strict separation between:

1. **Automated risk indicators** (Prompt 05 `R01`–`R06` scores & Prompt 06 Isolation Forest rankings).
2. **Analyst observations & notes** (immutable base entries with append-only correction revisions).
3. **Structured evidence records** (validated internal database references with SHA-256 integrity hashes).
4. **Human investigation decisions** (append-only decisions — never auto-derived from scores).

## Case Creation Paths

- **From Customer Investigation UI:** Pre-populates `customer_id`, `risk_snapshot_id`, and `source_type="CUSTOMER_INVESTIGATION"`.
- **From Investigation Queue UI:** Pre-populates `customer_id`, `risk_snapshot_id`, and `source_type="RISK_QUEUE"`.
- **Manual / API Creation (`POST /api/v1/cases`):** Accepts optional `risk_snapshot_id`, `anomaly_result_id`, and `feature_snapshot_id`, auto-linking attached snapshots as immutable evidence items (`RISK_RULE`, `ANOMALY_RESULT`, `FEATURE_SNAPSHOT`).

## Duplicate Safeguard

Before opening a case, the service checks for existing non-`CLOSED` cases for the same `customer_id`:
- Returns HTTP `409 duplicate_active_case` listing existing active case references.
- Separate investigations remain permitted when `allow_duplicate=true` **and** a non-empty `duplicate_override_reason` is recorded.

## Priority & SLA Policy (Elapsed Calendar Hours UTC)

| Priority | SLA Target | Basis |
|---|---:|---|
| `CRITICAL` | 4 hours | Elapsed calendar hours (UTC) |
| `HIGH` | 24 hours | Elapsed calendar hours (UTC) |
| `MEDIUM` | 72 hours | Elapsed calendar hours (UTC) |
| `LOW` | 120 hours | Elapsed calendar hours (UTC) |

The actual `due_at` UTC timestamp is persisted at creation and is **never** dynamically recalculated if policy defaults change later. Computed SLA states: `ON_TRACK`, `AT_RISK` (<= 25% window remaining), `OVERDUE`, `MET`, `CLOSED_LATE`.

## Limitations

- Uses elapsed calendar hours (UTC) rather than a regional business-holiday calendar.
- Structured evidence references internal database records and external metadata; arbitrary binary file uploads are intentionally excluded.
- This workflow supports internal assessment governance and does not claim external regulatory certification.
