# Known Limitations & Responsible-Use Statement

RiskRadar explicitly discloses the following limitations to prevent overclaiming or unsafe operational reliance:

1. **Synthetic Data Only**: All 300 customer profiles, devices, login events, transactions, IP addresses, merchants, and reviewed outcomes are deterministically generated synthetic records (`seed=42`). They do not reflect real customer behavior or true fraud prevalence.
2. **Sparse, Post-Period Review Labels**: Only 40 human-reviewed outcomes exist (`reviewed_outcomes.csv`), and all occurred **after** the Sep–Oct 2026 event window (in November 2026). Because this sample is small, targeted, and non-representative, **conventional fraud precision, recall, F1, or accuracy metrics are NOT claimed**.
3. **`legacy_blocked` Is Not Ground Truth**: Historical block flags reflect unverified prior operational decisions and include legitimate customers. RiskRadar never uses `legacy_blocked` as a scoring feature or training label.
4. **Prioritization, Not Automated Adjudication**: Risk scores (0–100) are deterministic operational triage indices, and Isolation Forest scores (0–100) are relative unsupervised anomaly rankings. Neither is a fraud probability, and RiskRadar never automatically blocks or penalizes accounts. Human analyst review is always required.
5. **Anomaly ≠ Fraud**: Legitimate customers can behave unusually (travel, bulk gifting, new phones). High Isolation Forest scores warrant review, not accusation.
6. **Point-in-Time Snapshot Scope**: RiskRadar operates as a batch/on-demand investigation platform using SQLite, not a real-time payment streaming engine or distributed production system.
7. **Local Demo Authentication**: Seeded users with PBKDF2 hashes and HMAC tokens demonstrate backend RBAC enforcement for the assessment without introducing external identity infrastructure (SSO/OIDC).
