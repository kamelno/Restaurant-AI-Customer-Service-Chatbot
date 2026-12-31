def test_health_reports_demo_mode(client):
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.get_json()
    assert body["success"] is True
    assert body["data"] == {"status": "ok", "database": "ok", "ai_mode": "demo"}


def test_menu_hides_unavailable_items_by_default(client):
    data = client.get("/api/menu").get_json()["data"]
    names = [i["name"] for c in data["categories"] for i in c["items"]]
    assert "Grilled Sea Bass" in names and "Lobster Roll" not in names
    assert data["currency"] == "USD"
    full = client.get("/api/menu?include_unavailable=true").get_json()["data"]
    assert "Lobster Roll" in [i["name"] for c in full["categories"] for i in c["items"]]


def test_unknown_api_route_returns_json_404(client):
    r = client.get("/api/nope")
    assert r.status_code == 404
    assert r.get_json()["success"] is False
    assert r.get_json()["error"]["code"] == "not_found"


def test_wrong_method_returns_json_405(client):
    r = client.put("/api/menu")
    assert r.status_code == 405 and r.get_json()["error"]["code"] == "method_not_allowed"


def test_security_headers_present(client):
    r = client.get("/")
    assert r.headers["X-Content-Type-Options"] == "nosniff"
    assert r.headers["X-Frame-Options"] == "DENY"
    assert "script-src 'self'" in r.headers["Content-Security-Policy"]


def test_pages_render(client):
    home = client.get("/")
    assert home.status_code == 200 and b"Demo mode" in home.data
    assert client.get("/admin").status_code == 200
