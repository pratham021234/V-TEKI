# Technical Decision Note — V-TEKI AI Solution Engineer Assessment 2027

**Scope:** Design summary across all four implemented assessment options (`RiskRadar`, `RegIntel`, `WorkFlowGuard`, `DataSentinel`).  
**Target length:** Concise engineering overview (≤ 6 pages exported to PDF).  
**Key shared principle:** Use deterministic, inspectable software where correctness, authorization, reproducibility, and auditability matter — never substitute ungrounded heuristics or LLMs for policy enforcement, human judgment, or evidence verification.

---

## Cross-Cutting Architectural Choice

All four projects use a **decoupled modular monolith** pattern: one FastAPI REST backend, one SQLite database (`PRAGMA foreign_keys = ON`, SQLAlchemy 2.x ORM), and one HTTP-only Streamlit dashboard. Zero Streamlit modules import SQLite, SQLAlchemy, ML models, or raw CSVs directly. This eliminates microservice coordination overhead, runs fully offline without paid APIs or Docker, and keeps every validation, RBAC, privacy, and audit boundary centralized on the backend.

---

## 1. Option A — RiskRadar (Fraud & Risk Intelligence)

**1. Problem & Objective:** Help digital wallet risk analysts answer *"As of now, which customers should we review first, and why?"* despite dirty event logs, shared devices, and unreliable legacy block flags — without automatically declaring fraud or blocking accounts.

**2. Architecture:** `app/ui/` (9 Streamlit screens) → `app/api/routes/` (10 routers, 70 OpenAPI paths) → `app/services/` (ingestion, quarantine, 12 features, rules `R01–R06`, Isolation Forest, 7-state cases, analytics) → SQLite (24 tables) + SHA-256-verified `data/models/*.joblib`.

**3. Major Technical Decisions:**
- **Strict point-in-time isolation (`< as_of` UTC):** Prevents temporal leakage; `no_activity` (`12` customers) is explicitly separated from `low` risk (`253`). Post-period `reviewed_outcomes` (`40` rows) are excluded from features, rules, and training.
- **Central versioned rule registry (`R01–R06`):** Produces an explainable `0–100` integer prioritization index capped at `100`, with explicit `0`-point safeguards for shared devices alone and `legacy_blocked` alone.
- **Complementary Isolation Forest (`isolation-forest-v1.0`):** Unsupervised comparison (`n_estimators=200, contamination=0.05, random_state=42`) over 10 numeric features. Top-20 overlap (`15/25 = 60.0%`) and Spearman `0.6093` surface disagreements rather than pretending to be supervised fraud probabilities.
- **Enterprise 7-state case lifecycle:** Optimistic locking (`version_number`), duplicate-active-case prevention (`409`), immutable note revisions, SHA-256 evidence references, append-only human decisions (`CONFIRMED_FRAUD` excluded), and dual SLA compliance reporting (`overall` vs `completed`).

**4. Alternatives Considered:** Supervised classifier (rejected: only 40 post-period labels, severe overfitting risk); GNN/deep learning (rejected: disproportionate complexity, poor analyst explainability); live streaming (explicit non-goal).

**5. Security & Privacy:** PBKDF2-HMAC-SHA256 passwords (120k iterations), HMAC-SHA256 bearer tokens, backend `admin`/`analyst` RBAC + horizontal case isolation (`403 case_access_denied`), `RedactingFilter` + `sanitize_dict`, explicit CORS allow-list, and path-traversal + SHA-256 artifact checks on `data/models/`.

**6. Verification:** `140/140` Pytest tests verified (`139` pass + `3/3` standalone UI rerun after parallel CPU timeout), 24-table SQLite integrity `ok`, live `/api/v1/health` + 70 OpenAPI paths verified, 9/9 live `1440×960` Edge CDP screenshots captured.

**7. Limitations & Trade-offs:** Synthetic data (`seed=42`); sparse labels prevent accuracy/recall claims; Isolation Forest metrics are in-sample descriptive ranking; UTC calendar-hour SLAs ignore regional holidays; `.env.example` holds local dev defaults that must be rotated in shared environments.

---

## 2. Option B — RegIntel (Regulatory & Document Intelligence)

**1. Problem & Objective:** Transform regulatory and internal policy documents into exact-offset obligations and grounded Q&A while enforcing clearance boundaries and treating document text as untrusted data.

**2. Architecture:** `app/ui/` (9 views, HTTP-only) → `app/api/` (15 OpenAPI paths) → `authorization_service` + `permissions.py` → SQLite FTS5 pre-filtered retrieval → `evidence_selector` + `answer_generator` → 11-check `citation_validator` → SQLite (9 ORM tables + FTS5).

