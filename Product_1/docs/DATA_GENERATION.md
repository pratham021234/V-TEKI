# RiskRadar — Synthetic Data Generation

## Generator Script

```cmd
REM Initial generation (refuses to overwrite existing files by default)
python scripts\generate_data.py --seed 42

REM Explicit safe overwrite when regenerating
python scripts\generate_data.py --seed 42 --overwrite
```

- **Zero external API dependencies**: pure Python standard library (`random`, `csv`, `hashlib`, `json`, `datetime`).
- **Deterministic**: identical `--seed` produces byte-for-byte identical CSV files and SHA-256 checksums.
- **No real PII**: synthetic names (`Synthetic User NNN`), `@example.test` emails, synthetic `+62811...` numbers, and RFC-1918/RFC-5737 IP addresses only.
- **Safe overwrite policy**: CLI exits with code `1` if target CSVs already exist unless `--overwrite` is explicitly passed.

## Synthetic Customer Archetypes (300 Clean Customers)

| Archetype | Count | IDs | Purpose |
| --- | ---: | --- | --- |
| Critical / high-risk behavioral | 18 | `CUST-1001`..`CUST-1018` | Failed login spikes, rapid top-ups, new-device → failed login → high-value spend sequences, mid-October burst progression, 2 suspicious shared-device rings (6 accounts) |
| Moderate-risk behavioral | 30 | `CUST-1019`..`CUST-1048` | Single-rule / dual-rule clusters (failed logins, rapid top-ups, or rapid transactions) |
| Anomaly-only (IF-favored) | 10 | `CUST-1049`..`CUST-1058` | Unusual multi-device churn & near-threshold activity combinations designed to highlight Isolation Forest vs rule disagreement |
| Legitimate shared-device family pairs | 20 | `CUST-1059`..`CUST-1078` | 10 household pairs sharing a `device_fingerprint` with benign behavior (proves shared device alone ≠ fraud) |
| Legacy-blocked clean accounts | 15 | `CUST-1079`..`CUST-1093` | `legacy_blocked=true` with benign activity (proves legacy blocks ≠ confirmed fraud) |
| No-activity accounts | 8 | `CUST-1094`..`CUST-1101` | Newly created accounts with zero events (proves empty history is surfaced honestly as `no_activity`) |
| Missing-device accounts | 4 | `CUST-1102`..`CUST-1105` | No registered device record; blank `device_id` login events quarantined |
| Normal active customers | 195 | `CUST-1106`..`CUST-1300` | Routine Sep–Oct 2026 wallet logins, top-ups, purchases, transfers, and withdrawals |

## Dataset Manifest

`data/raw/dataset_manifest.json` is generated strictly from actual written outputs and records:
- `dataset_name`, `dataset_version` (`1.0.0`), `generator`, `seed`, `generated_at_utc`
- `event_period` (`2026-09-01T00:00:00Z` – `2026-10-31T23:59:59Z`) and `review_period` (`2026-11-01T00:00:00Z` – `2026-11-20T17:00:00Z`)
- Per-file `expected_record_count`, `actual_record_count`, `primary_key`, `date_range`, `columns`, `injected_issues`, and `sha256`
- Exact `injected_imperfections` counts and archetype counts

## Limitations

- Volumes and behavioral rates are illustrative synthetic assessment data, not observed production wallet telemetry.
- Only 40 post-period human-reviewed cases exist; they are unsuitable for claiming generalizable fraud precision/recall.
