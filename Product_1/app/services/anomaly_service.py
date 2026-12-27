"""Isolation Forest anomaly detection, model registry persistence, inference, and model comparison."""

from __future__ import annotations

import hashlib
import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import BASE_DIR, get_settings
from app.core.constants import ANOMALY_MODEL_VERSION, FEATURE_VERSION, RISK_METHOD_VERSION
from app.core.exceptions import ConflictError, NotFoundError, ValidationFailedError
from app.models.anomaly import AnomalyModel, AnomalyResult
from app.models.customer import Customer
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import FeatureSnapshot, RiskSnapshot
from app.services.audit_service import record_audit
from app.services.feature_service import generate_features_batch
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import BAND_ORDER
from app.services.risk_engine import score_batch


ISOLATION_FOREST_FEATURE_SET_VERSION = "if-features-v1.0"
PREPROCESSING_VERSION = "standard-scaler-v1.0"

# Explicit ordered numeric behavioral feature set (NO IDs, risk scores, bands, or reviewed_outcomes)
ISOLATION_FOREST_FEATURES: list[str] = [
    "failed_logins_24h",
    "failed_logins_7d",
    "new_devices_7d",
    "unique_devices_30d",
    "shared_device_accounts",
    "topups_1h",
    "topup_amount_24h",
    "high_value_transactions_24h",
    "rapid_transactions_10m",
    "event_count_total_prior",
]

MODEL_ARTIFACT_DIR = (BASE_DIR / "data" / "models").resolve()


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_as_of_or_raise(ts: str) -> str:
    try:
        return normalize_timestamp_utc(ts)
    except ValueError as exc:
        raise ValidationFailedError(f"Invalid timestamp '{ts}': {exc}", error_code="invalid_timestamp") from exc


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_artifact_path(filename: str) -> Path:
    """Guarantee serialized model artifacts reside strictly inside data/models/."""
    MODEL_ARTIFACT_DIR.mkdir(parents=True, exist_ok=True)
    if not filename or "/" in filename or "\\" in filename or ".." in filename or ":" in filename:
        raise ValidationFailedError("Invalid model artifact filename.", error_code="invalid_artifact_path")
    target = (MODEL_ARTIFACT_DIR / filename).resolve()
    if target.parent != MODEL_ARTIFACT_DIR:
        raise ValidationFailedError("Model artifact path escapes controlled directory.", error_code="invalid_artifact_path")
    return target


def _extract_feature_vector(features: dict[str, Any], feature_names: list[str]) -> list[float]:
    """Extract ordered numeric vector strictly; reject missing/invalid values rather than coercing to 0."""
    vec: list[float] = []
    for name in feature_names:
        if name not in features:
            raise ValidationFailedError(
                f"Missing required Isolation Forest feature '{name}'.",
                error_code="missing_anomaly_feature",
            )
        val = features[name]
        if val is None or isinstance(val, str):
            raise ValidationFailedError(
                f"Invalid non-numeric value for Isolation Forest feature '{name}': {val!r}.",
                error_code="invalid_anomaly_feature_value",
            )
        if isinstance(val, bool):
            vec.append(1.0 if val else 0.0)
        else:
            fval = float(val)
            if not np.isfinite(fval):
                raise ValidationFailedError(
                    f"Non-finite value for Isolation Forest feature '{name}'.",
                    error_code="invalid_anomaly_feature_value",
                )
            vec.append(fval)
    return vec


def _compute_descriptive_deviations(
    X_raw_row: np.ndarray,
    X_scaled_row: np.ndarray,
    feature_names: list[str],
    stds: np.ndarray,
) -> list[dict[str, Any]]:
    devs = []
    for idx, col in enumerate(feature_names):
        if stds[idx] > 1e-9:
            z = float(X_scaled_row[idx])
            if abs(z) >= 0.75:
                devs.append({"feature": col, "value": float(X_raw_row[idx]), "z_score": round(z, 2)})
    devs.sort(key=lambda d: -abs(d["z_score"]))
    return devs[:4]


def _normalize_scores(raw_decision: np.ndarray, min_ref: float, max_ref: float) -> np.ndarray:
    """Invert Isolation Forest decision_function (lower = more anomalous) onto [0, 100] relative scale."""
    inverted = -raw_decision
    if max_ref - min_ref <= 1e-12:
        return np.zeros_like(inverted)
    scaled = 100.0 * (inverted - min_ref) / (max_ref - min_ref)
    return np.clip(scaled, 0.0, 100.0)


def _next_model_version(db: Session, base_version: str = ANOMALY_MODEL_VERSION) -> str:
    existing = db.execute(select(AnomalyModel.model_version)).scalars().all()
    if base_version not in existing:
        return base_version
    max_rev = 1
    for v in existing:
        if v.startswith(f"{base_version}+rev"):
            try:
                max_rev = max(max_rev, int(v.split("+rev", 1)[1]))
            except ValueError:
                continue
    return f"{base_version}+rev{max_rev + 1}"


def _serialize_model(m: AnomalyModel) -> dict[str, Any]:
    return {
        "model_id": m.id,
        "model_version": m.model_version,
        "feature_version": m.feature_version,
        "feature_set_version": m.feature_set_version,
        "preprocessing_version": m.preprocessing_version,
        "training_cutoff": m.training_cutoff,
        "training_population_size": m.training_population_size,
        "feature_names": json.loads(m.feature_names_json),
        "contamination": m.contamination,
        "n_estimators": m.n_estimators,
        "random_state": m.random_state,
        "score_min_ref": m.score_min_ref,
        "score_max_ref": m.score_max_ref,
        "artifact_filename": m.artifact_filename,
        "artifact_sha256": m.artifact_sha256,
        "status": m.status,
        "trained_by": m.trained_by,
        "trained_at": m.trained_at,
        "disclaimer": (
            "Anomaly score = relative statistical unusualness under the fitted model. "
            "It is NOT a probability of fraud."
        ),
    }