**3. Major Technical Decisions:**
- **Character-exact provenance:** Stable section refs (`DOC-001:1.2`) and zero-based half-open `[start_offset, end_offset)` spans verified against SHA-256-hashed unmodified source files.
- **Strict mandatory-register separation:** SQLite `CHECK` constraints permit only `requirement` (`15`) and `prohibition` (`3`) rows in `obligations`; `permission` (`1`) and `guidance` (`4`) remain inspectable in extraction JSON only. Deadlines stay semantically distinct (`response_deadline`, `minimum_retention`, `periodic_interval`, `ambiguous`) without inventing calendar dates.
- **SQL-layer pre-retrieval RBAC:** `WHERE documents.access_level IN (...)` runs *before* FTS5 ranking or snippet serialization; unauthorized direct IDs return non-disclosing `404`.
- **Grounded Q&A + 11-check citation validator:** Separates source integrity (hash, ownership, bounds, slice match) from answer support (lexical stemmed claim grounding). Unsupported questions return `insufficient_evidence` with `0` citations.

**4. Alternatives Considered:** External LLM RAG + vector DB (rejected: introduces API egress, nondeterministic drift, opaque grounding, and cost for a 5-document corpus); OCR/PDF ingestion (explicit non-goal).

**5. Security & Privacy:** Centralized `ROLE_ACCESS_POLICY` (`viewer`, `analyst`, `compliance_officer`); Phase 9 fix blocks `viewer` mutations (`403`); `extra="forbid"` rejects forged roles (`422`); `injection_guard.py` filters embedded directives (`DOC-005:1.4`) from policy claims while keeping verbatim text for authorized inspection; control-char/bidi rejection; audit key stripping; scoped UI state purge on identity downgrade.

**6. Verification:** `127/127` Pytest tests verified (`1062.68s`), SQLite integrity `ok`, FTS5 active, live RBAC verified (`2`/`4`/`5` docs; `DOC-005` → `404` for Viewer), 20/20 sections & 18/18 obligations verified verbatim, 10/10 live screenshots preserved.

**7. Limitations & Trade-offs:** Dev-only `X-Demo-User-Id` header (not SSO/OIDC/MFA); rule-based extraction narrower than general legal NLP; lexical support validation is not full semantic entailment; keyword FTS5 misses cross-synonym queries; no multi-tenant isolation; audit API lacks `user_id`/date-range query params.

---

## 3. Option C — WorkFlowGuard (Agentic Workforce Automation)

**1. Problem & Objective:** Safely convert messy free-form employee requests (invoices, system access, leave, equipment) into policy-governed, human-approved, idempotent actions — proving that untrusted text cannot bypass policy or trigger duplicate side effects.

**2. Architecture:** `app/ui/` (6-page Streamlit control centre) → `app/api/` (22 OpenAPI paths) → `services/` (intake, classifier, extractor, `Decimal` money parser, YAML policy engine, approval router/service, execution orchestrator, SQL analytics) → `IntegrationRegistry` (4 mocks) → SQLite WAL (7 tables).

**3. Major Technical Decisions:**
- **Deterministic orchestration (explicitly NOT LLM agents):** Interpretation uses inspectable rules with `unknown` fallback; AI/text never controls authorization or execution.
- **Exact `Decimal` IDR parsing & ambiguity rejection:** Handles `IDR 12.500.000`, `Rp 4,750,000`, `Rp 2.500.000,50`, and rejects floats, foreign currencies, and ambiguous phrases (`"around 5 million"`) into `NEEDS_INFO`.
- **Fail-closed YAML policy + strict human gate:** `data/approval_policy.yaml` routes invoices (`≤ IDR 10,000,000` Manager, `>` Finance Approver), access (IT Admin), leave/equipment (Manager); forbids self-approval; requires exact assignee for approve/reject/execute/retry.
- **Durable execution idempotency & recovery:** Claims `EXEC:<request_id>:<operation>` in a committed short transaction with DB `UNIQUE` constraints *before* calling an adapter; supports bounded retries (max 3) and flags stale `RUNNING` jobs (`recovery_required`, `409`).

**4. Alternatives Considered:** Autonomous LLM tool-calling agent (rejected: violates least privilege on financial/IAM mutations); BPMN/workflow platform (explicit non-goal); floating-point currency math (rejected: rounding defects).

**5. Security & Privacy:** DB-backed employee lookup (`X-Employee-Id`, `401`/`403`); `extra="forbid"`; ORM immutability listeners on `AuditLog` and `Request.original_text`; redacted audit search/timeline; failure injection internal-only. **Audit fix:** sanitized `422` validation errors in `app/main.py` to strip raw `input` values.

