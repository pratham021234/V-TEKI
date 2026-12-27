# RiskRadar — Case Management API Reference (`/api/v1/cases`)

All endpoints require `Authorization: Bearer <token>` and return consistent JSON errors (`{"error": {"code", "message", "details"}}`) with `X-Request-ID` header propagation.

## Endpoints

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/api/v1/cases/dashboard/summary` | KPI counts, status/priority/SLA distributions, recently updated cases |
| `GET` | `/api/v1/cases/sla/summary` | Calendar-hour UTC SLA targets and status counts |
| `GET` | `/api/v1/cases/workload` | Active case counts by assignee, priority, overdue, and unassigned bucket |
| `GET` | `/api/v1/cases/users` | Active assignable users |
| `GET` | `/api/v1/cases/queues/my` | Cases assigned to authenticated user |
| `GET` | `/api/v1/cases/queues/unassigned` | Unassigned cases |
| `GET` | `/api/v1/cases/queues/team` | Permitted team queue with filters and pagination |
| `POST` | `/api/v1/cases` | Create case (with duplicate active case safeguard) |
| `GET` | `/api/v1/cases` | List/filter/sort/paginate cases |
| `GET` | `/api/v1/cases/{case_id}` | Case detail + immutable evidence workspace |
| `PATCH` | `/api/v1/cases/{case_id}` | Update title/description/type/priority (optimistic `expected_version`) |
| `POST` | `/api/v1/cases/{case_id}/transition` | Controlled state transition (incl. `RESOLVED`/`CLOSED` guards) |
| `POST` | `/api/v1/cases/{case_id}/reopen` | Admin-only reopen from `RESOLVED`/`CLOSED` with mandatory reason |
| `POST` | `/api/v1/cases/{case_id}/assign` | Assign or reassign to active user |
| `POST` | `/api/v1/cases/{case_id}/unassign` | Return case to unassigned queue |
| `GET` | `/api/v1/cases/{case_id}/assignments` | Append-only assignment history |
| `POST` | `/api/v1/cases/{case_id}/notes` | Add immutable note (optional `is_sensitive`) |
| `GET` | `/api/v1/cases/{case_id}/notes` | List notes and revision histories (sensitive redacted if unauthorized) |
| `POST` | `/api/v1/cases/{case_id}/notes/{note_id}/corrections` | Append revision without overwriting original content |
| `POST` | `/api/v1/cases/{case_id}/evidence` | Attach validated structured evidence with SHA-256 hash |
| `GET` | `/api/v1/cases/{case_id}/evidence` | List evidence items |
| `GET` | `/api/v1/cases/{case_id}/evidence/{evidence_id}` | Get single evidence item (sensitive RBAC-checked) |
| `POST` | `/api/v1/cases/{case_id}/decisions` | Record append-only human decision |
| `GET` | `/api/v1/cases/{case_id}/decisions` | List decision history |
| `GET` | `/api/v1/cases/{case_id}/timeline` | Chronological unified timeline with `event_type` filter & pagination |

## Example Create Case Request

```json
{
  "customer_id": "CUST-1001",
  "title": "Review rapid top-up and failed login burst",
  "description": "Triggered R01, R02, R03, R04, R05, R06 at Oct 31 cutoff.",
  "case_type": "RISK_REVIEW",
  "priority": "CRITICAL",
  "initial_rationale": "Prioritized from investigation queue.",
  "source_type": "RISK_QUEUE",
  "risk_snapshot_id": 1201,
  "assigned_to": "analyst"
}
```
