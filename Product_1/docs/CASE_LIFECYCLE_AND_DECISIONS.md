# RiskRadar — Case Lifecycle, Transitions & Decisions

## Controlled State Machine

| Current Status | Permitted Next Statuses (via `/transition`) | Special Operations |
|---|---|---|
| `OPEN` | `IN_PROGRESS`, `PENDING_INFORMATION`, `ESCALATED`, `CLOSED`* | `*CLOSED` from `OPEN` requires Admin + decision + outcome + summary |
| `IN_PROGRESS` | `PENDING_INFORMATION`, `ESCALATED`, `PENDING_REVIEW`, `RESOLVED` | — |
| `PENDING_INFORMATION` | `IN_PROGRESS`, `ESCALATED`, `PENDING_REVIEW` | — |
| `ESCALATED` | `IN_PROGRESS`, `PENDING_REVIEW`, `RESOLVED` | — |
| `PENDING_REVIEW` | `IN_PROGRESS`, `RESOLVED` | — |
| `RESOLVED` | `CLOSED` | Reopen via `POST /reopen` (Admin + reason) |
| `CLOSED` | *(none)* | Reopen via `POST /reopen` (Admin + reason) |

Invalid transitions return HTTP `422 invalid_status_transition` with allowed next statuses. Every update/transition/assignment/reopen uses optimistic locking (`version_number`) and returns HTTP `409 case_version_conflict` on concurrent staleness.

## Human Decision Values

Allowed values stored in `investigation_case_decisions` (append-only):
- `NO_ISSUE_IDENTIFIED`
- `SUSPICIOUS_ACTIVITY_IDENTIFIED`
- `CONFIRMED_POLICY_VIOLATION`
- `INCONCLUSIVE`
- `REFERRED_FOR_FURTHER_REVIEW`

Closure outcomes additionally allow `ADMINISTRATIVE_CLOSURE`. `CONFIRMED_FRAUD` is **explicitly rejected** to keep automated model outputs and human decisions strictly separated from synthetic post-period `reviewed_outcomes`.

## Resolution, Closure & Reopen Guards

- **Resolving (`RESOLVED`)** requires at least one recorded decision with non-empty `findings`, non-empty `rationale`, and either valid `supporting_evidence_references` existing on the case **or** an explicit `no_evidence_reason`.
- **Closing (`CLOSED`)** requires at least one decision, a valid `closure_outcome`, and non-empty `closure_summary`.
- **Reopening (`/reopen`)** is Admin-only, requires a non-empty `reason`, increments `reopen_count`, transitions status to `IN_PROGRESS`, and records both status history and `CASE_REOPENED` audit events.
