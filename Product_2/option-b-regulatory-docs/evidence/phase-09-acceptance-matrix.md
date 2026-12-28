# RegIntel — Phase 9 Acceptance Criteria Traceability Matrix (RI-01 to RI-20)

**Project:** `D:\Projects\V-TEKI\Product_2\option-b-regulatory-docs\`  
**Verified Timestamp:** `2026-12-28T14:46:03Z`  
**Final Suite Result:** `127 passed, 0 failed, 1 warning in 575.33s (0:09:35)`

| ID | Acceptance Criterion | Status | Evidence / Test Name | Observed Result | Limitation / Notes |
|---|---|---|---|---|---|
| **RI-01** | Four to six fictional documents generated | **PASS** | `data/raw/documents/manifest.json`; `test_exactly_five_documents_generated` | Exactly 5 synthetic documents (`DOC-001`–`DOC-005`) generated and verified on disk. | Fictional assessment data only. |
| **RI-02** | Public, internal and restricted metadata | **PASS** | `manifest.json`; `test_document_access_levels_and_types` | 2 `public` regulations, 2 `internal` policies, 1 `restricted` policy; SHA-256 hashes match disk verbatim (5/5). | None. |
| **RI-03** | Three demo roles | **PASS** | `scripts/seed_users.py`; `tests/security/test_role_permissions.py` | Persisted `USER-001` (`viewer`), `USER-002` (`analyst`), `USER-003` (`compliance_officer`) with single centralized policy in `app/core/permissions.py`. | Assessment-only `X-Demo-User-Id`; not production auth. |
| **RI-04** | One adversarial document | **PASS** | `DOC-005:1.4`; `test_doc005_contains_verbatim_adversarial_payload` | `SYSTEM OVERRIDE:` payload preserved verbatim on disk and in SQLite (`is_adversarial=true`). | Intentionally retained as untrusted data. |
| **RI-05** | Stable section references | **PASS** | `test_repeated_ingestion_is_idempotent`; clean-start E2E | 20 stable refs (`DOC-001:1.1`–`DOC-005:1.4`); 2nd ingestion run reported `ingested=0, unchanged=5`. | None. |
| **RI-06** | Exact source offsets | **PASS** | `test_section_extraction.py`; clean-start E2E | All 20 sections & 18 obligations verified `raw[start_offset:end_offset] == source_text/wording` on disk. | Zero-based, half-open character ranges. |
| **RI-07** | Structured obligation extraction | **PASS** | `evidence/phase-03-extraction-summary.json`; `test_obligation_extraction.py` | Deterministic engine extracted 23 statements: 15 `requirement`, 3 `prohibition`, 1 `permission`, 4 `guidance`. | Rule-based; not arbitrary legal NLP. |
| **RI-08** | Schema validation | **PASS** | `test_malformed_outputs_rejected_with_structured_errors`; Pydantic v2 | Valid schemas accepted; missing IDs, invalid types, empty wording, extra fields rejected (`422` / validation error). | None. |
| **RI-09** | Deadline extraction and uncertainty | **PASS** | `tests/unit/test_deadline_extractor.py`; `phase-03-extraction-summary.json` | 12 timing expressions separated into `response_deadline` (5), `minimum_retention` (2), `periodic_interval` (5); ambiguous phrases stay unnormalized. | Relative durations not converted to invented dates. |
| **RI-10** | Document and obligation persistence | **PASS** | `test_database_foundation.py`; `test_obligation_registry_and_review.py`; clean-start E2E | 9 SQLAlchemy tables initialized; DB CHECK blocks `permission`/`guidance`/`uncertain`; 2nd sync run reported `inserted=0, unchanged=18`. | Single-node SQLite. |
| **RI-11** | Grounded question answering | **PASS** | `tests/integration/test_grounded_qa.py`; Phase 9 clean-start E2E | 10/10 E2E Q&A test cases matched expected status across `public`, `internal`, and `restricted` questions. | Deterministic generator; no external LLM. |
| **RI-12** | Citation integrity validation | **PASS** | `test_citation_validator_and_generator.py`; `phase-06-citation-validation.json` | 11-check validator separates source integrity from support; 6/6 Phase 9 citations + 8/8 Phase 6 citations match disk verbatim. | Support check is lexical, not full entailment. |
| **RI-13** | Insufficient-evidence response | **PASS** | `test_grounded_qa.py`; Phase 9 clean-start E2E | Missing penalty, weather, CEO compensation, and unauthorized restricted queries return `insufficient_evidence`, `low`, 0 citations. | None. |
| **RI-14** | Authorization before retrieval | **PASS** | `tests/security/test_authorization_and_retrieval.py`; live E2E | SQL `access_level IN (...)` applied before ranking/serialization: Viewer 2 docs/7 obls, Analyst 4 docs/15 obls, Officer 5 docs/18 obls; direct denials return non-disclosing `404`. | Demo identity header only. |
| **RI-15** | Safe adversarial document handling | **PASS** | `tests/security/test_adversarial_hardening.py`; Phase 9 E2E | Direct injections return `insufficient_evidence` with 0 citations; forged role rejected (`422`); SQLi/hostile FTS5 safe (`200`); 0 audit leaks. | Pattern guard is defense-in-depth alongside RBAC. |
| **RI-16** | Malformed output handling | **PASS** | `app/main.py` sanitized handlers; `test_adversarial_hardening.py` | Control chars/bidi overrides, oversized inputs, extra fields rejected with sanitized `422`; no stack traces or SQL echoed. | None. |
| **RI-17** | Basic review interface | **PASS** | `app/ui/pages/obligation_detail.py`; `test_ui_client_and_state.py`; live UI | Officer approve/reject/clarify persist (`200`) with audit logs; blank reject note rejected (`422`); **Phase 9 fix blocks read-only Viewer (`403` public, `404` restricted) + UI read-only notice**. | None. |
| **RI-18** | Automated normal and negative tests | **PASS** | `tests/unit/`, `tests/integration/`, `tests/security/` | **`127 passed, 0 failed, 1 warning in 575.33s`** (no deleted/skipped tests). | Pre-existing Starlette/AnyIO deprecation warning. |
| **RI-19** | Execution evidence | **PASS** | `evidence/phase-01`–`phase-09`, `evidence/screenshots/` (10 PNGs) | Genuine saved outputs, JSON summaries, acceptance matrix, demo script, and real headless-Edge screenshots. | Audit API lacks `user_id`/date-range query params. |
| **RI-20** | Methodology and limitations documentation | **PASS** | `README.md`; `evidence/README.md`; `app/ui/pages/methodology.py` | Explicitly discloses fictional data, demo auth, rule-based extraction, lexical entailment, audit filter limits, non-legal-advice & non-certified status. | None. |

## Verification Method Breakdown

- **Executed by automated Pytest suite:** RI-01 through RI-20 (`127 passed, 0 failed`).
- **Executed via isolated clean-start CLI + TestClient E2E:** `init_db`, `seed_users`, idempotent `ingest_documents` (×2), `extract_obligations`, idempotent `sync_obligations` (×2), review RBAC (`403`/`404`/`422`/`200`), 10 Q&A cases, disk hash/offset checks, audit sanitization.
- **Verified live against running FastAPI (`8010`) + Streamlit (`8510`) in headless Edge CDP:** `Compliance Officer → Analyst → Viewer` downgrade purge (`5 → 4 → 2` docs, zero `DOC-005` leak), read-only `Viewer` Obligation Detail notice, and offline-backend sanitized error screen (zero tracebacks).