def _load_validated_artifact(model_rec: AnomalyModel) -> dict[str, Any]:
    path = _safe_artifact_path(model_rec.artifact_filename)
    if not path.exists():
        raise NotFoundError(
            f"Serialized artifact for model '{model_rec.model_version}' is missing.",
            error_code="model_artifact_missing",
        )
    actual_sha = _sha256_file(path)
    if actual_sha != model_rec.artifact_sha256:
        raise ConflictError(
            f"Checksum mismatch for model artifact '{model_rec.model_version}'.",
            error_code="model_artifact_corrupt",
        )
    return joblib.load(path)


def _get_model_record(db: Session, model_version: str | None = None) -> AnomalyModel:
    if model_version:
        rec = db.execute(select(AnomalyModel).where(AnomalyModel.model_version == model_version)).scalar_one_or_none()
        if rec is None:
            raise NotFoundError(f"Anomaly model version '{model_version}' was not found.", error_code="model_not_found")
        return rec
    rec = db.execute(select(AnomalyModel).order_by(AnomalyModel.id.desc()).limit(1)).scalar_one_or_none()
    if rec is None:
        raise NotFoundError(
            "No trained Isolation Forest model exists yet. Train a model via POST /api/v1/anomaly/train.",
            error_code="model_not_found",
        )
    return rec


def train_anomaly_model(
    db: Session,
    *,
    training_cutoff: str,
    feature_version: str | None = None,
    contamination: float = 0.05,
    n_estimators: int = 200,
    random_state: int = 42,
    force_new_version: bool = False,
    actor: str = "system",
    actor_role: str = "admin",
) -> dict[str, Any]:
    """Train and persist one reusable IsolationForest model strictly on snapshots at training_cutoff."""
    settings = get_settings()
    cutoff_utc = _parse_as_of_or_raise(training_cutoff)
    f_ver = feature_version or settings.feature_version
    t0 = time.perf_counter()

    # Check if an existing active model already matches this exact cutoff/config when not forcing new version
    if not force_new_version:
        existing = db.execute(
            select(AnomalyModel)
            .where(
                AnomalyModel.training_cutoff == cutoff_utc,
                AnomalyModel.feature_version == f_ver,
                AnomalyModel.feature_set_version == ISOLATION_FOREST_FEATURE_SET_VERSION,
                AnomalyModel.preprocessing_version == PREPROCESSING_VERSION,
                AnomalyModel.contamination == contamination,
                AnomalyModel.n_estimators == n_estimators,
                AnomalyModel.random_state == random_state,
                AnomalyModel.status == "active",
            )
            .order_by(AnomalyModel.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if existing is not None:
            out = _serialize_model(existing)
            out["idempotent_reused"] = True
            out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 2)
            return out

    # Ensure feature snapshots exist for cutoff without querying future events or reviewed_outcomes
    snaps = db.execute(
        select(FeatureSnapshot)
        .where(
            FeatureSnapshot.as_of == cutoff_utc,
            FeatureSnapshot.feature_version == f_ver,
        )
        .order_by(FeatureSnapshot.customer_id.asc())
    ).scalars().all()
    if not snaps:
        generate_features_batch(db, as_of=cutoff_utc, feature_version=f_ver, commit=True)
        snaps = db.execute(
            select(FeatureSnapshot)
            .where(
                FeatureSnapshot.as_of == cutoff_utc,
                FeatureSnapshot.feature_version == f_ver,
            )
            .order_by(FeatureSnapshot.customer_id.asc())
        ).scalars().all()

    eligible_vectors: list[list[float]] = []
    excluded_unassessed = 0
    for s in snaps:
        if s.observation_status == "no_activity":
            excluded_unassessed += 1
            continue
        feats = json.loads(s.features_json)
        eligible_vectors.append(_extract_feature_vector(feats, ISOLATION_FOREST_FEATURES))

    n_samples = len(eligible_vectors)
    if n_samples < settings.anomaly_min_samples:
        raise ValidationFailedError(
            f"Insufficient eligible feature snapshots ({n_samples}) at {cutoff_utc}; "
            f"at least {settings.anomaly_min_samples} are required to train Isolation Forest.",
            error_code="insufficient_training_data",
            details={"required_min_samples": settings.anomaly_min_samples, "actual_samples": n_samples},
        )

    X_raw = np.asarray(eligible_vectors, dtype=float)
    stds = X_raw.std(axis=0)
    if np.all(stds == 0):
        raise ValidationFailedError(
            "All eligible training feature vectors have zero variance; cannot fit Isolation Forest.",
            error_code="zero_variance_training_data",
        )

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)

    model = IsolationForest(
        n_estimators=n_estimators,
        contamination=contamination,
        random_state=random_state,
    )
    model.fit(X_scaled)
    train_decision = model.decision_function(X_scaled)
    inverted = -train_decision
    min_ref = float(inverted.min())
    max_ref = float(inverted.max())

    version_tag = _next_model_version(db, ANOMALY_MODEL_VERSION)
    safe_fname = f"{version_tag.replace('+', '_')}.joblib"
    artifact_path = _safe_artifact_path(safe_fname)
    bundle = {
        "model": model,
        "scaler": scaler,
        "feature_names": ISOLATION_FOREST_FEATURES,
        "stds": stds,
        "min_ref": min_ref,
        "max_ref": max_ref,
        "training_cutoff": cutoff_utc,
        "feature_version": f_ver,
        "model_version": version_tag,
    }
    if artifact_path.exists():
        raise ConflictError(
            f"Artifact file '{safe_fname}' already exists in the controlled model directory; refusing to overwrite.",
            error_code="model_artifact_exists",
        )
    existed_before = False
    joblib.dump(bundle, artifact_path)
    artifact_sha = _sha256_file(artifact_path)

    rec = AnomalyModel(
        model_version=version_tag,
        feature_version=f_ver,
        feature_set_version=ISOLATION_FOREST_FEATURE_SET_VERSION,
        preprocessing_version=PREPROCESSING_VERSION,
        training_cutoff=cutoff_utc,
        training_population_size=n_samples,
        feature_names_json=json.dumps(ISOLATION_FOREST_FEATURES),
        contamination=contamination,
        n_estimators=n_estimators,
        random_state=random_state,
        score_min_ref=min_ref,
        score_max_ref=max_ref,
        artifact_filename=safe_fname,
        artifact_sha256=artifact_sha,
        status="active",
        trained_by=actor,
        trained_at=_utc_now(),
    )
    try:
        db.add(rec)
        db.flush()
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        record_audit(
            db,
            action="anomaly_model_trained",
            actor=actor,
            actor_role=actor_role,
            entity_type="anomaly_model",
            entity_id=rec.model_version,
            details={
                "training_cutoff": cutoff_utc,
                "feature_version": f_ver,
                "training_population_size": n_samples,
                "excluded_unassessed": excluded_unassessed,
                "contamination": contamination,
                "n_estimators": n_estimators,
                "random_state": random_state,
                "elapsed_ms": elapsed_ms,
            },
        )
        db.commit()
        db.refresh(rec)
    except Exception:
        db.rollback()
        if not existed_before and artifact_path.exists():
            try:
                artifact_path.unlink()
            except OSError:
                pass
        raise

    out = _serialize_model(rec)
    out["excluded_unassessed"] = excluded_unassessed
    out["idempotent_reused"] = False
    out["elapsed_ms"] = elapsed_ms
    return out


