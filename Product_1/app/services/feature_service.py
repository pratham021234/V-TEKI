"""Point-in-time feature engineering engine strictly enforcing event_timestamp < as_of."""

from __future__ import annotations

import json
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.core.constants import FEATURE_VERSION
from app.core.exceptions import NotFoundError
from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.risk_snapshot import FeatureSnapshot
from app.models.transaction import Transaction
from app.services.feature_registry import HIGH_VALUE_THRESHOLD_VERSION
from app.services.normalization_service import normalize_timestamp_utc, parse_utc_datetime


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value.quantize(Decimal("0.01"))
    return Decimal(str(value)).quantize(Decimal("0.01"))


def _max_rolling_10m_count(timestamps: list[datetime]) -> tuple[int, list[int]]:
    """Return (max count inside any 10-minute window, indices forming that window)."""
    if not timestamps:
        return 0, []
    ordered = sorted(enumerate(timestamps), key=lambda x: x[1])
    best_count = 0
    best_indices: list[int] = []
    left = 0
    for right in range(len(ordered)):
        while ordered[right][1] - ordered[left][1] > timedelta(minutes=10):
            left += 1
        window_len = right - left + 1
        if window_len > best_count:
            best_count = window_len
            best_indices = [ordered[i][0] for i in range(left, right + 1)]
    return best_count, best_indices


