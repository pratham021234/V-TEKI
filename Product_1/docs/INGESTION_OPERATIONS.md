# RiskRadar — Ingestion Operations Guide

## CLI Commands (Windows CMD)

```cmd
REM Initialize schema & demo accounts (non-destructive)
python -m app.database.init_db

REM Run full ordered idempotent ingestion
python scripts\run_ingestion.py

REM Generate standalone read-only data quality report
python scripts\generate_data_quality_report.py
```

## API Endpoints (`/api/v1/ingestion`)

| Method | Path | Auth | Purpose |
| --- | --- | --- | --- |
| `POST` | `/api/v1/ingestion/run` | Admin | Run full (`dataset_name: null`) or single-dataset ingestion (`customers`, `devices`, `login_events`, `transactions`, `reviewed_outcomes`). Custom `source_dir` restricted inside `data/`. |
| `GET` | `/api/v1/ingestion/runs` | Analyst / Admin | List ingestion runs with `status`, `offset`, `limit` pagination. |
| `GET` | `/api/v1/ingestion/runs/{run_id}` | Analyst / Admin | Retrieve full run summary, per-dataset metrics, and error message. |
| `GET` | `/api/v1/ingestion/quarantine` | Admin | Paginated quarantine explorer filtered by `source_file`, `dataset`, `reason_code`, `run_id`, and payload `search`. |
| `GET` | `/api/v1/ingestion/quarantine/{record_id}` | Admin | Inspect single quarantined record (`404` if not found). |
| `GET` | `/api/v1/ingestion/quality` | Analyst / Admin | Live raw-dataset quality report paired with current persisted SQLite table counts. |
| `GET` | `/api/v1/ingestion/manifest` | Analyst / Admin | Return `data/raw/dataset_manifest.json`. |

## Re-Running Safely

- Running ingestion a second time against unchanged CSVs yields **`total_inserted: 0`**, **`quarantined_new: 0`**, and counts all valid repeats in `duplicates_skipped`.
- If a dataset fails due to missing columns or a missing CSV file, no domain rows are mutated and the run is marked `failed` with an actionable error message.