def list_anomaly_models(db: Session) -> list[dict[str, Any]]:
    rows = db.execute(select(AnomalyModel).order_by(AnomalyModel.id.desc())).scalars().all()
    return [_serialize_model(m) for m in rows]


def _serialize_result(r: AnomalyResult) -> dict[str, Any]:
    return {
        "result_id": r.id,
        "model_id": r.model_id,
        "model_version": r.model_version,
        "feature_version": r.feature_version,
        "customer_id": r.customer_id,
        "feature_snapshot_id": r.feature_snapshot_id,
        "training_cutoff": r.training_cutoff,
        "as_of": r.as_of,
        "raw_decision_score": round(r.raw_decision_score, 6),
        "anomaly_score": round(r.anomaly_score, 2),
        "anomaly_flag": bool(r.anomaly_flag),
        "anomaly_rank": r.anomaly_rank,
        "percentile": round(r.percentile, 2),
        "feature_deviations": json.loads(r.feature_deviations_json) if r.feature_deviations_json else [],
        "created_at": r.created_at,
        "disclaimer": (
            "Anomaly score = relative statistical unusualness under the fitted model (0-100). "
            "It is NOT a probability of fraud."
        ),
    }


def score_batch_anomaly(
    db: Session,
    *,
    as_of: str,
    model_version: str | None = None,
    customer_ids: list[str] | None = None,
    actor: str = "system",
    actor_role: str = "admin",
) -> dict[str, Any]:
    """Run batch inference using one validated persisted model artifact (zero N+1 SELECTs)."""
    cutoff_utc = _parse_as_of_or_raise(as_of)
    t0 = time.perf_counter()

    model_rec = _get_model_record(db, model_version)
    bundle = _load_validated_artifact(model_rec)
    feature_names: list[str] = bundle["feature_names"]

    stmt = select(FeatureSnapshot).where(
        FeatureSnapshot.as_of == cutoff_utc,
        FeatureSnapshot.feature_version == model_rec.feature_version,
    )
    if customer_ids:
        stmt = stmt.where(FeatureSnapshot.customer_id.in_(set(customer_ids)))
    snaps = db.execute(stmt.order_by(FeatureSnapshot.customer_id.asc())).scalars().all()
    if not snaps:
        raise ValidationFailedError(
            f"No compatible feature snapshots found for as_of={cutoff_utc} and feature_version={model_rec.feature_version}.",
            error_code="missing_compatible_feature_snapshots",
        )

    existing_map = {
        r.customer_id: r
        for r in db.execute(
            select(AnomalyResult).where(
                AnomalyResult.model_id == model_rec.id,
                AnomalyResult.as_of == cutoff_utc,
            )
        ).scalars().all()
    }

    eligible_snaps: list[FeatureSnapshot] = []
    vectors: list[list[float]] = []
    excluded_unassessed = 0
    for s in snaps:
        if s.observation_status == "no_activity":
            excluded_unassessed += 1
            continue
        eligible_snaps.append(s)
        vectors.append(_extract_feature_vector(json.loads(s.features_json), feature_names))

    if not eligible_snaps:
        raise ValidationFailedError("No assessed/active feature snapshots available for inference.", error_code="no_eligible_snapshots")

    X_raw = np.asarray(vectors, dtype=float)
    X_scaled = bundle["scaler"].transform(X_raw)
    raw_dec = bundle["model"].decision_function(X_scaled)
    flags = bundle["model"].predict(X_scaled) == -1
    norm_scores = _normalize_scores(raw_dec, bundle["min_ref"], bundle["max_ref"])

    # Deterministic ranking: higher anomaly_score first, customer_id ASC tie-breaker
    order = sorted(range(len(eligible_snaps)), key=lambda i: (-round(float(norm_scores[i]), 6), eligible_snaps[i].customer_id))
    rank_by_idx = {orig_i: rank + 1 for rank, orig_i in enumerate(order)}
    n_total = len(eligible_snaps)

    now = _utc_now()
    newly_scored = 0
    reused = 0
    flagged_count = 0
    for idx, s in enumerate(eligible_snaps):
        existing = existing_map.get(s.customer_id)
        if existing is not None:
            reused += 1
            if existing.anomaly_flag:
                flagged_count += 1
            continue
        rank = rank_by_idx[idx]
        pct = round(100.0 * (n_total - rank + 1) / n_total, 2)
        devs = _compute_descriptive_deviations(X_raw[idx], X_scaled[idx], feature_names, bundle["stds"])
        is_flag = bool(flags[idx])
        if is_flag:
            flagged_count += 1
        db.add(
            AnomalyResult(
                model_id=model_rec.id,
                model_version=model_rec.model_version,
                feature_version=model_rec.feature_version,
                customer_id=s.customer_id,
                feature_snapshot_id=s.id,
                training_cutoff=model_rec.training_cutoff,
                as_of=cutoff_utc,
                raw_decision_score=float(raw_dec[idx]),
                anomaly_score=round(float(norm_scores[idx]), 2),
                anomaly_flag=is_flag,
                anomaly_rank=rank,
                percentile=pct,
                feature_deviations_json=json.dumps(devs),
                created_at=now,
            )
        )
        newly_scored += 1

    db.flush()
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    summary = {
        "model_version": model_rec.model_version,
        "feature_version": model_rec.feature_version,
        "training_cutoff": model_rec.training_cutoff,
        "as_of": cutoff_utc,
        "customers_scored": n_total,
        "excluded_unassessed": excluded_unassessed,
        "newly_scored": newly_scored,
        "idempotent_reused": reused,
        "flagged_anomalies": flagged_count,
        "elapsed_ms": elapsed_ms,
    }
    record_audit(
        db,
        action="anomaly_batch_scored",
        actor=actor,
        actor_role=actor_role,
        entity_type="anomaly_batch",
        entity_id=f"{model_rec.model_version}@{cutoff_utc}",
        details=summary,
    )
    db.commit()
    return summary


