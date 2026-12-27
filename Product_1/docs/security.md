# Security, Privacy & Reliability Design

## Implemented Security Controls

| Area | Control | Implementation |
| --- | --- | --- |
| Authentication | Signed bearer tokens | HMAC-SHA256 tokens with TTL (`TOKEN_TTL_MINUTES`), verified with `hmac.compare_digest` |
| Password Storage | Salted PBKDF2 | PBKDF2-HMAC-SHA256 (120,000 iterations, random 16-byte salt per user) |
| Authorization (RBAC) | Backend-enforced roles | `require_any_user` (`analyst`, `admin`), `require_admin` (`admin` only). Client headers like `X-Role` are ignored |
| Horizontal Case Isolation | Owner/assignee boundary | Analysts cannot view or mutate cases assigned exclusively to another analyst (`403 case_access_denied` + audited) |
| Sensitive Record Redaction | Role-scoped masking | `is_sensitive` case notes and evidence are redacted to non-owner analysts and `403` on direct detail fetch |
| Activity Feed Scoping | Role-scoped events | `/api/v1/analytics/activity` returns `analyst_operational` success events only to Analysts (excludes `authorization_denied`) |
| Unauthorized Auditing | Forensic trail | Failed logins (`401`) and RBAC denials (`403`) append to `audit_logs` with `request_id` correlation |
| Input Validation | Strict schemas | Pydantic v2 models, domain enums, ISO-4217 currency checks, UTC timestamp validation (`422 invalid_timestamp`) |
| SQL Injection | Parameterized queries | SQLAlchemy 2.0 ORM expressions throughout (no interpolated raw SQL inputs) |
| Path Safety & Artifact Integrity | Controlled directories | Ingestion `source_dir` restricted inside `data/`; `data/models/*.joblib` rejects `/`, `\`, `..`, `:`, empty names, checks SHA-256 checksum before load, refuses overwrites (`409`) |
| Error Sanitization | Consistent JSON envelope | `{"error": {"code", "message", "details"}}` with no stack traces |
| Safe Logging & Metadata | Redaction filters | `RedactingFilter` strips bearer tokens/emails; `sanitize_dict` masks secrets in logs and user-supplied evidence `metadata` |
| Secrets Management | Environment config | `.env.example` holds local dev defaults only; `.env` and `data/models/` gitignored; no literal passwords in `README.md` |
| Concurrency & Atomicity | Optimistic locking + rollback | `version_number` CAS updates (`409 case_version_conflict`) and `try/except: db.rollback(); raise` across all case mutations |

## Role-Based Access Matrix

| Operation | Public | Analyst | Admin |
| --- | :---: | :---: | :---: |
| `GET /health`, `/api/v1/health`, `/risk/methodology`, `/analytics/methodology`, `POST /auth/login` | Yes | Yes | Yes |
| Executive Overview, Risk Analytics, Queue, Customer Profile/Activity/Devices, Read-Only Model Comparison | No (`401`) | Yes | Yes |
| `POST /ingestion/run`, `GET /ingestion/quarantine*` | No (`401`) | **No (`403`)** | Yes |
| `POST /features/batch`, `POST /risk/score*` | No (`401`) | **No (`403`)** | Yes |
| `POST /anomaly/train`, `POST /anomaly/score*` | No (`401`) | **No (`403`)** | Yes |
| Cases: create (unassigned/self), work own/unassigned, add notes/evidence/decisions, resolve/close | No (`401`) | Yes | Yes |
| Cases: access another analyst's assigned case, reassign others, direct close from `OPEN`, reopen `RESOLVED`/`CLOSED` | No (`401`) | **No (`403`)** | Yes |
| `GET /api/v1/audit-logs` | No (`401`) | **No (`403`)** | Yes |

Override `AUTH_SECRET_KEY`, `DEMO_ADMIN_PASSWORD`, and `DEMO_ANALYST_PASSWORD` via `.env` before running in any shared environment.
