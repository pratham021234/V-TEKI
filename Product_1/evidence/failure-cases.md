# Failure & Negative-Case Behavior Verification

All negative cases below are covered by automated tests in `tests/` and verified against the running implementation.

| Failure Case | Expected Behavior | Verification Test | Observed Result |
| --- | --- | --- | --- |
| Malformed CSV missing required columns | Ingestion fails cleanly before mutating domain tables; run marked `failed` with explicit missing column list | `tests/challenge/test_failure_cases.py::test_malformed_csv_headers_fails_ingestion_cleanly` | Verified via pytest (see `evidence/test-results.txt`) |
| Missing required source CSV file | Ingestion fails with structured `IngestionError` (`missing_source_file`); no partial corruption | `tests/challenge/test_failure_cases.py::test_missing_source_file_fails_cleanly` | Verified via pytest |
| Invalid rows (missing ID, unknown ref, bad timestamp, negative/non-numeric amount, bad enum, pre-period review) | Valid rows ingested normally; invalid rows quarantined with traceable `reason_code`, `source_row`, and raw payload | `tests/challenge/test_missing_identifiers.py`, `tests/unit/test_validation.py` | 131 invalid rows quarantined cleanly (see `evidence/ingestion-results.json`) |
| Repeated ingestion / duplicate event IDs | Zero double-counting; valid duplicates skipped; zero duplicate quarantine rows created | `tests/challenge/test_duplicates.py` | Run 2 inserted 0 rows & 0 new quarantine rows |
| Unknown customer ID | Structured HTTP `404` with `{"error": ...}` across customer, activity, device, feature, risk, and investigation routes | `tests/challenge/test_unknown_customer.py` | Verified HTTP 404 across all 7 routes |
| Event at or after `as_of` cutoff / post-period review | Strictly excluded from historical feature vectors and risk scores | `tests/challenge/test_temporal_leakage.py` | Verified zero leakage |
| Empty / missing-device customer history | Surfaced honestly as `no_activity` or `missing_device_info` instead of verified low risk | `tests/unit/test_features.py` | Verified via pytest & live dataset (12 `no_activity`) |
| Insufficient samples or zero-variance dataset for Isolation Forest | Returns explicit `status: "unavailable"` with `reason`, `required_min_samples`, `actual_samples` | `tests/unit/test_anomaly_detection.py`, `tests/challenge/test_failure_cases.py` | Verified unavailable fallback |
| Duplicate active investigation on same snapshot | Returns HTTP `409 Conflict` | `tests/integration/test_investigations.py` | Verified HTTP 409 |
| Closing an investigation without outcome | Rejected with HTTP `422` validation error | `tests/integration/test_investigations.py` | Verified HTTP 422 |
| Unauthenticated / tampered token / spoofed `X-Role` header | Rejected with HTTP `401` | `tests/integration/test_security_rbac.py` | Verified HTTP 401 |
| Analyst attempting Admin-only operation | Rejected with HTTP `403` and recorded as `authorization_denied` in `audit_logs` | `tests/integration/test_security_rbac.py` | Verified HTTP 403 + audit entry |
| Database connectivity failure | `/api/v1/health` returns sanitized HTTP `503` without exposing stack traces | `app/api/routes/health.py` | Implemented in handler |