def score_customer_anomaly(
    db: Session,
    *,
    customer_id: str,
    as_of: str,
    model_version: str | None = None,
    actor: str = "system",
    actor_role: str = "admin",
) -> dict[str, Any]:
    """Infer anomaly score for a single customer using persisted model artifact (no retraining)."""
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")
    cutoff_utc = _parse_as_of_or_raise(as_of)
    model_rec = _get_model_record(db, model_version)

    # Return existing persisted inference idempotently if present
    existing = db.execute(
        select(AnomalyResult).where(
            AnomalyResult.model_id == model_rec.id,
            AnomalyResult.customer_id == customer_id,
            AnomalyResult.as_of == cutoff_utc,
        )
    ).scalar_one_or_none()
    if existing is not None:
        out = _serialize_result(existing)
        out["idempotent_reused"] = True
        return out

    bundle = _load_validated_artifact(model_rec)
    feature_names: list[str] = bundle["feature_names"]
    fs = db.execute(
        select(FeatureSnapshot).where(
            FeatureSnapshot.customer_id == customer_id,
            FeatureSnapshot.as_of == cutoff_utc,
            FeatureSnapshot.feature_version == model_rec.feature_version,
        )
    ).scalar_one_or_none()
    if fs is None:
        raise ValidationFailedError(
            f"No compatible feature snapshot for '{customer_id}' at {cutoff_utc} ({model_rec.feature_version}).",
            error_code="incompatible_feature_snapshot",
        )
    if fs.observation_status == "no_activity":
        raise ValidationFailedError(
            f"Customer '{customer_id}' has no_activity prior to {cutoff_utc}; excluded from Isolation Forest inference.",
            error_code="unassessed_customer",
        )

    X_raw = np.asarray([_extract_feature_vector(json.loads(fs.features_json), feature_names)], dtype=float)
    X_scaled = bundle["scaler"].transform(X_raw)
    raw_dec = float(bundle["model"].decision_function(X_scaled)[0])
    is_flag = bool(bundle["model"].predict(X_scaled)[0] == -1)
    score = round(float(_normalize_scores(np.asarray([raw_dec]), bundle["min_ref"], bundle["max_ref"])[0]), 2)
    devs = _compute_descriptive_deviations(X_raw[0], X_scaled[0], feature_names, bundle["stds"])

    # Compute empirical rank & percentile relative to existing cohort (as_of first, else training_cutoff)
    peers = db.execute(
        select(AnomalyResult.customer_id, AnomalyResult.anomaly_score).where(
            AnomalyResult.model_id == model_rec.id,
            AnomalyResult.as_of == cutoff_utc,
            AnomalyResult.customer_id != customer_id,
        )
    ).all()
    if not peers:
        peers = db.execute(
            select(AnomalyResult.customer_id, AnomalyResult.anomaly_score).where(
                AnomalyResult.model_id == model_rec.id,
                AnomalyResult.as_of == model_rec.training_cutoff,
                AnomalyResult.customer_id != customer_id,
            )
        ).all()
    n_total = len(peers) + 1
    rank = 1 + sum(
        1 for peer_cid, peer_score in peers if peer_score > score or (peer_score == score and peer_cid < customer_id)
    )
    percentile = round(100.0 * (n_total - rank + 1) / n_total, 2)

    rec = AnomalyResult(
        model_id=model_rec.id,
        model_version=model_rec.model_version,
        feature_version=model_rec.feature_version,
        customer_id=customer_id,
        feature_snapshot_id=fs.id,
        training_cutoff=model_rec.training_cutoff,
        as_of=cutoff_utc,
        raw_decision_score=raw_dec,
        anomaly_score=score,
        anomaly_flag=is_flag,
        anomaly_rank=rank,
        percentile=percentile,
        feature_deviations_json=json.dumps(devs),
        created_at=_utc_now(),
    )
    db.add(rec)
    db.flush()
    record_audit(
        db,
        action="anomaly_customer_scored",
        actor=actor,
        actor_role=actor_role,
        entity_type="anomaly_result",
        entity_id=str(rec.id),
        details={"customer_id": customer_id, "model_version": model_rec.model_version, "anomaly_score": score},
    )
    db.commit()
    db.refresh(rec)
    out = _serialize_result(rec)
    out["idempotent_reused"] = False
    return out


