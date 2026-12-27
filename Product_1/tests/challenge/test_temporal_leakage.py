"""Challenge tests: strict temporal leakage protection."""

from app.models.customer import Customer
from app.models.device import Device
from app.models.login_event import LoginEvent
from app.models.reviewed_outcome import ReviewedOutcome
from app.models.transaction import Transaction
from app.services.feature_service import generate_and_persist_features
from app.services.risk_engine import score_customer


def test_future_events_and_post_period_reviews_never_leak(db_session):
    db_session.add(Customer(
        customer_id="CUST-TL1", full_name="Leak Test", email="tl1@example.test", phone="+621",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=True,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(Customer(
        customer_id="CUST-TL2", full_name="Peer Test", email="tl2@example.test", phone="+622",
        account_created_at="2026-09-01T00:00:00Z", account_status="active", legacy_blocked=False,
        country="ID", created_at="2026-09-01T00:00:00Z",
    ))
    db_session.add(Device(
        device_id="DEV-TL1", customer_id="CUST-TL1", device_fingerprint="FP-TL",
        device_type="Android", first_seen_at="2026-10-10T00:00:00Z", last_seen_at="2026-10-25T00:00:00Z", is_emulator=False,
    ))
    # Peer joins the SAME fingerprint AFTER the cutoff -> MUST NOT leak at Oct 15 12:00!
    db_session.add(Device(
        device_id="DEV-TL2", customer_id="CUST-TL2", device_fingerprint="FP-TL",
        device_type="Android", first_seen_at="2026-10-20T00:00:00Z", last_seen_at="2026-10-25T00:00:00Z", is_emulator=False,
    ))
    # Eligible historical events (< 2026-10-15T12:00:00Z)
    db_session.add(LoginEvent(
        event_id="L-PAST-1", customer_id="CUST-TL1", device_id="DEV-TL1", event_type="login",
        event_timestamp="2026-10-15T11:00:00Z", login_status="failed", ip_address="10.0.0.1", location="Jakarta",
    ))
    db_session.add(Transaction(
        transaction_id="T-PAST-1", customer_id="CUST-TL1", device_id="DEV-TL1",
        transaction_timestamp="2026-10-15T11:30:00Z", transaction_type="top_up", amount=100_000.0,
        currency="IDR", status="successful", merchant_id="MER-1",
    ))
    # Exact boundary event (== as_of) -> MUST be excluded
    db_session.add(LoginEvent(
        event_id="L-EXACT", customer_id="CUST-TL1", device_id="DEV-TL1", event_type="login",
        event_timestamp="2026-10-15T12:00:00Z", login_status="failed", ip_address="10.0.0.1", location="Jakarta",
    ))
    # Massive future spike (> as_of) -> MUST be excluded
    for i in range(6):
        db_session.add(LoginEvent(
            event_id=f"L-FUT-{i}", customer_id="CUST-TL1", device_id="DEV-TL1", event_type="login",
            event_timestamp=f"2026-10-16T0{i}:00:00Z", login_status="failed", ip_address="10.0.0.1", location="Jakarta",
        ))
    for i in range(4):
        db_session.add(Transaction(
            transaction_id=f"T-FUT-{i}", customer_id="CUST-TL1", device_id="DEV-TL1",
            transaction_timestamp=f"2026-10-16T10:0{i}:00Z", transaction_type="top_up", amount=900_000.0,
            currency="IDR", status="successful", merchant_id="MER-1",
        ))
    # Post-period confirmed_fraud review -> MUST NEVER leak into earlier score
    db_session.add(ReviewedOutcome(
        review_id="REV-TL1", customer_id="CUST-TL1", outcome="confirmed_fraud",
        reviewed_at="2026-11-05T10:00:00Z", reviewer_id="ANALYST-001", review_notes="future label",
    ))
    db_session.commit()

    _, payload = generate_and_persist_features(db_session, customer_id="CUST-TL1", as_of="2026-10-15T12:00:00Z")
    f = payload["features"]
    assert f["failed_logins_24h"] == 1
    assert f["topups_1h"] == 1
    assert f["topup_amount_24h"] == 100_000.0
    assert f["shared_device_accounts"] == 0

    scored = score_customer(db_session, customer_id="CUST-TL1", as_of="2026-10-15T12:00:00Z")
    assert scored["score"] == 0.0
    assert scored["category"] == "low"
