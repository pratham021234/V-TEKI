# RiskRadar — Data Quality Validation & Profiling

## Four-Way Record Classification

Every raw row evaluated by `app/services/validation_service.py` and `app/services/data_quality_service.py` is classified into one of four explicit buckets (no row is ever silently dropped):

1. **`valid_clean`** — Passed all schema, type, enum, timestamp, amount, currency, and referential-integrity checks without modification.
2. **`normalized`** — Valid after deterministic normalization (whitespace trimming, ID uppercasing, enum aliasing like `TOP-UP` → `top_up`, `Success` → `success`, or mixed valid timestamp conversion to canonical UTC `YYYY-MM-DDTHH:MM:SSZ`).
3. **`duplicates`** — Repeated primary/source identifier (`customer_id`, `device_id`, `event_id`, `transaction_id`, `review_id`); skipped idempotently so repeated runs never double-count.
4. **`rejected_quarantined`** — Failed business or integrity validation; persisted in `quarantine_records` with `source_file`, `source_row`, `reason_code`, `reason_description`, SHA-256 fingerprint, and raw payload.

## Transparent Quality Score Formula

Per-dataset and overall quality scores are computed deterministically (never hardcoded):

```text
quality_score = round(100.0 * (valid_clean + normalized) / total_received, 2)
```

Also reported alongside `quality_score`:
- `strict_clean_pct = round(100.0 * valid_clean / total_received, 2)`
- `duplicates`
- `missing_identifier_count`
- `invalid_timestamp_count`
- `invalid_relationship_count`
- Exact `rejection_reason_counts` breakdown

## Validation Rules Summary

| Rule | Rejection Reason Code |
| --- | --- |
| Missing required primary / customer / device ID | `MISSING_CUSTOMER_ID`, `MISSING_DEVICE_ID`, `MISSING_EVENT_ID`, `MISSING_TRANSACTION_ID`, `MISSING_REVIEW_ID`, `MISSING_DEVICE_FINGERPRINT` |
| Broken customer / device foreign key | `UNKNOWN_CUSTOMER_REFERENCE`, `UNKNOWN_DEVICE_REFERENCE` |
| Unparseable timestamp or `last_seen_at < first_seen_at` | `INVALID_TIMESTAMP`, `INVALID_TIME_RANGE` |
| Post-period review date violation (`<= 2026-10-31T23:59:59Z`) | `PRE_PERIOD_REVIEW_DATE` |
| Negative, zero, or non-numeric transaction amount | `NEGATIVE_OR_ZERO_AMOUNT`, `INVALID_AMOUNT` |
| Invalid 3-letter currency code | `INVALID_CURRENCY` |
| Unsupported enum values | `INVALID_ACCOUNT_STATUS`, `INVALID_LOGIN_STATUS`, `UNKNOWN_TRANSACTION_TYPE`, `INVALID_TRANSACTION_STATUS`, `INVALID_REVIEW_OUTCOME`, `INVALID_BOOLEAN` |

## Supported Mixed Valid Timestamp Formats

- Canonical ISO-8601 UTC: `2026-10-12T15:30:00Z`
- ISO-8601 with offset: `2026-10-12T22:30:00+07:00` → converted to UTC
- Day-first slash datetime/date: `12/10/2026 15:30:00`, `12/10/2026`
- Space-separated ISO datetime: `2026-10-12 15:30:00`
- Date-only ISO: `2026-10-12` → `2026-10-12T00:00:00Z`

## Generating the Structured Report

```cmd
python scripts\generate_data_quality_report.py
```

Outputs `evidence/data-quality-report.json` purely by reading `data/raw/` without mutating the SQLite database.