def get_anomaly_explanation(
    db: Session,
    customer_id: str,
    *,
    as_of: str | None = None,
    model_version: str | None = None,
) -> dict[str, Any]:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")
    stmt = select(AnomalyResult).where(AnomalyResult.customer_id == customer_id)
    if as_of:
        stmt = stmt.where(AnomalyResult.as_of == _parse_as_of_or_raise(as_of))
    if model_version:
        stmt = stmt.where(AnomalyResult.model_version == model_version)
    rec = db.execute(stmt.order_by(AnomalyResult.as_of.desc(), AnomalyResult.id.desc()).limit(1)).scalar_one_or_none()
    if rec is None:
        raise NotFoundError(
            f"No anomaly inference found for '{customer_id}'.",
            error_code="anomaly_result_not_found",
        )
    model_rec = db.get(AnomalyModel, rec.model_id)
    fs = db.get(FeatureSnapshot, rec.feature_snapshot_id)
    return {
        **_serialize_result(rec),
        "feature_snapshot": json.loads(fs.features_json) if fs else {},
        "model_metadata": _serialize_model(model_rec) if model_rec else {},
        "limitations": [
            "Feature deviations are descriptive z-score context, not causal proof of why the tree ensemble isolated this point.",
            "Anomaly score reflects statistical unusualness relative to the training population, NOT fraud probability.",
        ],
    }


def get_anomaly_queue(
    db: Session,
    *,
    as_of: str | None = None,
    model_version: str | None = None,
    anomaly_flag: bool | None = None,
    min_score: float = 0.0,
    search: str | None = None,
    offset: int = 0,
    limit: int = 50,
) -> dict[str, Any]:
    model_rec = _get_model_record(db, model_version)
    stmt = select(AnomalyResult).where(AnomalyResult.model_id == model_rec.id)
    if as_of:
        stmt = stmt.where(AnomalyResult.as_of == _parse_as_of_or_raise(as_of))
    else:
        latest_as_of = db.execute(
            select(AnomalyResult.as_of)
            .where(AnomalyResult.model_id == model_rec.id)
            .order_by(AnomalyResult.as_of.desc())
            .limit(1)
        ).scalar_one_or_none()
        if latest_as_of:
            stmt = stmt.where(AnomalyResult.as_of == latest_as_of)

    if anomaly_flag is not None:
        stmt = stmt.where(AnomalyResult.anomaly_flag == anomaly_flag)
    if min_score > 0:
        stmt = stmt.where(AnomalyResult.anomaly_score >= min_score)
    if search:
        stmt = stmt.where(AnomalyResult.customer_id.ilike(f"%{search.strip()}%"))

    rows = db.execute(
        stmt.order_by(AnomalyResult.anomaly_score.desc(), AnomalyResult.customer_id.asc())
    ).scalars().all()
    page = rows[offset : offset + limit]
    return {
        "model_version": model_rec.model_version,
        "total": len(rows),
        "offset": offset,
        "limit": limit,
        "items": [_serialize_result(r) for r in page],
    }