def compute_customer_features_from_data(
    *,
    customer_id: str,
    as_of_utc: str,
    devices: list[Device],
    all_devices_by_fp: dict[str, list[Device]],
    logins: list[LoginEvent],
    transactions: list[Transaction],
    high_value_tx_threshold: float,
    feature_version: str = FEATURE_VERSION,
) -> dict[str, Any]:
    """Pure point-in-time feature computation helper (strictly enforces event_timestamp < as_of).

    Interval semantics: [as_of - window, as_of) — lower boundary inclusive, upper strictly exclusive.
    Monetary arithmetic uses Decimal to avoid floating-point drift.
    Never accepts or reads reviewed_outcomes.
    """
    as_of_dt = parse_utc_datetime(as_of_utc)
    w_1h = as_of_dt - timedelta(hours=1)
    w_24h = as_of_dt - timedelta(hours=24)
    w_7d = as_of_dt - timedelta(days=7)
    w_30d = as_of_dt - timedelta(days=30)
    hv_threshold = _to_decimal(high_value_tx_threshold)

    # Deduplicate defensively by primary key AND strictly exclude events at or after as_of
    seen_login_ids: set[str] = set()
    prior_logins: list[tuple[LoginEvent, datetime]] = []
    for ev in logins:
        if ev.event_id in seen_login_ids:
            continue
        ev_dt = parse_utc_datetime(ev.event_timestamp)
        if ev_dt < as_of_dt:
            seen_login_ids.add(ev.event_id)
            prior_logins.append((ev, ev_dt))

    seen_tx_ids: set[str] = set()
    prior_txns: list[tuple[Transaction, datetime]] = []
    for tx in transactions:
        if tx.transaction_id in seen_tx_ids:
            continue
        tx_dt = parse_utc_datetime(tx.transaction_timestamp)
        if tx_dt < as_of_dt:
            seen_tx_ids.add(tx.transaction_id)
            prior_txns.append((tx, tx_dt))

    # Only devices first observed strictly before as_of
    prior_devices: list[tuple[Device, datetime]] = []
    for dev in devices:
        fs_dt = parse_utc_datetime(dev.first_seen_at)
        if fs_dt < as_of_dt:
            prior_devices.append((dev, fs_dt))

    # 1 & 2. Failed logins 24h / 7d
    failed_24h = [ev for ev, dt in prior_logins if ev.login_status == "failed" and dt >= w_24h]
    failed_7d = [ev for ev, dt in prior_logins if ev.login_status == "failed" and dt >= w_7d]

    # 3. New devices in 7d
    new_devices_7d_list = [dev for dev, fs_dt in prior_devices if fs_dt >= w_7d]

    # 4. Unique devices in 30d (from events strictly < as_of)
    devices_30d: set[str] = set()
    for ev, dt in prior_logins:
        if dt >= w_30d and ev.device_id:
            devices_30d.add(ev.device_id)
    for tx, dt in prior_txns:
        if dt >= w_30d and tx.device_id:
            devices_30d.add(tx.device_id)

    # 5. Shared device accounts strictly < as_of (via device_fingerprint; distinct customers only)
    shared_accounts: set[str] = set()
    shared_device_ids: list[str] = []
    for dev, _ in prior_devices:
        peers = all_devices_by_fp.get(dev.device_fingerprint, [])
        peer_customers = {
            p.customer_id
            for p in peers
            if p.customer_id != customer_id and parse_utc_datetime(p.first_seen_at) < as_of_dt
        }
        if peer_customers:
            shared_accounts.update(peer_customers)
            shared_device_ids.append(dev.device_id)

    # 6 & 7. SUCCESSFUL top-ups 1h count and 24h total amount (Decimal-safe)
    topups_1h_list = [
        tx for tx, dt in prior_txns
        if tx.transaction_type == "top_up" and tx.status == "successful" and dt >= w_1h
    ]
    topups_24h_list = [
        tx for tx, dt in prior_txns
        if tx.transaction_type == "top_up" and tx.status == "successful" and dt >= w_24h
    ]
    topup_amount_24h_dec = sum((_to_decimal(tx.amount) for tx in topups_24h_list), Decimal("0.00"))
    topup_amount_24h = float(topup_amount_24h_dec.quantize(Decimal("0.01")))

    # 8. High-value transactions 24h (static customer-independent threshold, Decimal comparison)
    high_value_24h_list = [
        tx for tx, dt in prior_txns if _to_decimal(tx.amount) >= hv_threshold and dt >= w_24h
    ]

    # 9. Rapid transactions within any 10-minute rolling window in preceding 24h
    tx_24h_pairs = [(tx, dt) for tx, dt in prior_txns if dt >= w_24h]
    rapid_10m_count, rapid_indices = _max_rolling_10m_count([dt for _, dt in tx_24h_pairs])
    rapid_tx_ids = [tx_24h_pairs[i][0].transaction_id for i in rapid_indices]

    # 10. Failed login preceding a SUCCESSFUL purchase/transfer/withdrawal within 2h (in last 7d, all < as_of)
    spend_7d = [
        (tx, dt)
        for tx, dt in prior_txns
        if dt >= w_7d
        and tx.status == "successful"
        and tx.transaction_type in {"wallet_purchase", "transfer", "withdrawal"}
    ]
    failed_7d_pairs = [(ev, dt) for ev, dt in prior_logins if ev.login_status == "failed" and dt >= w_7d]
    seq_fl_purchase_evidence: list[str] = []
    failed_login_to_purchase = False
    for tx, tx_dt in spend_7d:
        matched_fails = [
            ev.event_id
            for ev, ev_dt in failed_7d_pairs
            if timedelta(0) < (tx_dt - ev_dt) <= timedelta(hours=2)
        ]
        if matched_fails:
            failed_login_to_purchase = True
            seq_fl_purchase_evidence.extend(matched_fails[:3])
            seq_fl_purchase_evidence.append(tx.transaction_id)

    # 11. New device (7d) followed by failed login(s) and high-value successful spend transaction (7d, all < as_of)
    high_value_7d_pairs = [
        (tx, dt)
        for tx, dt in spend_7d
        if _to_decimal(tx.amount) >= hv_threshold
    ]
    new_dev_seq = False
    new_dev_seq_evidence: dict[str, list[str]] = {"device_ids": [], "login_event_ids": [], "transaction_ids": []}
    if new_devices_7d_list and failed_7d_pairs and high_value_7d_pairs:
        for dev in new_devices_7d_list:
            dev_fs = parse_utc_datetime(dev.first_seen_at)
            fails_after_dev = [(ev, dt) for ev, dt in failed_7d_pairs if dt >= dev_fs]
            if not fails_after_dev:
                continue
            earliest_fail_dt = min(dt for _, dt in fails_after_dev)
            hv_after_fail = [(tx, dt) for tx, dt in high_value_7d_pairs if dt >= earliest_fail_dt]
            if hv_after_fail:
                new_dev_seq = True
                new_dev_seq_evidence["device_ids"].append(dev.device_id)
                new_dev_seq_evidence["login_event_ids"].extend([ev.event_id for ev, _ in fails_after_dev[:6]])
                new_dev_seq_evidence["transaction_ids"].extend([tx.transaction_id for tx, _ in hv_after_fail[:5]])
                break

    # 12. Total prior events & explicit observation-history classification
    total_prior_events = len(prior_logins) + len(prior_txns)
    missing_flags: list[str] = []
    if not prior_devices:
        missing_flags.append("missing_device_info")
    if total_prior_events == 0:
        missing_flags.append("no_prior_events")

    if not prior_devices and total_prior_events == 0:
        observation_status = "no_activity"
    elif not prior_devices:
        observation_status = "missing_device_info"
    elif total_prior_events == 0:
        observation_status = "no_activity"
    elif total_prior_events < 3:
        observation_status = "limited_history"
    else:
        observation_status = "sufficient"

    features: dict[str, Any] = {
        "failed_logins_24h": len(failed_24h),
        "failed_logins_7d": len(failed_7d),
        "new_devices_7d": len(new_devices_7d_list),
        "unique_devices_30d": len(devices_30d),
        "shared_device_accounts": len(shared_accounts),
        "topups_1h": len(topups_1h_list),
        "topup_amount_24h": topup_amount_24h,
        "high_value_transactions_24h": len(high_value_24h_list),
        "rapid_transactions_10m": rapid_10m_count,
        "failed_login_to_purchase": failed_login_to_purchase,
        "new_device_failed_login_high_value_seq": new_dev_seq,
        "event_count_total_prior": total_prior_events,
    }

    evidence: dict[str, Any] = {
        "calculation_version": feature_version,
        "high_value_threshold_version": HIGH_VALUE_THRESHOLD_VERSION,
        "high_value_tx_threshold_idr": float(hv_threshold),
        "windows": {
            "1h_start": w_1h.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "24h_start": w_24h.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "7d_start": w_7d.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "30d_start": w_30d.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "as_of_exclusive": as_of_utc,
        },
        "failed_logins_24h_ids": [ev.event_id for ev in failed_24h],
        "failed_logins_7d_ids": [ev.event_id for ev in failed_7d],
        "new_device_ids_7d": [d.device_id for d in new_devices_7d_list],
        "unique_device_ids_30d": sorted(devices_30d),
        "shared_device_ids": sorted(set(shared_device_ids)),
        "shared_account_ids": sorted(shared_accounts),
        "topups_1h_ids": [tx.transaction_id for tx in topups_1h_list],
        "topups_24h_ids": [tx.transaction_id for tx in topups_24h_list],
        "topup_amount_24h_decimal": f"{topup_amount_24h_dec:.2f}",
        "high_value_24h_ids": [tx.transaction_id for tx in high_value_24h_list],
        "rapid_10m_tx_ids": rapid_tx_ids,
        "failed_login_to_purchase_ids": list(dict.fromkeys(seq_fl_purchase_evidence)),
        "suspicious_device_sequence": new_dev_seq_evidence,
    }

    return {
        "customer_id": customer_id,
        "as_of": as_of_utc,
        "feature_version": feature_version,
        "features": features,
        "observation_status": observation_status,
        "missing_data_flags": missing_flags,
        "evidence": evidence,
    }