**6. Verification:** `286/286` Pytest tests verified (`842.30s`) + post-edit `5/5` API tests, both DBs integrity `ok`, live `:8013` check verified (`10` demo requests, `112` audit events), 12 preserved Stage 9/10 screenshots.

**7. Limitations & Trade-offs:** Dev `X-Employee-Id` header (not OIDC/JWT); local DB transactions cannot guarantee universal distributed exactly-once against real networks (requires outbox + provider keys in prod); `GET /api/requests` and `GET /api/requests/{id}` are unscoped in local build; SQLite single-writer contention; simulated-only adapters.

---

## 4. Option D — DataSentinel (Data Governance & Privacy Intelligence)

**1. Problem & Objective:** Discover sensitive columns across heterogeneous exports with missing metadata and ambiguous fields — avoiding both regex-only false positives and turning the governance tool itself into a secondary raw-PII breach target.

**2. Architecture:** `dashboard/` (8-page floating-dock Streamlit UI, HTTP-only) → `app/api/` (24 OpenAPI paths) → `services/` (source registry, strict CSV validator, in-memory profiler, contextual PII detector, sensitivity classifier, YAML policy engine, review/remediation/analytics) → SQLite WAL (10 tables) + read-only synthetic `data/*.csv`.

**3. Major Technical Decisions:**
- **Aggregate-only profiling & zero raw-sample persistence:** Raw cell values are inspected strictly in memory during profiling. Only counts, percentages, min/max lengths, and abstract shape categories (`email_like_shape`, `digits_16`, etc.) persist; classification reads *only* persisted `ColumnProfile` rows.
- **Context-aware false-positive guards:** Distinguishes `employees.national_id` (`NATIONAL_ID`/`RESTRICTED`, `96.0`) from 16-digit `orders.order_number` (`INTERNAL_IDENTIFIER`/`INTERNAL`, `94.0`) and refuses to label context-free 16-digit columns (`UNKNOWN`/`REVIEW_REQUIRED`, `40.0`).
- **Honest uncertainty over forced labels:** Ambiguous free text (`event_details`, `metadata`) and generic names (`field_01`, `field_02`) stay `REVIEW_REQUIRED`. Heuristic scores are explicitly labeled non-probabilistic.
- **YAML policy engine with deduplication:** `POL-001–POL-005`, `POL-001` vs `POL-005` overlap suppression, SQLite partial unique index (`uq_active_policy_finding` using `column_scope="__SOURCE__"` to avoid SQLite `NULL` uniqueness bypass), `FALSE_POSITIVE` fingerprint suppression, and auto-resolution.

**4. Alternatives Considered:** LLM-based cell classification (rejected: external PII egress, cost, nondeterminism); regex-only length detection (rejected: misclassifies order numbers); automatic CSV redaction/deletion (rejected: destructive risk).

**5. Security & Privacy:** `resolve_safe_data_path()` containment/extension/null-byte checks; relative paths only in APIs; `SensitiveDataFilter` log redaction; sanitized `422` errors; read-only `/api/audit-logs` (`405` on write methods). **Audit hardening:** added ORM `before_update`/`before_delete` listeners on `AuditLog` plus 5 new zero-persistence/security tests.

**6. Verification:** `55/55` Pytest tests verified (`16.65s`), full raw-SQLite-bytes/table/API/debug-log sweep confirmed **0 leaked samples** (incl. embedded log emails), live `:8014`/`:8015` E2E verified (`31` audit events), 8/8 live `1440×960` Edge CDP screenshots captured.

**7. Limitations & Trade-offs:** No authentication/RBAC (`reviewer` is self-declared); no runtime IAM/ACL inspection; cross-system pipeline data lineage is not implemented (explicitly out of scope in `Product_4/Blueprint.txt:1010`); deterministic rules miss arbitrary unstructured PII; CSV-only connectors; single-node SQLite; free-text review comments require reviewer care.

---

## Summary Comparison & Production Readiness Path

| Option | Core Differentiator | Primary Production Gap |
| --- | --- | --- |
| **RiskRadar (A)** | Strict `< as_of` temporal isolation + rules vs IF comparison | Real payment/streaming ingestion, validated fraud labels, managed secret rotation |
| **RegIntel (B)** | Pre-retrieval SQL RBAC + exact offsets + 11-check citations | OIDC/JWT auth, PostgreSQL + Alembic, semantic retrieval/entailment |
| **WorkFlowGuard (C)** | Fail-closed policy + durable idempotency + atomic human gate | OIDC/JWT auth, scoped request reads, transactional outbox + real adapters |
| **DataSentinel (D)** | Zero raw-sample persistence + contextual FP guards + uncertainty | Auth/RBAC, runtime IAM inspection, DB/cloud connectors, pipeline lineage |