def get_anomaly_history(
    db: Session,
    customer_id: str,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[int, list[dict[str, Any]]]:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")
    rows = db.execute(
        select(AnomalyResult)
        .where(AnomalyResult.customer_id == customer_id)
        .order_by(AnomalyResult.as_of.desc(), AnomalyResult.id.desc())
    ).scalars().all()
    return len(rows), [_serialize_result(r) for r in rows[offset : offset + limit]]


def compare_persisted_models(
    db: Session,
    *,
    as_of: str,
    model_version: str | None = None,
    rule_method_version: str | None = None,
    top_k: int = 20,
    include_retrospective: bool = False,
    actor: str = "system",
    actor_role: str = "analyst",
) -> dict[str, Any]:
    """Compare persisted Prompt 05 rule scores vs persisted Prompt 06 Isolation Forest results."""
    cutoff_utc = _parse_as_of_or_raise(as_of)
    model_rec = _get_model_record(db, model_version)

    # Read-only: do NOT silently mutate DB or trigger Admin-only batch scoring on comparison read
    anom_rows = db.execute(
        select(AnomalyResult).where(
            AnomalyResult.model_id == model_rec.id,
            AnomalyResult.as_of == cutoff_utc,
        )
    ).scalars().all()
    if not anom_rows:
        raise ValidationFailedError(
            f"No persisted anomaly results exist for model '{model_rec.model_version}' at as_of={cutoff_utc}. "
            "Run POST /api/v1/anomaly/score/batch as Admin first.",
            error_code="missing_anomaly_results",
        )

    # Resolve a single consistent rule_method_version so versions are never mixed across customers
    resolved_rule_ver = rule_method_version
    if not resolved_rule_ver:
        resolved_rule_ver = db.execute(
            select(RiskSnapshot.method_version)
            .where(RiskSnapshot.as_of == cutoff_utc)
            .order_by(RiskSnapshot.id.desc())
            .limit(1)
        ).scalar_one_or_none()
        if not resolved_rule_ver:
            raise ValidationFailedError(
                f"No persisted rule risk snapshots exist for as_of={cutoff_utc}.",
                error_code="missing_risk_snapshots",
            )

    risk_raw = db.execute(
        select(RiskSnapshot)
        .where(
            RiskSnapshot.as_of == cutoff_utc,
            RiskSnapshot.method_version == resolved_rule_ver,
        )
        .order_by(RiskSnapshot.id.asc())
    ).scalars().all()
    if not risk_raw:
        raise ValidationFailedError(
            f"No persisted rule risk snapshots exist for as_of={cutoff_utc} and method_version={resolved_rule_ver}.",
            error_code="missing_risk_snapshots",
        )
    risk_by_cust: dict[str, RiskSnapshot] = {}
    for rs in risk_raw:
        risk_by_cust[rs.customer_id] = rs

    # Strict same-population alignment
    anom_by_cust = {a.customer_id: a for a in anom_rows}
    common_ids = sorted(set(risk_by_cust.keys()) & set(anom_by_cust.keys()))
    if len(common_ids) < 2:
        raise ValidationFailedError(
            "Insufficient overlapping customers between rules and anomaly results for comparison.",
            error_code="insufficient_comparison_population",
        )

    rows = []
    for cid in common_ids:
        rs = risk_by_cust[cid]
        ar = anom_by_cust[cid]
        rcodes = [r.reason_code for r in rs.reasons]
        devs = json.loads(ar.feature_deviations_json) if ar.feature_deviations_json else []
        rule_flag = rs.score >= 30.0
        anom_flag = bool(ar.anomaly_flag) or ar.anomaly_score >= 55.0
        if rule_flag and anom_flag:
            group = "agreement"
            interp = f"Both approaches prioritize this customer: rules ({', '.join(rcodes) or 'elevated'}) and statistical unusualness."
        elif rule_flag and not anom_flag:
            group = "rule_only"
            interp = f"Rule-high / anomaly-normal: triggered ({', '.join(rcodes)}) while overall feature profile is less isolated."
        elif not rule_flag and anom_flag:
            drv = ", ".join(f"{d['feature']} (z={d['z_score']:+.1f})" for d in devs[:2]) or "multi-feature spread"
            group = "anomaly_only"
            interp = f"Rule-low / anomaly-high: descriptive feature deviations ({drv}) without crossing rule thresholds."
        else:
            group = "neither"
            interp = "Neither approach prioritizes this customer at the current cutoff."

        rows.append({
            "customer_id": cid,
            "rule_score": int(rs.score),
            "rule_band": rs.category,
            "rule_method_version": rs.method_version,
            "reason_codes": rcodes,
            "anomaly_score": round(ar.anomaly_score, 2),
            "anomaly_flag": bool(ar.anomaly_flag),
            "anomaly_rank": ar.anomaly_rank,
            "percentile": round(ar.percentile, 2),
            "raw_decision_score": round(ar.raw_decision_score, 6),
            "feature_deviations": devs,
            "agreement_group": group,
            "interpretation": interp,
        })

    df = pd.DataFrame(rows)
    effective_k = min(top_k, len(df))
    top_rules = set(
        df.assign(_bo=df["rule_band"].map(BAND_ORDER))
        .sort_values(["_bo", "rule_score", "customer_id"], ascending=[True, False, True])
        .head(effective_k)["customer_id"]
    )
    top_anom = set(
        df.sort_values(["anomaly_score", "customer_id"], ascending=[False, True])
        .head(effective_k)["customer_id"]
    )
    inter = sorted(top_rules & top_anom)
    union = sorted(top_rules | top_anom)
    # Prompt 06 explicit definition: intersection / union * 100
    overlap_pct = round(100.0 * len(inter) / len(union), 2) if union else 0.0

    corr_raw, p_val = spearmanr(df["rule_score"], df["anomaly_score"])
    spearman_corr = None if np.isnan(corr_raw) else round(float(corr_raw), 4)
    spearman_p = None if np.isnan(p_val) else round(float(p_val), 6)

    grp_counts = df["agreement_group"].value_counts().to_dict()
    retrospective = None
    if include_retrospective:
        reviews = db.execute(select(ReviewedOutcome)).scalars().all()
        by_cust_rev = {r.customer_id: r for r in reviews}
        by_outcome = []
        for out_val in ["confirmed_fraud", "confirmed_legitimate", "inconclusive"]:
            matched = [r for r in rows if r["customer_id"] in by_cust_rev and by_cust_rev[r["customer_id"]].outcome == out_val]
            if matched:
                by_outcome.append({
                    "outcome": out_val,
                    "count": len(matched),
                    "avg_rule_score": round(float(np.mean([m["rule_score"] for m in matched])), 2),
                    "avg_anomaly_score": round(float(np.mean([m["anomaly_score"] for m in matched])), 2),
                })
        retrospective = {
            "total_reviewed_outcomes_matched": sum(b["count"] for b in by_outcome),
            "by_outcome": by_outcome,
            "limitation_warning": (
                "RETROSPECTIVE ONLY: Reviewed outcomes occurred strictly after the event period "
                "and were NEVER used to train Isolation Forest or calibrate rules."
            ),
        }

    result = {
        "status": "available",
        "as_of": cutoff_utc,
        "generated_at": _utc_now(),
        "model_metadata": _serialize_model(model_rec),
        "rule_method_version": rows[0]["rule_method_version"],
        "eligible_customers": len(rows),
        "metrics": {
            "top_k": effective_k,
            "rule_top_k_count": len(top_rules),
            "anomaly_top_k_count": len(top_anom),
            "intersection_count": len(inter),
            "union_count": len(union),
            "overlap_percentage": overlap_pct,
            "overlap_formula": "intersection_count / union_count * 100",
            "spearman_rank_correlation": spearman_corr,
            "spearman_p_value": spearman_p,
        },
        "top_k_rule_customers": sorted(top_rules),
        "top_k_anomaly_customers": sorted(top_anom),
        "intersection_customers": inter,
        "rule_only_top_k": sorted(top_rules - top_anom),
        "anomaly_only_top_k": sorted(top_anom - top_rules),
        "agreement_distribution": {
            "agreement": int(grp_counts.get("agreement", 0)),
            "rule_only": int(grp_counts.get("rule_only", 0)),
            "anomaly_only": int(grp_counts.get("anomaly_only", 0)),
            "neither": int(grp_counts.get("neither", 0)),
        },
        "comparisons": sorted(rows, key=lambda r: (-max(r["rule_score"], r["anomaly_score"]), r["customer_id"])),
        "retrospective_analysis": retrospective,
        "guidance": (
            "Isolation Forest identifies statistically unusual behavior relative to its training population. "
            "It does not estimate fraud probability or establish wrongdoing. "
            "Neither approach automatically overrides the other."
        ),
    }
    record_audit(
        db,
        action="model_comparison_run",
        actor=actor,
        actor_role=actor_role,
        entity_type="model_comparison",
        entity_id=f"{model_rec.model_version}@{cutoff_utc}",
        details={
            "eligible_customers": len(rows),
            "intersection_count": len(inter),
            "overlap_percentage": overlap_pct,
            "spearman_rank_correlation": spearman_corr,
        },
    )
    db.commit()
    return result


# ---------------------------------------------------------------------------
# Backwards-compatible functions preserved for existing /api/v1/risk/compare
# ---------------------------------------------------------------------------
def fit_and_score_isolation_forest(
    *,
    customer_ids: list[str],
    feature_rows: list[dict[str, Any]],
    min_samples: int = 20,
    random_state: int = 42,
    n_estimators: int = 200,
    contamination: float | str = 0.05,
) -> dict[str, Any]:
    """In-memory deterministic IsolationForest helper (backwards-compatible)."""
    n_samples = len(customer_ids)
    if n_samples < min_samples:
        return {
            "status": "unavailable",
            "model_version": ANOMALY_MODEL_VERSION,
            "reason": (
                f"Insufficient active point-in-time feature vectors ({n_samples}) "
                f"to fit Isolation Forest reliably; at least {min_samples} are required."
            ),
            "required_min_samples": min_samples,
            "actual_samples": n_samples,
            "scores": {},
            "z_drivers": {},
        }

    cols = ISOLATION_FOREST_FEATURES
    matrix = []
    for feats in feature_rows:
        row = []
        for col in cols:
            val = feats.get(col, 0)
            row.append(1.0 if isinstance(val, bool) and val else (0.0 if isinstance(val, bool) else float(val)))
        matrix.append(row)
    X_raw = np.asarray(matrix, dtype=float)
    stds = X_raw.std(axis=0)
    if np.all(stds == 0):
        return {
            "status": "unavailable",
            "model_version": ANOMALY_MODEL_VERSION,
            "reason": "All feature vectors are identical (zero variance); anomaly ranking cannot differentiate customers.",
            "required_min_samples": min_samples,
            "actual_samples": n_samples,
            "scores": {},
            "z_drivers": {},
        }

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_raw)
    model = IsolationForest(n_estimators=n_estimators, contamination=contamination, random_state=random_state)
    model.fit(X_scaled)
    raw_decision = model.decision_function(X_scaled)
    inverted = -raw_decision
    norm = _normalize_scores(raw_decision, float(inverted.min()), float(inverted.max()))

    scores = {cid: round(float(norm[i]), 2) for i, cid in enumerate(customer_ids)}
    z_drivers = {
        cid: _compute_descriptive_deviations(X_raw[i], X_scaled[i], cols, stds)
        for i, cid in enumerate(customer_ids)
    }
    return {
        "status": "available",
        "model_version": ANOMALY_MODEL_VERSION,
        "parameters": {"n_estimators": n_estimators, "contamination": contamination, "random_state": random_state},
        "features_used": cols,
        "training_samples": n_samples,
        "scores": scores,
        "z_drivers": z_drivers,
    }