def _load_domain_cache(
    db: Session, as_of_utc: str
) -> tuple[
    dict[str, list[Device]],
    dict[str, list[Device]],
    dict[str, list[LoginEvent]],
    dict[str, list[Transaction]],
]:
    """Load only records strictly before as_of into per-customer lookups (no reviewed_outcomes)."""
    devices = db.execute(select(Device).where(Device.first_seen_at < as_of_utc)).scalars().all()
    logins = db.execute(select(LoginEvent).where(LoginEvent.event_timestamp < as_of_utc)).scalars().all()
    txns = db.execute(select(Transaction).where(Transaction.transaction_timestamp < as_of_utc)).scalars().all()

    devices_by_cust: dict[str, list[Device]] = defaultdict(list)
    devices_by_fp: dict[str, list[Device]] = defaultdict(list)
    for d in devices:
        devices_by_cust[d.customer_id].append(d)
        devices_by_fp[d.device_fingerprint].append(d)

    logins_by_cust: dict[str, list[LoginEvent]] = defaultdict(list)
    for ev in logins:
        logins_by_cust[ev.customer_id].append(ev)

    txns_by_cust: dict[str, list[Transaction]] = defaultdict(list)
    for tx in txns:
        txns_by_cust[tx.customer_id].append(tx)

    return devices_by_cust, devices_by_fp, logins_by_cust, txns_by_cust


