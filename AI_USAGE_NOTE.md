# AI Usage Note — V-TEKI AI Solution Engineer Assessment 2027

**Scope:** AI assistance disclosure across all four options (`RiskRadar`, `RegIntel`, `WorkFlowGuard`, `DataSentinel`). *(≤ 1 page)*

## 1. AI Tools Used
- **Antigravity (Google DeepMind):** Used during the `2026-12-30` audit pass for code/security review, targeted hardening, live verification, headless Edge CDP screenshots, and documentation.
- **Prior development (`2026-12-27`–`2026-12-30`):** *Candidate to confirm exact tools used during initial build.*
- **Runtime AI inside apps:** **None.** All four run locally with zero external LLM APIs or paid cloud services (RiskRadar uses local Scikit-learn `IsolationForest`; Options B–D use deterministic rules).

## 2. Responsibility Split

| Area | AI Assistance | Candidate Ownership |
| --- | --- | --- |
| **Design & docs** | Auditing blueprint trade-offs, drafting submission markdown | Approving architecture, scope limits, and disclaimers |
| **Code fixes** | Sanitizing WorkFlowGuard `422` errors, adding DataSentinel ORM `AuditLog` immutability listeners, updating stale doc rows | Reviewing diffs and preserving business logic |
| **Testing & security** | Adding `test_security_and_privacy.py`, running 608 tests and static secret/SQL/UI-isolation scans | Confirming coverage and rotating local dev defaults |
| **Evidence** | Capturing live Edge CDP PNGs (Options A & D) and running live endpoint checks | Confirming final accuracy and actual hours below |

## 3. Review & Verification
Every change was verified by real execution: **608/608 Pytest tests** (`140` A, `127` B, `286` C, `55` D), live FastAPI `/health` + OpenAPI + RBAC/E2E checks, SQLite `PRAGMA integrity_check`, static secret/SQL/UI-isolation scans, and visual inspection of captured PNGs. One overly broad assertion in the new DataSentinel `422` test (`"input"` matching `"Extra inputs are not permitted"`) was caught by Pytest and fixed.

## 4. Time Spent per Option *(Pending Candidate Confirmation)*
Personal effort hours are **not tracked in Git**. Candidate must confirm or replace the last column before submitting:

| Option | Commits | Verified Commit Span (`+0530`) | Actual Hours |
| --- | ---: | --- | --- |
| **A — RiskRadar** (`Product_1`) | 14 | `2026-12-27 08:58` – `15:25` | **PENDING** *(confirm)* |
| **B — RegIntel** (`Product_2`) | 8 | `2026-12-27 08:58` – `2026-12-28 21:53` | **PENDING** *(confirm)* |
| **C — WorkFlowGuard** (`Product_3`) | 3 | `2026-12-27 09:07` – `2026-12-29 20:21` | **PENDING** *(confirm)* |
| **D — DataSentinel** (`Product_4`) | 2 | `2026-12-27 09:07` – `2026-12-30 12:21` | **PENDING** *(confirm)* |

## 5. Limitations
AI assistance does not replace domain review, production penetration testing, legal compliance advice, or candidate accountability for submitted engineering decisions.
