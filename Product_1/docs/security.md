# Security, Privacy & Reliability Design

## Controls Implemented

| Area | Control | Implementation |
| --- | --- | --- |
| Authentication | Signed bearer tokens | HMAC-SHA256 tokens (`HS256` / `RR-JWT`) with expiry (`TOKEN_TTL_MINUTES`), verified with `hmac.compare_digest` |
| Password Storage | Salted key derivation | PBKDF2-HMAC-SHA256 (120,000 iterations, random 16-byte salt per user) |
| Authorization (RBAC) | Backend-enforced roles | `require_any_user` (`analyst`, `admin`) and `require_admin` (`admin` only). Client headers like `X-Role` are ignored |
| Unauthorized Auditing | Forensic trail | Denied logins (`401`) and RBAC violations (`403`) append entries to `audit_logs` |
| Input Validation | Strict schema checks | Pydantic v2 models + domain enums + query bounds |
| SQL Injection | Parameterized queries | SQLAlchemy 2.0 ORM expressions throughout (zero raw string SQL interpolation) |
| Path Safety | Source dir guard | `POST /api/v1/ingestion/run` restricts custom `source_dir` overrides inside `data/` |
| Error Sanitization | Structured JSON errors | Global exception handlers emit `{"error": {"code", "message", "details"}}` without stack traces |
| Safe Logging | Automatic redaction | `RedactingFilter` strips bearer tokens and email addresses; `sanitize_dict` masks password/token/secret/email/phone keys |
| Secrets Management | Environment config | `.env.example` committed with dev placeholders only; `.env` excluded in `.gitignore` |
| Data Integrity | Relational enforcement | SQLite `PRAGMA foreign_keys=ON`, WAL mode, unique constraints, rollback on failure |
| Auditability | Append-only history | `investigation_history` and `audit_logs` never overwrite prior records |

## Role-Based Access Matrix

| Operation | Public | Analyst | Admin |
| --- | :---: | :---: | :---: |
| `GET /api/v1/health`, `GET /api/v1/risk/methodology` | Yes | Yes | Yes |
| `POST /api/v1/auth/login` | Yes | Yes | Yes |
| Overview, Queue, Customer Profile/Activity/Devices | No (401) | Yes | Yes |
| Single-Customer Feature Gen / Risk Score / Model Compare | No (401) | Yes | Yes |
| Investigations Create / Update / History | No (401) | Yes | Yes |
| Ingestion Runs List / Dataset Manifest | No (401) | Yes | Yes |
| `POST /api/v1/ingestion/run` | No (401) | **No (403)** | Yes |
| `GET /api/v1/ingestion/quarantine` | No (401) | **No (403)** | Yes |
| `POST /api/v1/risk/score/batch` | No (401) | **No (403)** | Yes |
| `GET /api/v1/audit-logs` | No (401) | **No (403)** | Yes |

## Demo Credentials Warning

Seeded local accounts (`admin`, `analyst`, `analyst2`) exist solely for local assessment review. Override `AUTH_SECRET_KEY`, `DEMO_ADMIN_PASSWORD`, and `DEMO_ANALYST_PASSWORD` via `.env` before running in any shared environment.