def _explain_disagreement(
    rule_score: float,
    anomaly_score: float,
    reason_codes: list[str],
    z_drivers: list[dict[str, Any]],
) -> tuple[str, str]:
    rule_flag = rule_score >= 30.0
    anom_flag = anomaly_score >= 55.0
    driver_txt = (
        ", ".join(f"{d['feature']} (z={d['z_score']:+.1f})" for d in z_drivers[:2])
        if z_drivers
        else "no strong feature outliers"
    )
    if rule_flag and anom_flag:
        return "both_flagged", f"Both methods agree: rules triggered ({', '.join(reason_codes) or 'elevated'}) and feature profile is unusual ({driver_txt})."
    if not rule_flag and anom_flag:
        return "anomaly_only", f"Unusual feature combination ({driver_txt}) without crossing hard rule thresholds."
    if rule_flag and not anom_flag:
        return "rules_only", f"Explicit rule(s) triggered ({', '.join(reason_codes)}), but multi-feature profile is less isolated globally."
    return "neither", "Low relative priority across both rule thresholds and global anomaly profile."


def compare_rules_and_anomaly(
    db: Session,
    *,
    as_of: str,
    top_k: int = 20,
    include_retrospective: bool = False,
    actor: str = "system",
    actor_role: str = "analyst",
) -> dict[str, Any]:
    """Legacy comparison endpoint preserved cleanly for /api/v1/risk/compare."""
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of)
    risk_snaps = db.execute(
        select(RiskSnapshot)
        .where(RiskSnapshot.as_of == as_of_utc, RiskSnapshot.method_version == RISK_METHOD_VERSION)
        .order_by(RiskSnapshot.customer_id)
    ).scalars().all()
    if not risk_snaps:
        score_batch(db, as_of=as_of_utc, actor=actor, actor_role=actor_role)
        risk_snaps = db.execute(
            select(RiskSnapshot)
            .where(RiskSnapshot.as_of == as_of_utc, RiskSnapshot.method_version == RISK_METHOD_VERSION)
            .order_by(RiskSnapshot.customer_id)
        ).scalars().all()

    f_map = {
        f.id: f
        for f in db.execute(select(FeatureSnapshot).where(FeatureSnapshot.as_of == as_of_utc)).scalars().all()
    }
    active_ids, active_features = [], []
    all_risk_by_cust: dict[str, RiskSnapshot] = {}
    for rs in risk_snaps:
        all_risk_by_cust[rs.customer_id] = rs
        fs = f_map.get(rs.feature_snapshot_id)
        if fs is None or rs.observation_status == "no_activity":
            continue
        active_ids.append(rs.customer_id)
        active_features.append(json.loads(fs.features_json))

    iso_res = fit_and_score_isolation_forest(
        customer_ids=active_ids,
        feature_rows=active_features,
        min_samples=settings.anomaly_min_samples,
        random_state=settings.random_seed,
    )
    if iso_res["status"] != "available":
        return {
            "status": "unavailable",
            "as_of": as_of_utc,
            "rule_method_version": RISK_METHOD_VERSION,
            "anomaly_model_version": ANOMALY_MODEL_VERSION,
            "reason": iso_res["reason"],
            "required_min_samples": iso_res["required_min_samples"],
            "actual_samples": iso_res["actual_samples"],
            "training_cutoff": as_of_utc,
            "disclaimer": "Isolation Forest comparison could not be computed due to unmet prerequisites.",
        }

    rows = []
    for cid in active_ids:
        rs = all_risk_by_cust[cid]
        rcodes = [r.reason_code for r in rs.reasons]
        anom = iso_res["scores"][cid]
        group, interp = _explain_disagreement(rs.score, anom, rcodes, iso_res["z_drivers"].get(cid, []))
        rows.append({
            "customer_id": cid,
            "rule_score": rs.score,
            "rule_category": rs.category,
            "anomaly_score": anom,
            "agreement_group": group,
            "interpretation": interp,
            "reason_codes": rcodes,
            "top_feature_drivers": iso_res["z_drivers"].get(cid, []),
        })

    df = pd.DataFrame(rows)
    effective_k = min(top_k, len(df))
    top_rules = set(df.sort_values(["rule_score", "customer_id"], ascending=[False, True]).head(effective_k)["customer_id"])
    top_anom = set(df.sort_values(["anomaly_score", "customer_id"], ascending=[False, True]).head(effective_k)["customer_id"])
    overlap_ids = sorted(top_rules & top_anom)
    union_len = len(top_rules | top_anom)
    corr_raw, p_val = spearmanr(df["rule_score"], df["anomaly_score"])
    spearman_corr = 0.0 if np.isnan(corr_raw) else round(float(corr_raw), 4)
    spearman_p = 1.0 if np.isnan(p_val) else round(float(p_val), 6)
    group_counts = df["agreement_group"].value_counts().to_dict()
    cat_dist = df["rule_category"].value_counts().to_dict()

    retrospective = None
    if include_retrospective:
        reviews = db.execute(select(ReviewedOutcome)).scalars().all()
        by_cust_review = {r.customer_id: r for r in reviews}
        summary_rows = []
        for outcome_val in ["confirmed_fraud", "confirmed_legitimate", "inconclusive"]:
            matched = [r for r in rows if r["customer_id"] in by_cust_review and by_cust_review[r["customer_id"]].outcome == outcome_val]
            if matched:
                summary_rows.append({
                    "outcome": outcome_val,
                    "count": len(matched),
                    "avg_rule_score": round(float(np.mean([m["rule_score"] for m in matched])), 2),
                    "avg_anomaly_score": round(float(np.mean([m["anomaly_score"] for m in matched])), 2),
                })
        retrospective = {
            "total_reviewed_outcomes_matched": sum(s["count"] for s in summary_rows),
            "by_outcome": summary_rows,
            "limitation_warning": (
                "RETROSPECTIVE ONLY: Reviewed outcomes occurred strictly AFTER the event period "
                "and were NEVER used as model features."
            ),
        }

    df["max_signal"] = df[["rule_score", "anomaly_score"]].max(axis=1)
    ordered_rows = df.sort_values(["max_signal", "rule_score", "customer_id"], ascending=[False, False, True]).drop(columns=["max_signal"]).to_dict(orient="records")
    return {
        "status": "available",
        "as_of": as_of_utc,
        "training_cutoff": as_of_utc,
        "rule_method_version": RISK_METHOD_VERSION,
        "anomaly_model_version": ANOMALY_MODEL_VERSION,
        "unknown_customer_policy": "Customers with no prior activity (< as_of) are excluded from fitting.",
        "features_used": ISOLATION_FOREST_FEATURES,
        "parameters": iso_res["parameters"],
        "customers_compared": len(rows),
        "excluded_no_activity_customers": len(risk_snaps) - len(active_ids),
        "metrics": {
            "top_k": effective_k,
            "top_k_overlap_count": len(overlap_ids),
            "top_k_overlap_pct": round(100.0 * len(overlap_ids) / union_len, 2) if union_len else 0.0,
            "top_k_jaccard": round(len(overlap_ids) / union_len, 4) if union_len else 0.0,
            "spearman_rank_correlation": spearman_corr,
            "spearman_p_value": spearman_p,
        },
        "top_k_overlap_customers": overlap_ids,
        "rules_only_top_k": sorted(top_rules - top_anom),
        "anomaly_only_top_k": sorted(top_anom - top_rules),
        "agreement_distribution": {
            "both_flagged": int(group_counts.get("both_flagged", 0)),
            "rules_only": int(group_counts.get("rules_only", 0)),
            "anomaly_only": int(group_counts.get("anomaly_only", 0)),
            "neither": int(group_counts.get("neither", 0)),
        },
        "rule_category_distribution": {k: int(v) for k, v in cat_dist.items()},
        "comparisons": ordered_rows,
        "retrospective_analysis": retrospective,
        "disclaimer": (
            "Anomaly scores are relative unsupervised rankings (0-100), NOT fraud probabilities. "
            "Unusual legitimate customers can receive high anomaly scores."
        ),
    }