def generate_and_persist_features(
    db: Session,
    *,
    customer_id: str,
    as_of: str | None = None,
    feature_version: str | None = None,
    force_recompute: bool = False,
    commit: bool = True,
) -> tuple[FeatureSnapshot, dict[str, Any]]:
    """Generate point-in-time features for one customer with explicit snapshot idempotency.

    Existing snapshots for (customer_id, as_of, feature_version) are NOT silently overwritten
    unless force_recompute=True; repeated calls return the persisted immutable snapshot.
    """
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of) if as_of else _utc_now()
    f_ver = feature_version or settings.feature_version

    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")

    existing = db.execute(
        select(FeatureSnapshot).where(
            FeatureSnapshot.customer_id == customer_id,
            FeatureSnapshot.as_of == as_of_utc,
            FeatureSnapshot.feature_version == f_ver,
        )
    ).scalar_one_or_none()

    if existing is not None and not force_recompute:
        return existing, {
            "customer_id": existing.customer_id,
            "as_of": existing.as_of,
            "feature_version": existing.feature_version,
            "features": json.loads(existing.features_json),
            "observation_status": existing.observation_status,
            "missing_data_flags": json.loads(existing.missing_data_flags_json),
            "evidence": json.loads(existing.evidence_json),
            "idempotent_reused": True,
        }

    devices = db.execute(
        select(Device).where(Device.customer_id == customer_id, Device.first_seen_at < as_of_utc)
    ).scalars().all()
    fps = {d.device_fingerprint for d in devices}
    all_devices_by_fp: dict[str, list[Device]] = defaultdict(list)
    if fps:
        peers = db.execute(
            select(Device).where(Device.device_fingerprint.in_(fps), Device.first_seen_at < as_of_utc)
        ).scalars().all()
        for p in peers:
            all_devices_by_fp[p.device_fingerprint].append(p)

    logins = db.execute(
        select(LoginEvent).where(LoginEvent.customer_id == customer_id, LoginEvent.event_timestamp < as_of_utc)
    ).scalars().all()
    txns = db.execute(
        select(Transaction).where(Transaction.customer_id == customer_id, Transaction.transaction_timestamp < as_of_utc)
    ).scalars().all()

    payload = compute_customer_features_from_data(
        customer_id=customer_id,
        as_of_utc=as_of_utc,
        devices=list(devices),
        all_devices_by_fp=all_devices_by_fp,
        logins=list(logins),
        transactions=list(txns),
        high_value_tx_threshold=settings.high_value_tx_threshold,
        feature_version=f_ver,
    )
    payload["idempotent_reused"] = False

    now = _utc_now()
    if existing is None:
        snap = FeatureSnapshot(
            customer_id=customer_id,
            as_of=as_of_utc,
            feature_version=f_ver,
            features_json=json.dumps(payload["features"]),
            observation_status=payload["observation_status"],
            missing_data_flags_json=json.dumps(payload["missing_data_flags"]),
            evidence_json=json.dumps(payload["evidence"]),
            computed_at=now,
        )
        db.add(snap)
        db.flush()
    else:
        snap = existing
        snap.features_json = json.dumps(payload["features"])
        snap.observation_status = payload["observation_status"]
        snap.missing_data_flags_json = json.dumps(payload["missing_data_flags"])
        snap.evidence_json = json.dumps(payload["evidence"])
        snap.computed_at = now
        db.flush()

    if commit:
        db.commit()
        db.refresh(snap)
    return snap, payload


