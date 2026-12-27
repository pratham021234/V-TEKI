# RiskRadar — Risk Reason Dictionary (`R01`–`R06`)

Authoritative reference mirroring `app/services/reason_registry.py` (`GET /api/v1/risk/registry`).

| Rule ID | Code | Title | Points | Severity | Neutral Explanation | Verify Next |
| --- | --- | --- | ---: | --- | --- | --- |
| `R01` | `FAILED_LOGIN_SPIKE` | Repeated failed logins (24h) | +20 | high | Repeated failed login activity detected within the 24-hour window preceding the cutoff. | Verify IP addresses, device novelty, and whether the customer triggered a password reset or support ticket. |
| `R02` | `RAPID_TOPUPS` | Rapid top-up activity (1h) | +15 | medium | Top-up frequency exceeded the configured threshold within the preceding 1-hour window. | Confirm funding instrument ownership and check for corresponding rapid cash-out or merchant spend. |
| `R03` | `SUSPICIOUS_DEVICE_SEQUENCE` | New device + failed logins + high-value activity | +25 | critical | A newly observed device was followed by failed login activity and high-value spending before the cutoff. | Inspect device fingerprint and emulator flag; confirm whether the customer recently changed devices or authorized the high-value transaction. |
| `R04` | `HIGH_TOPUP_AMOUNT` | Elevated 24h top-up volume | +15 | medium | Cumulative successful top-up amount in the preceding 24 hours met or exceeded the static synthetic baseline threshold. | Compare cumulative 24h funding against the customer's historical monthly spending pattern. |
| `R05` | `RAPID_TRANSACTIONS` | Rapid transaction burst (10m) | +15 | high | Multiple rapid transactions were observed within a 10-minute rolling window during the preceding 24 hours. | Review merchant diversity, transaction spacing, and device consistency across the 10-minute burst. |
| `R06` | `SHARED_DEVICE_WITH_SIGNALS` | Shared device co-occurring with other risk signals | +10 | medium | Shared-device evidence is present alongside at least one other qualifying risk signal. Shared device usage alone contributes zero points. | Distinguish legitimate household sharing from multi-account rings by inspecting peer account histories and contact overlap. |
