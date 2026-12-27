"""Challenge tests: unknown customer returns structured HTTP 404."""


def test_unknown_customer_returns_404_across_endpoints(client, analyst_headers):
    unknown = "CUST-DOES-NOT-EXIST"
    for method, path, body in [
        ("GET", f"/api/v1/customers/{unknown}", None),
        ("GET", f"/api/v1/customers/{unknown}/activity", None),
        ("GET", f"/api/v1/customers/{unknown}/devices", None),
        ("GET", f"/api/v1/features/{unknown}", None),
        ("GET", f"/api/v1/risk/customers/{unknown}", None),
        ("POST", "/api/v1/risk/score", {"customer_id": unknown, "as_of": "2026-10-31T23:59:59Z"}),
        ("POST", "/api/v1/investigations", {"customer_id": unknown}),
    ]:
        if method == "GET":
            resp = client.get(path, headers=analyst_headers)
        else:
            resp = client.post(path, headers=analyst_headers, json=body)
        assert resp.status_code == 404, f"Expected 404 for {method} {path}, got {resp.status_code}"
        assert "error" in resp.json()
