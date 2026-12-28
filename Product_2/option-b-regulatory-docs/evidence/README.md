# RegIntel Evidence Directory Index (Phases 1–9)

This directory contains the actual execution outputs, JSON verification summaries, acceptance matrix, demonstration script, and live UI screenshots for **RegIntel (Product 02)**.

| Phase | Artifact(s) | Purpose | Key Result |
|---|---|---|---|
| **Phase 1** | `phase-01-results.txt` | Project foundation, 5 synthetic documents, manifest, role policy, 9 DB tables | `24 passed` |
| **Phase 2** | `phase-02-results.txt` | Deterministic ingestion, SHA-256 verification, stable sections, exact offsets | `49 passed` |
| **Phase 3** | `phase-03-results.txt`, `phase-03-extraction-summary.json` | Deterministic obligation extraction & deadline intelligence | `71 passed` · 23 statements, 18 mandatory, 12 timing expressions |
| **Phase 4** | `phase-04-results.txt`, `phase-04-registry-summary.json` | Persistent obligation register, idempotent sync, review workflow & audit trail | `81 passed` · 18 persisted, 0 integrity errors |
| **Phase 5** | `phase-05-results.txt`, `phase-05-security-matrix.json` | Centralized RBAC, SQL pre-retrieval FTS5 search, FastAPI routes | `87 passed` · 0 sensitive audit leaks |
| **Phase 6** | `phase-06-results.txt`, `phase-06-qa-results.json`, `phase-06-citation-validation.json` | Grounded Q&A, 11-check citation validator, `insufficient_evidence` refusal | `93 passed` · 8/8 citations verified verbatim |
| **Phase 7** | `phase-07-results.txt`, `phase-07-security-results.json`, `phase-07-adversarial-cases.json`, `phase-07-authorization-matrix.json` | Untrusted-document boundary, direct/indirect prompt injection hardening | `116 passed` · 0 restricted leaks |
| **Phase 8** | `phase-08-ui-results.txt`, `phase-08-ui-results.json`, `screenshots/` (10 PNGs) | Enterprise Streamlit interface, demo identity switch purge, live screenshots | `127 passed` · 10 live `1440×960` screenshots |
| **Phase 9** | `phase-09-final-acceptance.json`, `phase-09-final-acceptance.txt`, `phase-09-acceptance-matrix.md`, `phase-09-demo-script.md` | Final integration audit, clean-start E2E, Viewer `403` RBAC fix, RI-01–RI-20 matrix, 5-min demo script | **`127 passed, 0 failed, 1 warning`** · 20/20 criteria PASS |

## Phase 8 Live Screenshots (`screenshots/`)

1. `01-overview.png` — Compliance Overview (KPIs, authorized distributions, quick workflows)
2. `02-documents.png` — Authorized Document Library (5 docs as Compliance Officer)
3. `03-document-reader.png` — Document Reader (exact source, stable section ref, offsets)
4. `04-obligation-register.png` — Mandatory Obligation Register (filters, pagination, deadline categories)
5. `05-obligation-detail-review.png` — Obligation Detail & Human Review controls
6. `06-assistant-answered.png` — Regulatory Assistant (`answered` with verified citation card)
7. `07-assistant-insufficient-evidence.png` — Regulatory Assistant (`insufficient_evidence`, 0 citations)
8. `08-security-and-access.png` — Security & Access role matrix and denied audit events
9. `09-audit-trail.png` — Sanitized append-only Audit Trail browser
10. `10-methodology.png` — Methodology, security model, and honest limitations
