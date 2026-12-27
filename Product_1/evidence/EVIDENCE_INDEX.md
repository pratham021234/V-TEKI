# RiskRadar Evidence Index

All files below were generated from actual code execution (no fabricated metrics or screenshots).

## Core Submission & Verification Evidence
| File | What It Demonstrates |
| --- | --- |
| `evidence/test-results.txt` | Complete UTF-8 pytest output (`140 passed, 0 failed, 0 skipped, 1 warning`, `521.18s`) |
| `evidence/execution-report.md` | Consolidated execution report covering data, ingestion, risk, anomaly, case E2E, tests, persistence, and limitations |
| `evidence/final-environment-report.json` | Isolated clean-directory E2E Workflows A–G, seed determinism, artifact SHA-256, and restart persistence |
| `evidence/live-health-check.json` | Live `GET /api/v1/health` response captured from `http://127.0.0.1:8000` |
| `evidence/persistence-check.txt` | Database restart persistence verification |
| `evidence/failure-cases.md` | Negative-case handling (malformed CSV, unknown customer, insufficient samples, invalid close, duplicate case) |
| `evidence/screenshots/README.md` | Exact browser/pipe blockers for PNG capture (`RR-29`: `PARTIAL`) and 9 local capture filenames |

## Data Engineering, Features & Temporal Correctness
| File | What It Demonstrates |
| --- | --- |
| `evidence/data-quality-report.json` | Transparent dataset-level quality scoring (`6,506` raw, `96.68%` overall) |
| `evidence/ingestion-results.json` | Initial full ingestion counts (`6,290` inserted, `146` normalized, `85` dupes, `131` quarantined) |
| `evidence/ingestion-idempotency.json` | Repeat ingestion proof (`ING-002`: `0` new inserts, `0` new quarantine) |
| `evidence/quarantine-summary.json` | Quarantined row counts by dataset and reason code |
| `evidence/feature-generation.json`, `feature-sample.json`, `feature-performance.json` | 12-feature batch generation (`846.9 ms` compute, `167.19 ms` reuse) and sample vectors |
| `evidence/temporal-leakage-check.json` | Strict `< as_of` boundary & reviewed-outcome exclusion proof |

## Risk Scoring (`R01`–`R06`) & Isolation Forest (`isolation-forest-v1.0`)
| File | What It Demonstrates |
| --- | --- |
| `evidence/risk-queue.json`, `risk-queue-summary.json`, `risk-explanation.json`, `risk-score-samples.json` | Ranked queue and event-level explanations |
| `evidence/risk-scoring-summary.json`, `risk-rule-validation.json`, `risk-performance.json` | Band distribution, rule threshold checks, batch query metrics |
| `evidence/risk-api-rbac-verification.json`, `risk-scoring-acceptance-audit.json`, `risk-temporal-challenge-detailed.json`, `risk-test-coverage-matrix.json` | Prompt 05.1 acceptance audit & DB-backed temporal proof |
| `evidence/anomaly-training-summary.json`, `anomaly-model-metadata.json`, `anomaly-score-samples.json`, `anomaly-ranking-summary.json`, `anomaly-performance.json` | Persisted model metadata, SHA-256, rankings, `3 SELECT`s batch inference |
| `evidence/model-comparison.json`, `model-comparison-summary.json`, `model-disagreement-analysis.json` | Top-20 overlap (`15/25 = 60.0%`), Spearman `0.6093`, disagreement groups |
| `evidence/anomaly-temporal-check.json` | Label-flip invariance + DB-backed future-event challenge (`CUST-1079`) |

## Case Management (Prompt 07) & Executive Analytics (Prompt 08)
| File | What It Demonstrates |
| --- | --- |
| `evidence/case-creation-summary.json`, `case-lifecycle-summary.json`, `case-assignment-summary.json`, `case-evidence-summary.json`, `case-decision-summary.json`, `case-sla-summary.json`, `case-rbac-audit-summary.json`, `case-performance-summary.json` | Isolated-DB case E2E lifecycle, SHA-256 evidence, revisions, SLA, `14` audit actions, `4 SELECT`s list query |
| `evidence/prompt08/executive-overview.json`, `risk-distribution.json`, `risk-reasons.json`, `investigation-analytics.json`, `sla-analytics.json`, `methodology-registry.json`, `prompt08-performance-summary.json`, `dashboard-interaction-results.json`, `test-results.txt` | Executive KPIs, dual SLA (`completed=100.0%`, `overall=50.0%`), `25 SELECT`s overview, 9-page live `AppTest` |
