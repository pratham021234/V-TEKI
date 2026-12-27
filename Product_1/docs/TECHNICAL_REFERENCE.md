# RiskRadar Technical Reference

Detailed technical reference for the **70 OpenAPI paths (77 HTTP operations)**, error contracts, versioning, registries, and case/SLA policies. Interactive Swagger UI is served at `http://127.0.0.1:8000/docs`.

## Standard Error Envelope & Correlation

Every HTTP response echoes `X-Request-ID`. All error responses (`401`, `403`, `404`, `409`, `422`, `500`) return sanitized JSON:

```json
{
  "error": {
    "code": "invalid_timestamp",
    "message": "Invalid as_of 'bad-date': Unrecognized timestamp format: 'bad-date'",
    "details": null
  }
}
```

## Versioned Identifiers

| Component | Active Version / Value | Source of Truth |
| --- | --- | --- |
| API Prefix | `/api/v1` | `app/config.py` |
| DB Schema | `1.0.0` (24 tables) | `app/core/constants.py`, `app/models/` |
| Feature Set | `features-v1.0` (12 features) | `app/services/feature_registry.py` |
| High-Value Tx Threshold | `500,000 IDR` (`hv-baseline-v1.0`) | `app/config.py` / `feature_registry.py` |
| High Top-Up 24h Threshold | `1,000,000 IDR` (`topup-24h-baseline-v1.0`) | `app/config.py` / `reason_registry.py` |
| Risk Scoring | `risk-rules-v1.0` / `risk-rules-v1.0-p05` (`R01`–`R06`) | `app/services/reason_registry.py` |
| Isolation Forest | `isolation-forest-v1.0` (`if-features-v1.0`, `standard-scaler-v1.0`) | `app/services/anomaly_service.py` |

## Complete OpenAPI Route Summary (70 Paths / 77 HTTP Operations)

- **Root & Health (3):** `GET /`, `GET /health`, `GET /api/v1/health`
- **Auth (2):** `POST /api/v1/auth/login`, `GET /api/v1/auth/me`
- **Ingestion (7):** `GET /ingestion/manifest`, `GET /ingestion/quality`, `GET /ingestion/quarantine`, `GET /ingestion/quarantine/{record_id}`, `POST /ingestion/run`, `GET /ingestion/runs`, `GET /ingestion/runs/{run_id}`
- **Customers (4):** `GET /customers`, `GET /customers/{customer_id}`, `GET /customers/{customer_id}/activity`, `GET /customers/{customer_id}/devices`
- **Features (5):** `POST /features/batch`, `POST /features/generate`, `GET /features/registry`, `GET /features/{customer_id}`, `GET /features/{customer_id}/history`
- **Risk Scoring (9):** `POST /risk/compare`, `GET /risk/customers/{customer_id}`, `GET /risk/methodology`, `GET /risk/queue`, `GET /risk/registry`, `POST /risk/score`, `POST /risk/score/batch`, `GET /risk/{customer_id}/explanation`, `GET /risk/{customer_id}/history`
- **Anomaly Detection (8):** `GET /anomaly/comparison`, `GET /anomaly/models`, `GET /anomaly/queue`, `POST /anomaly/score`, `POST /anomaly/score/batch`, `POST /anomaly/train`, `GET /anomaly/{customer_id}/explanation`, `GET /anomaly/{customer_id}/history`
- **Enterprise Case Management (20 paths / 25 ops):** `GET/POST /cases`, `GET /cases/dashboard/summary`, `GET /cases/queues/{my,team,unassigned}`, `GET /cases/sla/summary`, `GET /cases/users`, `GET /cases/workload`, `GET/PATCH /cases/{case_id}`, `POST /cases/{case_id}/{assign,unassign,reopen,transition}`, `GET /cases/{case_id}/{assignments,timeline}`, `GET/POST /cases/{case_id}/{decisions,evidence,notes}`, `GET /cases/{case_id}/evidence/{evidence_id}`, `POST /cases/{case_id}/notes/{note_id}/corrections`
- **Legacy Investigations (3):** `GET/POST /investigations`, `GET/PATCH /investigations/{investigation_id}`, `GET /investigations/{investigation_id}/history`
- **Analytics, Audit & Labels (9):** `GET /analytics/{activity,investigations,methodology,overview,risk-distribution,risk-reasons,sla}`, `GET /audit-logs`, `GET /reviewed-outcomes`

## Key Domain Policies

- **Temporal Cutoff:** `lower_boundary <= event_timestamp < as_of` (UTC). Exact `as_of` events are excluded.
- **Case State Machine:** `OPEN`, `IN_PROGRESS`, `PENDING_INFORMATION`, `ESCALATED`, `PENDING_REVIEW`, `RESOLVED`, `CLOSED`. Reopening `RESOLVED`/`CLOSED` requires `POST /api/v1/cases/{case_id}/reopen` (Admin + reason).
- **Optimistic Locking:** `version_number` checked via atomic SQL `UPDATE ... WHERE id=? AND version_number=?`; conflicts return `409 case_version_conflict`.
- **SLA Policy (`elapsed_calendar_hours_utc`):** `CRITICAL=4h`, `HIGH=24h`, `MEDIUM=72h`, `LOW=120h`. Does not pause for `PENDING_INFORMATION` or reopens; `exact_rem_sec < 0` marks overdue. Reports both `completed_sla_compliance_pct` (`MET / (MET + CLOSED_LATE)`) and `overall_sla_compliance_pct` (`(ON_TRACK + AT_RISK + MET) / total_cases`).
- **Evidence Validation:** Internal references validated against actual DB tables and customer ownership (`422 unrelated_device_evidence`, `422 incompatible_assessment_snapshots`); `EXTERNAL_REFERENCE` records set `external_content_verified: false`.

## Deeper References

- [Feature Dictionary](feature_dictionary.md) · [Feature Engineering](FEATURE_ENGINEERING.md) · [Temporal Correctness](TEMPORAL_CORRECTNESS.md)
- [Risk Scoring Methodology](scoring_methodology.md) · [Case API Reference](CASE_API_REFERENCE.md) · [Analytics Definitions](ANALYTICS_DEFINITIONS.md)
