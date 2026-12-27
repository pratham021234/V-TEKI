"""Unsupervised Isolation Forest anomaly ranking and comparison against deterministic rules."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import spearmanr
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.constants import ANOMALY_MODEL_VERSION, RISK_METHOD_VERSION
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.risk_snapshot import FeatureSnapshot, RiskSnapshot
from app.services.audit_service import record_audit
from app.services.normalization_service import normalize_timestamp_utc
from app.services.reason_registry import ANOMALY_FEATURE_COLUMNS
from app.services.risk_engine import score_batch


def _to_numeric_matrix(feature_rows: list[dict[str, Any]]) -> np.ndarray:
    matrix: list[list[float]] = []
    for feats in feature_rows:
        row: list[float] = []
        for col in ANOMALY_FEATURE_COLUMNS:
            val = feats.get(col, 0)
            row.append(1.0 if isinstance(val, bool) and val else (0.0 if isinstance(val, bool) else float(val)))
        matrix.append(row)
    return np.asarray(matrix, dtype=float)


def fit_and_score_isolation_forest(
    *,
    customer_ids: list[str],
    feature_rows: list[dict[str, Any]],
    min_samples: int = 20,
    random_state: int = 42,
) -> dict[str, Any]:
    """Fit IsolationForest strictly on supplied point-in-time feature rows.

    Returns an explicit unavailable status if prerequisites are unmet.
    """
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

    X_raw = _to_numeric_matrix(feature_rows)
    # Guard against zero-variance degenerate dataset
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

    model = IsolationForest(
        n_estimators=100,
        contamination="auto",
        random_state=random_state,
    )
    model.fit(X_scaled)
    # decision_function: lower/more negative = more anomalous
    raw_decision = model.decision_function(X_scaled)
    inverted = -raw_decision
    min_v, max_v = float(inverted.min()), float(inverted.max())
    if max_v - min_v > 1e-12:
        normalized = 100.0 * (inverted - min_v) / (max_v - min_v)
    else:
        normalized = np.zeros_like(inverted)

    scores: dict[str, float] = {}
    z_drivers: dict[str, list[dict[str, Any]]] = {}
    for idx, cid in enumerate(customer_ids):
        scores[cid] = round(float(normalized[idx]), 2)
        # Identify top 3 standardized feature deviations explaining why IF flagged/unflagged this customer
        devs = []
        for c_idx, col in enumerate(ANOMALY_FEATURE_COLUMNS):
            if stds[c_idx] > 1e-9:
                z = float(X_scaled[idx, c_idx])
                if abs(z) >= 0.8:
                    devs.append({"feature": col, "value": float(X_raw[idx, c_idx]), "z_score": round(z, 2)})
        devs.sort(key=lambda d: -abs(d["z_score"]))
        z_drivers[cid] = devs[:3]

    return {
        "status": "available",
        "model_version": ANOMALY_MODEL_VERSION,
        "parameters": {"n_estimators": 100, "contamination": "auto", "random_state": random_state},
        "features_used": ANOMALY_FEATURE_COLUMNS,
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
    """Compare deterministic rule baseline against Isolation Forest at `as_of`."""
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of)

    # Ensure rule & feature snapshots exist for this cutoff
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
        for f in db.execute(
            select(FeatureSnapshot).where(FeatureSnapshot.as_of == as_of_utc)
        ).scalars().all()
    }

    # Train Isolation Forest strictly on customers with prior activity (< as_of)
    active_ids: list[str] = []
    active_features: list[dict[str, Any]] = []
    all_risk_by_cust: dict[str, RiskSnapshot] = {}
    for rs in risk_snaps:
        all_risk_by_cust[rs.customer_id] = rs
        fs = f_map.get(rs.feature_snapshot_id)
        if fs is None:
            continue
        if rs.observation_status in {"no_activity"}:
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
        result = {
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
        return result

    anomaly_scores: dict[str, float] = iso_res["scores"]
    z_drivers: dict[str, list[dict[str, Any]]] = iso_res["z_drivers"]

    rows: list[dict[str, Any]] = []
    for cid in active_ids:
        rs = all_risk_by_cust[cid]
        rcodes = [r.reason_code for r in rs.reasons]
        anom = anomaly_scores[cid]
        group, interp = _explain_disagreement(rs.score, anom, rcodes, z_drivers.get(cid, []))
        rows.append(
            {
                "customer_id": cid,
                "rule_score": rs.score,
                "rule_category": rs.category,
                "anomaly_score": anom,
                "agreement_group": group,
                "interpretation": interp,
                "reason_codes": rcodes,
                "top_feature_drivers": z_drivers.get(cid, []),
            }
        )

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

    # Sort combined view by max signal so interesting disagreements surface near top
    df["max_signal"] = df[["rule_score", "anomaly_score"]].max(axis=1)
    ordered_rows = df.sort_values(["max_signal", "rule_score", "customer_id"], ascending=[False, False, True]).drop(columns=["max_signal"]).to_dict(orient="records")

    retrospective: dict[str, Any] | None = None
    if include_retrospective:
        reviews = db.execute(select(ReviewedOutcome)).scalars().all()
        by_cust_review = {r.customer_id: r for r in reviews}
        summary_rows = []
        for outcome_val in ["confirmed_fraud", "confirmed_legitimate", "inconclusive"]:
            matched = [r for r in rows if r["customer_id"] in by_cust_review and by_cust_review[r["customer_id"]].outcome == outcome_val]
            if matched:
                summary_rows.append(
                    {
                        "outcome": outcome_val,
                        "count": len(matched),
                        "avg_rule_score": round(float(np.mean([m["rule_score"] for m in matched])), 2),
                        "avg_anomaly_score": round(float(np.mean([m["anomaly_score"] for m in matched])), 2),
                    }
                )
        retrospective = {
            "total_reviewed_outcomes_matched": sum(s["count"] for s in summary_rows),
            "by_outcome": summary_rows,
            "limitation_warning": (
                "RETROSPECTIVE ONLY: Reviewed outcomes occurred strictly AFTER the event period "
                "and represent a small, sparse, non-representative sample (not suitable for claiming "
                "certified fraud precision, recall, or accuracy). They were NEVER used as model features."
            ),
        }

    result = {
        "status": "available",
        "as_of": as_of_utc,
        "training_cutoff": as_of_utc,
        "rule_method_version": RISK_METHOD_VERSION,
        "anomaly_model_version": ANOMALY_MODEL_VERSION,
        "unknown_customer_policy": "Customers with no prior activity (< as_of) are excluded from Isolation Forest fitting and clearly marked 'no_activity' rather than assigned an arbitrary anomaly rank.",
        "features_used": ANOMALY_FEATURE_COLUMNS,
        "parameters": iso_res["parameters"],
        "customers_compared": len(rows),
        "excluded_no_activity_customers": len(risk_snaps) - len(active_ids),
        "metrics": {
            "top_k": effective_k,
            "top_k_overlap_count": len(overlap_ids),
            "top_k_overlap_pct": round(100.0 * len(overlap_ids) / effective_k, 1) if effective_k else 0.0,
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

    record_audit(
        db,
        action="model_comparison_run",
        actor=actor,
        actor_role=actor_role,
        entity_type="model_comparison",
        entity_id=as_of_utc,
        details={
            "customers_compared": len(rows),
            "top_k_overlap_count": len(overlap_ids),
            "spearman_rank_correlation": spearman_corr,
        },
    )
    db.commit()
    return result
