"""Security & RBAC authorization tests."""

from app.core.logging import sanitize_dict


def test_unauthenticated_requests_rejected_401(client):
    assert client.get("/api/v1/risk/queue").status_code == 401
    assert client.get("/api/v1/ingestion/quarantine").status_code == 401
    assert client.get("/api/v1/audit-logs").status_code == 401
    assert client.get("/api/v1/risk/queue", headers={"X-Role": "admin"}).status_code == 401
    assert client.get("/api/v1/risk/queue", headers={"Authorization": "Bearer invalid.token.sig"}).status_code == 401


def test_login_and_wrong_password(client, demo_passwords):
    admin_pw, analyst_pw = demo_passwords
    bad = client.post("/api/v1/auth/login", json={"username": "admin", "password": "wrong"})
    assert bad.status_code == 401

    ok_admin = client.post("/api/v1/auth/login", json={"username": "admin", "password": admin_pw})
    assert ok_admin.status_code == 200
    assert ok_admin.json()["user"]["role"] == "admin"

    ok_analyst = client.post("/api/v1/auth/login", json={"username": "analyst", "password": analyst_pw})
    assert ok_analyst.status_code == 200
    assert ok_analyst.json()["user"]["role"] == "analyst"


def test_analyst_blocked_from_admin_endpoints_and_audited(client, analyst_headers, admin_headers):
    for method, path, body in [
        ("POST", "/api/v1/ingestion/run", {}),
        ("GET", "/api/v1/ingestion/quarantine", None),
        ("POST", "/api/v1/risk/score/batch", {"as_of": "2026-10-31T23:59:59Z"}),
        ("GET", "/api/v1/audit-logs", None),
    ]:
        if method == "GET":
            r = client.get(path, headers=analyst_headers)
        else:
            r = client.post(path, headers=analyst_headers, json=body)
        assert r.status_code == 403, f"Expected 403 for analyst on {method} {path}, got {r.status_code}"

    # Admin CAN inspect audit logs and sees denied events logged
    audit = client.get("/api/v1/audit-logs?action=authorization_denied", headers=admin_headers)
    assert audit.status_code == 200
    assert audit.json()["total"] >= 4


def test_sanitize_dict_redacts_sensitive_fields():
    raw = {"username": "admin", "password": "secret", "email": "a@b.test", "access_token": "tok123", "score": 80}
    safe = sanitize_dict(raw)
    assert safe["password"] == "[REDACTED]"
    assert safe["email"] == "[REDACTED]"
    assert safe["access_token"] == "[REDACTED]"
    assert safe["score"] == 80
