"""Reproducible synthetic dataset generator for RiskRadar (Option A).

Generates four core source tables plus post-period human-reviewed outcomes:
  - data/raw/customers.csv
  - data/raw/devices.csv
  - data/raw/login_events.csv
  - data/raw/transactions.csv
  - data/raw/reviewed_outcomes.csv
  - data/raw/dataset_manifest.json

Usage:
    python scripts/generate_data.py --seed 42
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_OUT_DIR = BASE_DIR / "data" / "raw"

PERIOD_START = datetime(2026, 9, 1, 0, 0, 0, tzinfo=timezone.utc)
PERIOD_END = datetime(2026, 10, 31, 23, 0, 0, tzinfo=timezone.utc)
REVIEW_START = datetime(2026, 11, 2, 9, 0, 0, tzinfo=timezone.utc)
REVIEW_END = datetime(2026, 11, 20, 17, 0, 0, tzinfo=timezone.utc)

LOCATIONS = ["Jakarta", "Bandung", "Surabaya", "Medan", "Yogyakarta", "Semarang", "Bali", "Makassar"]
DEVICE_TYPES = ["Android", "iOS", "Web"]
MERCHANTS = [f"MER-{i:03d}" for i in range(1, 36)]


def fmt_iso_z(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fmt_mixed_valid(dt: datetime, variant: int) -> str:
    utc = dt.astimezone(timezone.utc)
    if variant == 0:
        return utc.strftime("%Y-%m-%dT%H:%M:%SZ")
    if variant == 1:
        # WIB offset (+07:00) representing same instant
        wib = utc + timedelta(hours=7)
        return wib.strftime("%Y-%m-%dT%H:%M:%S+07:00")
    if variant == 2:
        return utc.strftime("%d/%m/%Y %H:%M:%S")
    if variant == 3:
        return utc.strftime("%Y-%m-%d %H:%M:%S")
    return utc.strftime("%Y-%m-%d")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def generate_dataset(seed: int = 42, out_dir: Path = DEFAULT_OUT_DIR) -> dict[str, Any]:
    rng = random.Random(seed)
    out_dir.mkdir(parents=True, exist_ok=True)

    imperfections: dict[str, int] = {
        "duplicate_login_events": 0,
        "duplicate_transactions": 0,
        "inconsistent_casing_or_whitespace": 0,
        "mixed_valid_timestamps": 0,
        "missing_customer_id_customers": 0,
        "invalid_timestamp_customers": 0,
        "missing_customer_id_devices": 0,
        "unknown_customer_id_devices": 0,
        "missing_customer_id_logins": 0,
        "unknown_customer_id_logins": 0,
        "unknown_device_id_logins": 0,
        "invalid_timestamp_logins": 0,
        "invalid_login_status": 0,
        "missing_customer_id_transactions": 0,
        "unknown_customer_id_transactions": 0,
        "unknown_device_id_transactions": 0,
        "negative_or_zero_amount_transactions": 0,
        "non_numeric_amount_transactions": 0,
        "invalid_timestamp_transactions": 0,
        "unknown_transaction_type": 0,
        "invalid_reviewed_outcomes": 0,
        "legitimate_shared_device_pairs": 10,
        "suspicious_shared_device_customers": 0,
        "legacy_blocked_clean_customers": 0,
    }

    # Archetype assignments (300 clean customers: CUST-1001 .. CUST-1300)
    critical_ids = [f"CUST-{i}" for i in range(1001, 1019)]        # 18 high/critical risk
    moderate_ids = [f"CUST-{i}" for i in range(1019, 1049)]        # 30 moderate risk
    anomaly_only_ids = [f"CUST-{i}" for i in range(1049, 1059)]    # 10 unusual combo (IF-favored)
    family_shared_ids = [f"CUST-{i}" for i in range(1059, 1079)]   # 20 (10 legit shared pairs)
    legacy_clean_ids = [f"CUST-{i}" for i in range(1079, 1094)]    # 15 legacy_blocked=True, clean
    no_activity_ids = [f"CUST-{i}" for i in range(1094, 1102)]     # 8 no events at all
    missing_device_ids = [f"CUST-{i}" for i in range(1102, 1106)]  # 4 customers with no registered device
    normal_ids = [f"CUST-{i}" for i in range(1106, 1301)]          # 195 standard customers

    all_customer_ids = (
        critical_ids
        + moderate_ids
        + anomaly_only_ids
        + family_shared_ids
        + legacy_clean_ids
        + no_activity_ids
        + missing_device_ids
        + normal_ids
    )
    assert len(all_customer_ids) == 300

    customers: list[dict[str, Any]] = []
    customer_created: dict[str, datetime] = {}

    for idx, cid in enumerate(all_customer_ids, start=1):
        # Create accounts mostly before mid-Sep so two months of activity is realistic
        if cid in no_activity_ids:
            created = datetime(2026, 10, rng.randint(10, 28), rng.randint(8, 20), rng.randint(0, 59), tzinfo=timezone.utc)
        else:
            created = datetime(2026, 8, rng.randint(1, 28), rng.randint(8, 20), rng.randint(0, 59), tzinfo=timezone.utc)
        customer_created[cid] = created
        is_legacy_blocked = cid in legacy_clean_ids or (cid in critical_ids[:4])
        if cid in legacy_clean_ids:
            imperfections["legacy_blocked_clean_customers"] += 1
        account_status = "restricted" if is_legacy_blocked else rng.choices(
            ["active", "dormant"], weights=[94, 6]
        )[0]
        customers.append(
            {
                "customer_id": cid,
                "full_name": f"Synthetic User {idx:03d}",
                "email": f"user{idx:03d}@example.test",
                "phone": f"+6281100{idx:05d}",
                "account_created_at": fmt_iso_z(created),
                "account_status": account_status,
                "legacy_blocked": "true" if is_legacy_blocked else "false",
                "country": "ID",
                "created_at": fmt_iso_z(created),
            }
        )

    # Devices (~450 clean devices)
    devices: list[dict[str, Any]] = []
    customer_devices: dict[str, list[dict[str, Any]]] = {cid: [] for cid in all_customer_ids}
    dev_counter = 1

    def add_device(
        cid: str,
        fingerprint: str | None = None,
        device_type: str | None = None,
        first_seen: datetime | None = None,
        last_seen: datetime | None = None,
        is_emulator: bool = False,
    ) -> dict[str, Any]:
        nonlocal dev_counter
        dev_id = f"DEV-{dev_counter:04d}"
        dev_counter += 1
        fp = fingerprint or f"FP-{dev_counter:04X}{rng.randint(100, 999)}"
        fs = first_seen or (PERIOD_START + timedelta(days=rng.randint(0, 20), hours=rng.randint(1, 20)))
        ls = last_seen or (PERIOD_END - timedelta(days=rng.randint(0, 6), hours=rng.randint(0, 12)))
        if ls < fs:
            ls = fs + timedelta(hours=rng.randint(1, 48))
        rec = {
            "device_id": dev_id,
            "customer_id": cid,
            "device_fingerprint": fp,
            "device_type": device_type or rng.choice(DEVICE_TYPES),
            "first_seen_at": fmt_iso_z(fs),
            "last_seen_at": fmt_iso_z(ls),
            "is_emulator": "true" if is_emulator else "false",
        }
        devices.append(rec)
        customer_devices[cid].append(rec)
        return rec

    # Legitimate family pairs share a fingerprint (two distinct device records referencing same family phone)
    for p in range(0, len(family_shared_ids), 2):
        c1, c2 = family_shared_ids[p], family_shared_ids[p + 1]
        shared_fp = f"FP-FAM{p // 2 + 1:02d}SH"
        dtype = rng.choice(["Android", "iOS"])
        fs = PERIOD_START + timedelta(days=rng.randint(1, 8), hours=rng.randint(8, 18))
        add_device(c1, fingerprint=shared_fp, device_type=dtype, first_seen=fs)
        add_device(c2, fingerprint=shared_fp, device_type=dtype, first_seen=fs + timedelta(hours=rng.randint(1, 72)))

    # Suspicious shared device ring among first 6 critical customers (2 rings of 3)
    for r_idx in range(2):
        ring_fp = f"FP-SUSP{r_idx + 1:02d}RG"
        ring_members = critical_ids[r_idx * 3 : (r_idx + 1) * 3]
        for m_offset, cid in enumerate(ring_members):
            imperfections["suspicious_shared_device_customers"] += 1
            add_device(
                cid,
                fingerprint=ring_fp,
                device_type="Android",
                first_seen=datetime(2026, 9, 25, 10, 0, tzinfo=timezone.utc) + timedelta(days=r_idx * 10 + m_offset),
                is_emulator=(m_offset == 2),
            )

    # Normal primary devices for everyone except missing_device_ids
    for cid in all_customer_ids:
        if cid in missing_device_ids:
            continue
        if not customer_devices[cid]:
            add_device(cid, first_seen=PERIOD_START + timedelta(days=rng.randint(0, 12), hours=rng.randint(6, 22)))
        # Add extra devices to reach ~450 total devices
        if cid in anomaly_only_ids:
            # Unusual multi-device churn (5 devices across 30d)
            for d_i in range(4):
                add_device(
                    cid,
                    first_seen=datetime(2026, 10, rng.randint(2, 29), rng.randint(8, 22), 0, tzinfo=timezone.utc),
                )
        elif cid in critical_ids:
            # New device introduced late in October
            peak_day = 26 if int(cid.split("-")[1]) % 2 == 1 else 14
            add_device(
                cid,
                first_seen=datetime(2026, 10, peak_day, 9, rng.randint(0, 50), tzinfo=timezone.utc),
                is_emulator=(rng.random() < 0.4),
            )
        elif cid in normal_ids[:76] or cid in moderate_ids[:20]:
            add_device(
                cid,
                first_seen=PERIOD_START + timedelta(days=rng.randint(5, 45), hours=rng.randint(6, 22)),
            )

    # Ensure exactly 450 valid baseline devices
    extra_idx = 0
    while len(devices) < 450:
        cid = normal_ids[extra_idx % len(normal_ids)]
        add_device(
            cid,
            first_seen=PERIOD_START + timedelta(days=rng.randint(10, 50), hours=rng.randint(6, 22)),
        )
        extra_idx += 1
    assert len(devices) == 450, f"Expected 450 baseline devices, got {len(devices)}"

    # Generate login events and transactions
    logins: list[dict[str, Any]] = []
    txns: list[dict[str, Any]] = []
    login_counter = 1
    txn_counter = 1

    def add_login(
        cid: str,
        dev_id: str,
        ts: datetime,
        status: str = "success",
        event_type: str = "login",
        ip: str | None = None,
        loc: str | None = None,
    ) -> dict[str, Any]:
        nonlocal login_counter
        eid = f"LOGIN-{login_counter:05d}"
        login_counter += 1
        rec = {
            "event_id": eid,
            "customer_id": cid,
            "device_id": dev_id,
            "event_type": event_type,
            "event_timestamp": fmt_iso_z(ts),
            "login_status": status,
            "ip_address": ip or f"10.{rng.randint(1, 250)}.{rng.randint(1, 250)}.{rng.randint(1, 250)}",
            "location": loc or rng.choice(LOCATIONS),
        }
        logins.append(rec)
        return rec

    def add_txn(
        cid: str,
        dev_id: str,
        ts: datetime,
        tx_type: str,
        amount: float,
        status: str = "successful",
        merchant_id: str | None = None,
    ) -> dict[str, Any]:
        nonlocal txn_counter
        tid = f"TXN-{txn_counter:05d}"
        txn_counter += 1
        rec = {
            "transaction_id": tid,
            "customer_id": cid,
            "device_id": dev_id,
            "transaction_timestamp": fmt_iso_z(ts),
            "transaction_type": tx_type,
            "amount": f"{amount:.2f}",
            "currency": "IDR",
            "status": status,
            "merchant_id": merchant_id or rng.choice(MERCHANTS),
        }
        txns.append(rec)
        return rec

    # 1. Critical / high-risk behavioral patterns
    for idx, cid in enumerate(critical_ids):
        devs = customer_devices[cid]
        primary_dev = devs[0]["device_id"]
        new_dev = devs[-1]["device_id"]
        # Anchor primary peak tightly inside the 2026-10-31T23:59:59Z review window,
        # and also emit mid-October bursts for odd indices so historical progression shows change.
        if idx < 10:
            peak_base = datetime(2026, 10, 31, 23, 50, tzinfo=timezone.utc)
        elif idx < 15:
            peak_base = datetime(2026, 10, 31, 22, 10, tzinfo=timezone.utc)
        else:
            peak_base = datetime(2026, 10, 31, 18, 0, tzinfo=timezone.utc)

        # Normal baseline activity in September
        for d in range(4):
            ts = datetime(2026, 9, 3 + d * 6, rng.randint(9, 18), rng.randint(0, 50), tzinfo=timezone.utc)
            add_login(cid, primary_dev, ts, "success")
            add_txn(cid, primary_dev, ts + timedelta(minutes=15), rng.choice(["top_up", "wallet_purchase"]), rng.randint(80, 220) * 1000)

        # Align new device first_seen_at within 7d prior to peak_base
        devs[-1]["first_seen_at"] = fmt_iso_z(peak_base - timedelta(days=2, hours=2))
        devs[-1]["last_seen_at"] = fmt_iso_z(peak_base + timedelta(minutes=5))

        # Burst of 6-8 failed logins within 24h before peak_base
        n_fails = rng.randint(6, 8) if idx < 12 else rng.randint(5, 6)
        for f_i in range(n_fails):
            add_login(cid, new_dev, peak_base - timedelta(hours=3, minutes=f_i * 12), "failed", ip=f"198.51.100.{10 + idx}")
        add_login(cid, new_dev, peak_base - timedelta(minutes=55), "success", ip=f"198.51.100.{10 + idx}")

        # Rapid top-ups (3-5 within 1 hour before cutoff for top 10; spaced out for others to vary High vs Critical)
        n_tops = rng.randint(3, 5) if idx < 14 else 2
        for t_i in range(n_tops):
            amt = rng.randint(380, 580) * 1000 if idx < 14 else rng.randint(150, 250) * 1000
            add_txn(cid, new_dev, peak_base - timedelta(minutes=45 - t_i * 8), "top_up", amt, "successful")

        # Rapid high-value wallet purchase + transfer/withdrawal within 10 minutes
        if idx < 15:
            add_txn(cid, new_dev, peak_base - timedelta(minutes=10), "wallet_purchase", rng.randint(650, 1250) * 1000, "successful")
            add_txn(cid, new_dev, peak_base - timedelta(minutes=6), "transfer", rng.randint(550, 950) * 1000, "successful")
            if idx < 12:
                add_txn(cid, new_dev, peak_base - timedelta(minutes=3), "withdrawal", rng.randint(520, 800) * 1000, "successful")

        # Mid-October burst for select customers so Oct 15 historical trend shows progression
        if idx % 3 == 0:
            mid_base = datetime(2026, 10, 15, 23, 45, tzinfo=timezone.utc)
            mid_dev = primary_dev
            for f_i in range(6):
                add_login(cid, mid_dev, mid_base - timedelta(hours=2, minutes=f_i * 10), "failed")
            for t_i in range(3):
                add_txn(cid, mid_dev, mid_base - timedelta(minutes=35 - t_i * 9), "top_up", rng.randint(380, 520) * 1000)
            add_txn(cid, mid_dev, mid_base - timedelta(minutes=8), "wallet_purchase", rng.randint(650, 950) * 1000)

    # 2. Moderate-risk customers (single rule or pair of rules)
    for idx, cid in enumerate(moderate_ids):
        dev = customer_devices[cid][0]["device_id"]
        # Regular September/October background
        for d in range(5):
            ts = PERIOD_START + timedelta(days=2 + d * 9, hours=rng.randint(8, 20), minutes=rng.randint(0, 55))
            add_login(cid, dev, ts, "success")
            add_txn(cid, dev, ts + timedelta(minutes=10), "wallet_purchase", rng.randint(60, 220) * 1000)
        peak = datetime(2026, 10, 31, 23, 50, tzinfo=timezone.utc)
        pattern = idx % 3
        if pattern == 0:
            # Failed login spike only (+20)
            for f_i in range(rng.randint(5, 7)):
                add_login(cid, dev, peak - timedelta(hours=4, minutes=f_i * 15), "failed")
            add_login(cid, dev, peak - timedelta(minutes=40), "success")
        elif pattern == 1:
            # Rapid top-ups + high top-up amount (+30)
            for t_i in range(3):
                add_txn(cid, dev, peak - timedelta(minutes=45 - t_i * 12), "top_up", rng.randint(360, 480) * 1000)
        else:
            # Rapid transactions + failed logins (+35)
            for f_i in range(5):
                add_login(cid, dev, peak - timedelta(hours=5, minutes=f_i * 10), "failed")
            add_txn(cid, dev, peak - timedelta(minutes=9), "transfer", rng.randint(150, 280) * 1000)
            add_txn(cid, dev, peak - timedelta(minutes=6), "wallet_purchase", rng.randint(150, 280) * 1000)
            add_txn(cid, dev, peak - timedelta(minutes=3), "top_up", rng.randint(150, 280) * 1000)

    # 3. Anomaly-only customers (unusual feature combos that mostly stay BELOW hard rule thresholds)
    for idx, cid in enumerate(anomaly_only_ids):
        devs = customer_devices[cid]
        # 5 distinct devices across October, each seeing activity
        for d_i, dev_rec in enumerate(devs):
            ts = datetime(2026, 10, 10 + d_i * 4, rng.randint(1, 4), rng.randint(0, 50), tzinfo=timezone.utc)
            dev_rec["first_seen_at"] = fmt_iso_z(ts - timedelta(hours=2))
            dev_rec["last_seen_at"] = fmt_iso_z(datetime(2026, 10, 31, 18, 0, tzinfo=timezone.utc))
            add_login(cid, dev_rec["device_id"], ts, "failed")
            add_login(cid, dev_rec["device_id"], ts + timedelta(minutes=20), "success")
            add_txn(cid, dev_rec["device_id"], ts + timedelta(minutes=35), "top_up", 460_000)
        # Just below failed_logins_24h=5, topups_1h=3, topup_amount_24h=1_000_000
        peak = datetime(2026, 10, 31, 23, 45, tzinfo=timezone.utc)
        last_dev = devs[-1]["device_id"]
        for f_i in range(4):
            add_login(cid, last_dev, peak - timedelta(hours=3, minutes=f_i * 20), "failed")
        for f_i in range(7):
            add_login(cid, devs[f_i % len(devs)]["device_id"], peak - timedelta(days=2 + f_i % 4, hours=3), "failed")
        add_txn(cid, last_dev, peak - timedelta(minutes=40), "top_up", 480_000)
        add_txn(cid, last_dev, peak - timedelta(minutes=15), "top_up", 470_000)
        add_txn(cid, last_dev, peak - timedelta(minutes=5), "wallet_purchase", 490_000)

    # 4. Legitimate family shared-device pairs (MUST score 0!)
    for idx, cid in enumerate(family_shared_ids):
        dev = customer_devices[cid][0]["device_id"]
        for d in range(7):
            ts = PERIOD_START + timedelta(days=1 + d * 8, hours=rng.randint(8, 20), minutes=rng.randint(0, 50))
            add_login(cid, dev, ts, "success")
            add_txn(cid, dev, ts + timedelta(minutes=20), rng.choice(["top_up", "wallet_purchase", "transfer"]), rng.randint(40, 180) * 1000)
        # Occasional single typo failed login (far below threshold)
        if idx % 3 == 0:
            add_login(cid, dev, datetime(2026, 10, 20, 11, 0, tzinfo=timezone.utc), "failed")

    # 5. Legacy-blocked clean customers (MUST score 0!)
    for cid in legacy_clean_ids:
        dev = customer_devices[cid][0]["device_id"]
        for d in range(6):
            ts = PERIOD_START + timedelta(days=2 + d * 9, hours=rng.randint(9, 19), minutes=rng.randint(0, 50))
            add_login(cid, dev, ts, "success")
            add_txn(cid, dev, ts + timedelta(minutes=15), rng.choice(["top_up", "wallet_purchase"]), rng.randint(50, 200) * 1000)

    # 6. No-activity customers -> intentionally 0 logins & 0 transactions

    # 7. Missing-device customers -> only a few events with blank device_id (will be quarantined)
    # handled cleanly during imperfection injection below

    # 8. Normal active customers (~195)
    for cid in normal_ids:
        devs = customer_devices[cid]
        n_logins = rng.randint(8, 12)
        for _ in range(n_logins):
            ts = PERIOD_START + timedelta(
                days=rng.randint(0, 59),
                hours=rng.randint(7, 22),
                minutes=rng.randint(0, 59),
            )
            dev_id = rng.choice(devs)["device_id"]
            status = "failed" if rng.random() < 0.08 else "success"
            add_login(cid, dev_id, ts, status)
        n_txns = rng.randint(7, 10)
        for _ in range(n_txns):
            ts = PERIOD_START + timedelta(
                days=rng.randint(0, 59),
                hours=rng.randint(7, 22),
                minutes=rng.randint(0, 59),
            )
            dev_id = rng.choice(devs)["device_id"]
            tx_type = rng.choices(
                ["top_up", "wallet_purchase", "transfer", "withdrawal"],
                weights=[30, 38, 22, 10],
            )[0]
            amt = rng.randint(25, 290) * 1000
            status = rng.choices(["successful", "failed", "pending"], weights=[93, 4, 3])[0]
            add_txn(cid, dev_id, ts, tx_type, amt, status)

    # Deterministically top up normal baseline login events & transactions to exact blueprint targets
    # Kept strictly inside Sep 1 - Oct 28 so baseline topping never triggers Oct 31 peak risk windows
    topup_login_idx = 0
    while len(logins) < 3000:
        cid = normal_ids[topup_login_idx % len(normal_ids)]
        dev_id = rng.choice(customer_devices[cid])["device_id"]
        ts = PERIOD_START + timedelta(
            days=rng.randint(0, 57),
            hours=rng.randint(7, 22),
            minutes=rng.randint(0, 59),
        )
        add_login(cid, dev_id, ts, "success")
        topup_login_idx += 1
    assert len(logins) == 3000, f"Expected 3000 baseline logins, got {len(logins)}"

    topup_txn_idx = 0
    while len(txns) < 2500:
        cid = normal_ids[topup_txn_idx % len(normal_ids)]
        dev_id = rng.choice(customer_devices[cid])["device_id"]
        ts = PERIOD_START + timedelta(
            days=rng.randint(0, 57),
            hours=rng.randint(7, 22),
            minutes=rng.randint(0, 59),
        )
        tx_type = rng.choices(
            ["top_up", "wallet_purchase", "transfer", "withdrawal"],
            weights=[30, 38, 22, 10],
        )[0]
        amt = rng.randint(25, 220) * 1000
        add_txn(cid, dev_id, ts, tx_type, amt, "successful")
        topup_txn_idx += 1
    assert len(txns) == 2500, f"Expected 2500 baseline transactions, got {len(txns)}"

    # Inject valid normalization imperfections (casing, whitespace, mixed timestamps)
    for i in rng.sample(range(len(logins)), min(35, len(logins))):
        rec = logins[i]
        rec["customer_id"] = f"  {rec['customer_id'].lower()} "
        rec["login_status"] = rec["login_status"].upper() if i % 2 == 0 else f" {rec['login_status'].capitalize()} "
        imperfections["inconsistent_casing_or_whitespace"] += 1

    for i in rng.sample(range(len(logins)), min(35, len(logins))):
        rec = logins[i]
        dt = datetime.strptime(rec["event_timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        rec["event_timestamp"] = fmt_mixed_valid(dt, (i % 4) + 1)
        imperfections["mixed_valid_timestamps"] += 1

    for i in rng.sample(range(len(txns)), min(35, len(txns))):
        rec = txns[i]
        rec["customer_id"] = f" {rec['customer_id'].lower()}  "
        rec["transaction_type"] = rec["transaction_type"].upper().replace("_", "-") if i % 2 == 0 else f" {rec['transaction_type'].upper()} "
        rec["status"] = f" {rec['status'].capitalize()}"
        imperfections["inconsistent_casing_or_whitespace"] += 1

    for i in rng.sample(range(len(txns)), min(35, len(txns))):
        rec = txns[i]
        dt = datetime.strptime(rec["transaction_timestamp"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
        rec["transaction_timestamp"] = fmt_mixed_valid(dt, (i % 4) + 1)
        imperfections["mixed_valid_timestamps"] += 1

    # Also a few casing imperfections in customers (kept valid)
    for i in range(120, 126):
        customers[i]["country"] = " id "
        customers[i]["account_status"] = " ACTIVE "
        imperfections["inconsistent_casing_or_whitespace"] += 1

    # Inject duplicate records (idempotent deduplication tests)
    dup_login_samples = [dict(r) for r in rng.sample(logins, 45)]
    logins.extend(dup_login_samples)
    imperfections["duplicate_login_events"] = len(dup_login_samples)

    dup_txn_samples = [dict(r) for r in rng.sample(txns, 40)]
    txns.extend(dup_txn_samples)
    imperfections["duplicate_transactions"] = len(dup_txn_samples)

    # Inject invalid records for quarantine (each traceable to a clear reason code)
    # Customers
    customers.append({
        "customer_id": "",
        "full_name": "Missing ID User 1",
        "email": "missing1@example.test",
        "phone": "+62899000001",
        "account_created_at": "2026-09-02T10:00:00Z",
        "account_status": "active",
        "legacy_blocked": "false",
        "country": "ID",
        "created_at": "2026-09-02T10:00:00Z",
    })
    customers.append({
        "customer_id": "CUST-BAD-DATE",
        "full_name": "Bad Date User",
        "email": "baddate@example.test",
        "phone": "+62899000002",
        "account_created_at": "not-a-timestamp",
        "account_status": "active",
        "legacy_blocked": "false",
        "country": "ID",
        "created_at": "2026-09-02T10:00:00Z",
    })
    imperfections["missing_customer_id_customers"] = 1
    imperfections["invalid_timestamp_customers"] = 1

    # Devices
    for i in range(3):
        devices.append({
            "device_id": f"DEV-MISS-{i + 1:02d}",
            "customer_id": "",
            "device_fingerprint": f"FP-MISS-{i + 1:02d}",
            "device_type": "Android",
            "first_seen_at": "2026-09-10T10:00:00Z",
            "last_seen_at": "2026-09-15T10:00:00Z",
            "is_emulator": "false",
        })
        imperfections["missing_customer_id_devices"] += 1
    for i in range(3):
        devices.append({
            "device_id": f"DEV-UNKCUST-{i + 1:02d}",
            "customer_id": f"CUST-99{i:02d}",
            "device_fingerprint": f"FP-UNKC-{i + 1:02d}",
            "device_type": "iOS",
            "first_seen_at": "2026-09-10T10:00:00Z",
            "last_seen_at": "2026-09-15T10:00:00Z",
            "is_emulator": "false",
        })
        imperfections["unknown_customer_id_devices"] += 1

    # Logins for missing-device customers (blank device_id -> quarantined)
    for idx, cid in enumerate(missing_device_ids):
        logins.append({
            "event_id": f"LOGIN-NODEV-{idx + 1:03d}",
            "customer_id": cid,
            "device_id": "",
            "event_type": "login",
            "event_timestamp": fmt_iso_z(datetime(2026, 10, 12 + idx, 10, 0, tzinfo=timezone.utc)),
            "login_status": "success",
            "ip_address": f"10.200.1.{idx + 10}",
            "location": "Jakarta",
        })
        imperfections["unknown_device_id_logins"] += 1

    # Additional invalid logins
    for i in range(18):
        logins.append({
            "event_id": f"LOGIN-MISS-{i + 1:03d}",
            "customer_id": "",
            "device_id": devices[0]["device_id"],
            "event_type": "login",
            "event_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 1, hours=9)),
            "login_status": "failed",
            "ip_address": f"10.210.1.{i + 1}",
            "location": "Jakarta",
        })
        imperfections["missing_customer_id_logins"] += 1
    for i in range(8):
        logins.append({
            "event_id": f"LOGIN-UNKC-{i + 1:03d}",
            "customer_id": f"CUST-88{i:02d}",
            "device_id": devices[0]["device_id"],
            "event_type": "login",
            "event_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 2, hours=10)),
            "login_status": "success",
            "ip_address": f"10.211.1.{i + 1}",
            "location": "Bandung",
        })
        imperfections["unknown_customer_id_logins"] += 1
    for i in range(6):
        logins.append({
            "event_id": f"LOGIN-UNKD-{i + 1:03d}",
            "customer_id": normal_ids[i],
            "device_id": f"DEV-UNKNOWN-{i + 1:02d}",
            "event_type": "login",
            "event_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 3, hours=11)),
            "login_status": "success",
            "ip_address": f"10.212.1.{i + 1}",
            "location": "Surabaya",
        })
        imperfections["unknown_device_id_logins"] += 1
    bad_timestamps = ["not-a-date", "2026-13-45T99:00:00Z", "", "32/01/2026 10:00:00"]
    for i in range(12):
        logins.append({
            "event_id": f"LOGIN-BADT-{i + 1:03d}",
            "customer_id": normal_ids[10 + i],
            "device_id": customer_devices[normal_ids[10 + i]][0]["device_id"],
            "event_type": "login",
            "event_timestamp": bad_timestamps[i % len(bad_timestamps)],
            "login_status": "success",
            "ip_address": f"10.213.1.{i + 1}",
            "location": "Medan",
        })
        imperfections["invalid_timestamp_logins"] += 1
    for i in range(8):
        logins.append({
            "event_id": f"LOGIN-BADS-{i + 1:03d}",
            "customer_id": normal_ids[25 + i],
            "device_id": customer_devices[normal_ids[25 + i]][0]["device_id"],
            "event_type": "login",
            "event_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 5, hours=12)),
            "login_status": "timeout_unknown" if i % 2 == 0 else "maybe",
            "ip_address": f"10.214.1.{i + 1}",
            "location": "Bali",
        })
        imperfections["invalid_login_status"] += 1

    # Invalid transactions
    for i in range(16):
        txns.append({
            "transaction_id": f"TXN-MISS-{i + 1:03d}",
            "customer_id": "",
            "device_id": devices[0]["device_id"],
            "transaction_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 1, hours=14)),
            "transaction_type": "top_up",
            "amount": "150000.00",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-001",
        })
        imperfections["missing_customer_id_transactions"] += 1
    for i in range(7):
        txns.append({
            "transaction_id": f"TXN-UNKC-{i + 1:03d}",
            "customer_id": f"CUST-77{i:02d}",
            "device_id": devices[0]["device_id"],
            "transaction_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 4, hours=15)),
            "transaction_type": "wallet_purchase",
            "amount": "95000.00",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-002",
        })
        imperfections["unknown_customer_id_transactions"] += 1
    for i in range(7):
        txns.append({
            "transaction_id": f"TXN-UNKD-{i + 1:03d}",
            "customer_id": normal_ids[40 + i],
            "device_id": f"DEV-MISSING-{i + 1:02d}",
            "transaction_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 6, hours=16)),
            "transaction_type": "transfer",
            "amount": "200000.00",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-003",
        })
        imperfections["unknown_device_id_transactions"] += 1
    for i in range(12):
        amt = f"-{(i + 1) * 25000}.00" if i < 9 else "0.00"
        txns.append({
            "transaction_id": f"TXN-NEGA-{i + 1:03d}",
            "customer_id": normal_ids[50 + i],
            "device_id": customer_devices[normal_ids[50 + i]][0]["device_id"],
            "transaction_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 3, hours=13)),
            "transaction_type": "wallet_purchase",
            "amount": amt,
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-004",
        })
        imperfections["negative_or_zero_amount_transactions"] += 1
    for i in range(5):
        txns.append({
            "transaction_id": f"TXN-NANA-{i + 1:03d}",
            "customer_id": normal_ids[65 + i],
            "device_id": customer_devices[normal_ids[65 + i]][0]["device_id"],
            "transaction_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 7, hours=14)),
            "transaction_type": "top_up",
            "amount": "invalid_amount",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-005",
        })
        imperfections["non_numeric_amount_transactions"] += 1
    for i in range(10):
        txns.append({
            "transaction_id": f"TXN-BADT-{i + 1:03d}",
            "customer_id": normal_ids[72 + i],
            "device_id": customer_devices[normal_ids[72 + i]][0]["device_id"],
            "transaction_timestamp": bad_timestamps[i % len(bad_timestamps)],
            "transaction_type": "top_up",
            "amount": "120000.00",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-006",
        })
        imperfections["invalid_timestamp_transactions"] += 1
    for i in range(8):
        txns.append({
            "transaction_id": f"TXN-BADY-{i + 1:03d}",
            "customer_id": normal_ids[85 + i],
            "device_id": customer_devices[normal_ids[85 + i]][0]["device_id"],
            "transaction_timestamp": fmt_iso_z(PERIOD_START + timedelta(days=i + 8, hours=15)),
            "transaction_type": "crypto_swap" if i % 2 == 0 else "wire_invalid",
            "amount": "180000.00",
            "currency": "IDR",
            "status": "successful",
            "merchant_id": "MER-007",
        })
        imperfections["unknown_transaction_type"] += 1

    # Reviewed outcomes: 40 valid post-period human-reviewed cases (November 2026)
    reviewed: list[dict[str, Any]] = []
    review_plan = (
        [(cid, "confirmed_fraud", "Synthetic post-period review: confirmed unauthorized access pattern.") for cid in critical_ids[:10]]
        + [(cid, "inconclusive", "Synthetic post-period review: insufficient external evidence.") for cid in critical_ids[10:15]]
        + [(cid, "confirmed_legitimate", "Synthetic post-period review: legacy block triggered by travel/false positive.") for cid in legacy_clean_ids[:8]]
        + [(cid, "confirmed_legitimate", "Synthetic post-period review: verified household device sharing.") for cid in family_shared_ids[:6]]
        + [(cid, "confirmed_legitimate", "Synthetic post-period review: verified customer activity.") for cid in moderate_ids[:5]]
        + [(cid, "inconclusive", "Synthetic post-period review: customer unreachable for confirmation.") for cid in anomaly_only_ids[:4]]
        + [(cid, "confirmed_legitimate", "Synthetic post-period review: routine activity confirmed.") for cid in normal_ids[:2]]
    )
    assert len(review_plan) == 40
    for idx, (cid, outcome, note) in enumerate(review_plan, start=1):
        rev_dt = REVIEW_START + timedelta(days=(idx - 1) % 18, hours=rng.randint(0, 7), minutes=rng.randint(0, 50))
        reviewed.append(
            {
                "review_id": f"REV-{idx:03d}",
                "customer_id": cid,
                "outcome": outcome,
                "reviewed_at": fmt_iso_z(rev_dt),
                "reviewer_id": f"ANALYST-{(idx % 3) + 1:03d}",
                "review_notes": note,
            }
        )

    # 2 invalid reviewed rows for validation verification
    reviewed.append({
        "review_id": "REV-BAD-OUTCOME",
        "customer_id": normal_ids[10],
        "outcome": "auto_banned",
        "reviewed_at": "2026-11-12T10:00:00Z",
        "reviewer_id": "ANALYST-001",
        "review_notes": "Invalid outcome test row",
    })
    reviewed.append({
        "review_id": "REV-PRE-PERIOD",
        "customer_id": normal_ids[11],
        "outcome": "confirmed_legitimate",
        "reviewed_at": "2026-10-10T10:00:00Z",
        "reviewer_id": "ANALYST-001",
        "review_notes": "Pre-period date violates post-period review policy",
    })
    imperfections["invalid_reviewed_outcomes"] = 2

    # Write CSV files
    files = {
        "customers.csv": (
            ["customer_id", "full_name", "email", "phone", "account_created_at", "account_status", "legacy_blocked", "country", "created_at"],
            customers,
        ),
        "devices.csv": (
            ["device_id", "customer_id", "device_fingerprint", "device_type", "first_seen_at", "last_seen_at", "is_emulator"],
            devices,
        ),
        "login_events.csv": (
            ["event_id", "customer_id", "device_id", "event_type", "event_timestamp", "login_status", "ip_address", "location"],
            logins,
        ),
        "transactions.csv": (
            ["transaction_id", "customer_id", "device_id", "transaction_timestamp", "transaction_type", "amount", "currency", "status", "merchant_id"],
            txns,
        ),
        "reviewed_outcomes.csv": (
            ["review_id", "customer_id", "outcome", "reviewed_at", "reviewer_id", "review_notes"],
            reviewed,
        ),
    }

    dataset_meta = {
        "customers.csv": {
            "expected_record_count": 300,
            "baseline_generated_count": 300,
            "duplicates_injected": 0,
            "invalid_injected": 2,
            "primary_key": "customer_id",
            "date_range": {"start": "2026-08-01T00:00:00Z", "end": "2026-10-31T23:59:59Z"},
            "injected_issues": ["missing_customer_id", "invalid_timestamp", "inconsistent_casing_or_whitespace"],
        },
        "devices.csv": {
            "expected_record_count": 450,
            "baseline_generated_count": 450,
            "duplicates_injected": 0,
            "invalid_injected": 6,
            "primary_key": "device_id",
            "date_range": {"start": fmt_iso_z(PERIOD_START), "end": "2026-10-31T23:59:59Z"},
            "injected_issues": ["missing_customer_id", "unknown_customer_reference", "shared_device_fingerprints"],
        },
        "login_events.csv": {
            "expected_record_count": 3000,
            "baseline_generated_count": 3000,
            "duplicates_injected": imperfections["duplicate_login_events"],
            "invalid_injected": (
                imperfections["missing_customer_id_logins"]
                + imperfections["unknown_customer_id_logins"]
                + imperfections["unknown_device_id_logins"]
                + imperfections["invalid_timestamp_logins"]
                + imperfections["invalid_login_status"]
            ),
            "primary_key": "event_id",
            "date_range": {"start": fmt_iso_z(PERIOD_START), "end": "2026-10-31T23:59:59Z"},
            "injected_issues": [
                "duplicate_event_ids",
                "inconsistent_casing_or_whitespace",
                "mixed_valid_timestamps",
                "missing_customer_id",
                "unknown_customer_reference",
                "missing_device_id",
                "unknown_device_reference",
                "invalid_timestamp",
                "invalid_login_status",
            ],
        },
        "transactions.csv": {
            "expected_record_count": 2500,
            "baseline_generated_count": 2500,
            "duplicates_injected": imperfections["duplicate_transactions"],
            "invalid_injected": (
                imperfections["missing_customer_id_transactions"]
                + imperfections["unknown_customer_id_transactions"]
                + imperfections["unknown_device_id_transactions"]
                + imperfections["negative_or_zero_amount_transactions"]
                + imperfections["non_numeric_amount_transactions"]
                + imperfections["invalid_timestamp_transactions"]
                + imperfections["unknown_transaction_type"]
            ),
            "primary_key": "transaction_id",
            "date_range": {"start": fmt_iso_z(PERIOD_START), "end": "2026-10-31T23:59:59Z"},
            "injected_issues": [
                "duplicate_transaction_ids",
                "inconsistent_casing_or_whitespace",
                "mixed_valid_timestamps",
                "missing_customer_id",
                "unknown_customer_reference",
                "unknown_device_reference",
                "negative_or_zero_amount",
                "non_numeric_amount",
                "invalid_timestamp",
                "unknown_transaction_type",
            ],
        },
        "reviewed_outcomes.csv": {
            "expected_record_count": 40,
            "baseline_generated_count": 40,
            "duplicates_injected": 0,
            "invalid_injected": imperfections["invalid_reviewed_outcomes"],
            "primary_key": "review_id",
            "date_range": {"start": "2026-11-01T00:00:00Z", "end": fmt_iso_z(REVIEW_END)},
            "injected_issues": ["invalid_review_outcome", "pre_period_review_date"],
        },
    }

    file_stats: dict[str, Any] = {}
    for fname, (headers, rows) in files.items():
        path = out_dir / fname
        write_csv(path, headers, rows)
        meta = dataset_meta[fname]
        file_stats[fname] = {
            "dataset_name": fname.replace(".csv", ""),
            "file_path": path.as_posix(),
            "expected_record_count": meta["expected_record_count"],
            "baseline_generated_count": meta["baseline_generated_count"],
            "duplicates_injected": meta["duplicates_injected"],
            "invalid_injected": meta["invalid_injected"],
            "actual_record_count": len(rows),
            "row_count": len(rows),
            "primary_key": meta["primary_key"],
            "date_range": meta["date_range"],
            "injected_issues": meta["injected_issues"],
            "sha256": sha256_file(path),
            "columns": headers,
        }

    manifest = {
        "dataset_name": "RiskRadar Synthetic Wallet Risk Dataset",
        "dataset_version": "1.0.0",
        "generator": "scripts/generate_data.py",
        "seed": seed,
        "generated_at_utc": "2026-12-27T00:00:00Z",
        "event_period": {
            "start": fmt_iso_z(PERIOD_START),
            "end": "2026-10-31T23:59:59Z",
        },
        "review_period": {
            "start": "2026-11-01T00:00:00Z",
            "end": fmt_iso_z(REVIEW_END),
        },
        "archetypes": {
            "critical_high_risk_customers": len(critical_ids),
            "moderate_risk_customers": len(moderate_ids),
            "anomaly_only_customers": len(anomaly_only_ids),
            "legitimate_family_shared_customers": len(family_shared_ids),
            "legacy_blocked_clean_customers": len(legacy_clean_ids),
            "no_activity_customers": len(no_activity_ids),
            "missing_device_customers": len(missing_device_ids),
            "normal_customers": len(normal_ids),
        },
        "files": file_stats,
        "injected_imperfections": imperfections,
        "notes": [
            "All identities, contact fields, IP addresses, and events are purely synthetic.",
            "legacy_blocked is an unverified historical operational flag, NOT ground-truth fraud.",
            "reviewed_outcomes occur strictly after the Sep-Oct 2026 event period and must never leak into earlier scores.",
        ],
    }

    manifest_path = out_dir / "dataset_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate reproducible synthetic datasets for RiskRadar.")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for deterministic generation.")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT_DIR, help="Output directory for raw CSV files.")
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Explicitly allow overwriting existing CSV datasets in output-dir.",
    )
    args = parser.parse_args()

    expected_files = [
        "customers.csv",
        "devices.csv",
        "login_events.csv",
        "transactions.csv",
        "reviewed_outcomes.csv",
    ]
    existing = [f for f in expected_files if (args.output_dir / f).exists()]
    if existing and not args.overwrite:
        print(
            f"Refusing to overwrite existing dataset files in {args.output_dir}: {', '.join(existing)}.\n"
            "Re-run with --overwrite to regenerate safely."
        )
        raise SystemExit(1)

    manifest = generate_dataset(seed=args.seed, out_dir=args.output_dir)
    print(f"Generated RiskRadar synthetic dataset (seed={manifest['seed']}) in {args.output_dir}")
    for fname, stats in manifest["files"].items():
        print(f"  - {fname}: {stats['row_count']} rows | sha256={stats['sha256'][:12]}...")
    print(f"  - dataset_manifest.json written.")


if __name__ == "__main__":
    main()
