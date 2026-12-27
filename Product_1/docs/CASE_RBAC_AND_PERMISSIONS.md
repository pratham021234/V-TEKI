# RiskRadar — Case RBAC & Access Permissions

Enforced strictly in the backend (`app/services/case_service.py` and `app/api/dependencies.py`). Denied actions emit `authorization_denied` audit records.

| Capability | Analyst (`analyst` / `analyst2`) | Admin (`admin`) |
|---|---|---|
| View unassigned / own assigned / own created cases | Yes | Yes |
| View another analyst's assigned case | **Denied (`403`)** | Yes |
| Create case (unassigned or self-assigned) | Yes | Yes |
| Create case assigned to another user | **Denied (`403`)** | Yes |
| Self-assign an unassigned case | Yes | Yes |
| Reassign another analyst's case | **Denied (`403`)** | Yes |
| Unassign own case / any case | Own only | Any |
| Add notes, corrections, evidence, decisions on accessible case | Yes | Yes |
| View sensitive notes/evidence (`is_sensitive=true`) | Assignee / Creator only (redacted otherwise) | Yes |
| Close directly from `OPEN` | **Denied (`403`)** | Yes |
| Reopen `RESOLVED` or `CLOSED` case | **Denied (`403`)** | Yes |
| View team workload summary | Own row + unassigned bucket | All users + unassigned |
| Inspect system `audit_logs` | **Denied (`403`)** | Yes |