def generate_features_batch(
    db: Session,
    *,
    as_of: str | None = None,
    customer_ids: list[str] | None = None,
    feature_version: str | None = None,
    force_recompute: bool = False,
    commit: bool = True,
) -> list[tuple[FeatureSnapshot, dict[str, Any]]]:
    """Generate and persist point-in-time features efficiently in a single cache pass (no N+1)."""
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of) if as_of else _utc_now()
    f_ver = feature_version or settings.feature_version

    if customer_ids:
        customers = db.execute(select(Customer).where(Customer.customer_id.in_(customer_ids)).order_by(Customer.customer_id)).scalars().all()
    else:
        customers = db.execute(select(Customer).order_by(Customer.customer_id)).scalars().all()

    devices_by_cust, devices_by_fp, logins_by_cust, txns_by_cust = _load_domain_cache(db, as_of_utc)
    existing_map = {
        s.customer_id: s
        for s in db.execute(
            select(FeatureSnapshot).where(
                FeatureSnapshot.as_of == as_of_utc,
                FeatureSnapshot.feature_version == f_ver,
            )
        ).scalars().all()
    }

    now = _utc_now()
    results: list[tuple[FeatureSnapshot, dict[str, Any]]] = []
    for cust in customers:
        cid = cust.customer_id
        snap = existing_map.get(cid)
        if snap is not None and not force_recompute:
            results.append((
                snap,
                {
                    "customer_id": snap.customer_id,
                    "as_of": snap.as_of,
                    "feature_version": snap.feature_version,
                    "features": json.loads(snap.features_json),
                    "observation_status": snap.observation_status,
                    "missing_data_flags": json.loads(snap.missing_data_flags_json),
                    "evidence": json.loads(snap.evidence_json),
                    "idempotent_reused": True,
                },
            ))
            continue

        payload = compute_customer_features_from_data(
            customer_id=cid,
            as_of_utc=as_of_utc,
            devices=devices_by_cust.get(cid, []),
            all_devices_by_fp=devices_by_fp,
            logins=logins_by_cust.get(cid, []),
            transactions=txns_by_cust.get(cid, []),
            high_value_tx_threshold=settings.high_value_tx_threshold,
            feature_version=f_ver,
        )
        payload["idempotent_reused"] = False

        if snap is None:
            snap = FeatureSnapshot(
                customer_id=cid,
                as_of=as_of_utc,
                feature_version=f_ver,
                features_json=json.dumps(payload["features"]),
                observation_status=payload["observation_status"],
                missing_data_flags_json=json.dumps(payload["missing_data_flags"]),
                evidence_json=json.dumps(payload["evidence"]),
                computed_at=now,
            )
            db.add(snap)
        else:
            snap.features_json = json.dumps(payload["features"])
            snap.observation_status = payload["observation_status"]
            snap.missing_data_flags_json = json.dumps(payload["missing_data_flags"])
            snap.evidence_json = json.dumps(payload["evidence"])
            snap.computed_at = now
        results.append((snap, payload))

    db.flush()
    if commit:
        db.commit()
    return results


def generate_features_batch_with_metrics(
    db: Session,
    *,
    as_of: str | None = None,
    customer_ids: list[str] | None = None,
    feature_version: str | None = None,
    force_recompute: bool = False,
) -> dict[str, Any]:
    """Run batch generation and return execution metrics including runtime in ms."""
    settings = get_settings()
    as_of_utc = normalize_timestamp_utc(as_of) if as_of else _utc_now()
    f_ver = feature_version or settings.feature_version
    t0 = time.perf_counter()
    pairs = generate_features_batch(
        db,
        as_of=as_of_utc,
        customer_ids=customer_ids,
        feature_version=f_ver,
        force_recompute=force_recompute,
        commit=True,
    )
    elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)
    reused = sum(1 for _, p in pairs if p.get("idempotent_reused"))
    obs_dist: dict[str, int] = {}
    for _, p in pairs:
        st = p["observation_status"]
        obs_dist[st] = obs_dist.get(st, 0) + 1
    return {
        "as_of": as_of_utc,
        "feature_version": f_ver,
        "customers_processed": len(pairs),
        "newly_computed": len(pairs) - reused,
        "idempotent_reused": reused,
        "elapsed_ms": elapsed_ms,
        "observation_status_distribution": obs_dist,
    }


def get_latest_feature_snapshot(db: Session, customer_id: str, as_of: str | None = None) -> FeatureSnapshot:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")
    stmt = select(FeatureSnapshot).where(FeatureSnapshot.customer_id == customer_id)
    if as_of:
        stmt = stmt.where(FeatureSnapshot.as_of == normalize_timestamp_utc(as_of))
    stmt = stmt.order_by(FeatureSnapshot.as_of.desc()).limit(1)
    snap = db.execute(stmt).scalar_one_or_none()
    if snap is None:
        raise NotFoundError(
            f"No feature snapshot found for '{customer_id}'. Generate features first.",
            error_code="feature_snapshot_not_found",
        )
    return snap


def get_feature_history(
    db: Session,
    customer_id: str,
    *,
    offset: int = 0,
    limit: int = 50,
) -> tuple[int, list[FeatureSnapshot]]:
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise NotFoundError(f"Customer '{customer_id}' was not found.", error_code="customer_not_found")
    all_rows = db.execute(
        select(FeatureSnapshot)
        .where(FeatureSnapshot.customer_id == customer_id)
        .order_by(FeatureSnapshot.as_of.asc(), FeatureSnapshot.id.asc())
    ).scalars().all()
    return len(all_rows), list(all_rows[offset : offset + limit])
