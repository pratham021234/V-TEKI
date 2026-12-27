# RiskRadar — Isolation Forest Anomaly Detection Methodology

## Algorithm & Configuration (`isolation-forest-v1.0`)

- **Algorithm**: `sklearn.ensemble.IsolationForest`
- **Default hyperparameters**: `n_estimators=200`, `contamination=0.05`, `random_state=42`
- **Preprocessing**: `StandardScaler` (`standard-scaler-v1.0`), fit **strictly** on the training population at `training_cutoff` and bundled inside the versioned artifact
- **Training population**: Eligible active point-in-time `FeatureSnapshot` rows strictly at `training_cutoff` (excludes `no_activity` snapshots, future snapshots, and `reviewed_outcomes`)
- **Artifact storage**: Controlled directory `data/models/`, validated by SHA-256 checksum recorded in `anomaly_models` before loading (`joblib.load`). Arbitrary paths are rejected.

## Score Interpretation

1. **Raw decision score (`decision_function`)**: Lower/negative values indicate shorter average isolation path lengths (more unusual).
2. **Normalized anomaly score (`0–100`)**: Inverted decision score scaled against training reference bounds (`min_ref`, `max_ref`) and clipped to `[0, 100]`.
3. **Anomaly flag (`true/false`)**: Output of `model.predict(X) == -1` determined by `contamination`.
4. **Rank & percentile**: Deterministic descending sort on `anomaly_score` with `customer_id` ascending tie-breaker.

> **Anomaly score = relative statistical unusualness under the fitted model. It is NOT a probability of fraud.**

## Persistence & Versioning

- `anomaly_models` stores complete reproducible metadata (`model_version`, `feature_version`, `feature_set_version`, `preprocessing_version`, `training_cutoff`, `training_population_size`, `feature_names_json`, `contamination`, `n_estimators`, `random_state`, `artifact_filename`, `artifact_sha256`).
- Re-training with identical config reuses the existing model (`idempotent_reused: true`). `force_new_version=true` creates a new revision (`isolation-forest-v1.0+rev2`) without overwriting old models.
- `anomaly_results` stores immutable inference results keyed uniquely by `(model_id, customer_id, as_of)`.
