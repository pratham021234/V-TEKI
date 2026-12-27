# RiskRadar Limitations, Assumptions & Responsible-Use Boundaries

## What RiskRadar Does
- Prioritizes customer reviews using deterministic, explainable business rules (`R01`–`R06`) and an unsupervised Isolation Forest comparison ranking.
- Preserves strict point-in-time historical snapshots (`< as_of` UTC), traceable quarantine records, immutable note revisions, SHA-256 structured evidence, append-only human decisions, and system audit logs.

## What RiskRadar Explicitly Does NOT Do
- Does **not** declare any customer fraudulent or issue automated verdicts.
- Does **not** automatically block, freeze, or restrict accounts.
- Does **not** produce calibrated fraud probabilities (both 0–100 rule scores and 0–100 anomaly scores are prioritization/ranking indices).
- Does **not** integrate with live payment rails, streaming pipelines, or external identity providers.
- Does **not** claim regulatory compliance or certification.

## Known Technical & Data Limitations

| Area | Limitation | Impact on Interpretation |
| --- | --- | --- |
| Synthetic dataset | All `300` customers, `450` devices, `3,000` logins, `2,500` transactions, and `40` reviews are generated (`seed=42`). | Distributions reflect assessment scenarios, not real-world fraud prevalence. |
| Sparse post-period labels | Only `40` `reviewed_outcomes` exist (November 2026, strictly after Sep–Oct 2026 events). | Precision, recall, F1, or accuracy metrics would be misleading and are **not** claimed. |
| `legacy_blocked` flag | Unverified historical operational flag including legitimate users. | Strictly excluded from scoring (`0` pts); displayed only as historical context. |
| Shared devices | Legitimate household members may share a device fingerprint. | `shared_device_accounts` contributes `0` pts alone (`R06` requires another signal). |
| In-sample Isolation Forest | `isolation-forest-v1.0` was fitted and ranked on the same `288` active customers at `2026-10-31T23:59:59Z`. | Comparison metrics are **in-sample descriptive rankings**, not out-of-sample validation. |
| Heuristic comparison cutoff | `agreement_group` combines `anomaly_flag == True` (`15` flagged) with `anomaly_score >= 55.0` (`41` total). | `55.0` is an analyst-exploration heuristic; pure `predict == -1` gives `14/21/1/252`. |
| SLA clock | Elapsed calendar hours (UTC); no pause for `PENDING_INFORMATION` or reopens; no regional holiday calendar. | `completed_sla_compliance_pct` and `overall_sla_compliance_pct` are reported separately for clarity. |
| Evidence storage | Structured internal DB refs and external metadata (`external_content_verified: false`). | No arbitrary binary file uploads. |
| Clean-VM install & PNGs | Blank-OS VM PyPI install and automated PNG browser screenshots were blocked in this sandbox. | Documented transparently in `evidence/screenshots/README.md` (`RR-29`: `PARTIAL`). |
| Third-party warning | `starlette/testclient.py:40` emits `anyio.abc.BlockingPortal` `DeprecationWarning`. | Non-blocking third-party dependency warning. |
