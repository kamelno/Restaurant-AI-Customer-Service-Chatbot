import re

from conftest import valid_payload

from app import create_app
from app.extensions import db


def login(client, password="test-admin-password"):
    return client.post("/admin/login", data={"password": password})


def csrf_of(client):
    html = client.get("/admin").get_data(as_text=True)
    return re.search(r'name="csrf-token" content="([^"]+)"', html).group(1)


def test_wrong_password_rejected(client):
    r = login(client, "nope")
    assert r.status_code == 302 and "error=1" in r.headers["Location"]
    assert b"Reservations" not in client.get("/admin").data


def test_login_shows_dashboard_and_session_can_read_api(client):
    login(client)
    assert b"Reservations" in client.get("/admin").data
    assert client.get("/api/reservations").status_code == 200


def test_session_mutation_requires_csrf_token(client, open_date):
    rid = client.post("/api/reservations", json=valid_payload(open_date)).get_json()["data"]["id"]
    login(client)
    url = f"/api/reservations/{rid}"
    r = client.patch(url, json={"status": "confirmed"})
    assert r.status_code == 403 and r.get_json()["error"]["code"] == "csrf_failed"
    ok = client.patch(url, json={"status": "confirmed"}, headers={"X-CSRF-Token": csrf_of(client)})
    assert ok.status_code == 200


def test_logout_ends_session(client):
    login(client)
    client.post("/admin/logout")
    assert client.get("/api/reservations").status_code == 401


def test_admin_disabled_when_unconfigured():
    app = create_app("testing", overrides={"ADMIN_PASSWORD": "", "ADMIN_API_KEY": ""})
    with app.app_context():
        c = app.test_client()
        assert c.post("/admin/login", data={"password": ""}).headers["Location"].endswith("error=1")
        assert c.get("/api/reservations", headers={"Authorization": "Bearer "}).status_code == 401
        assert c.get("/api/reservations", headers={"X-API-Key": ""}).status_code == 401
        assert b"disabled" in c.get("/admin").data
        db.drop_all()


def test_rate_limiting_enforced():
    app = create_app("testing", overrides={"RATELIMIT_ENABLED": True, "CHAT_RATE_LIMIT": "3 per minute"})
    with app.app_context():
        c = app.test_client()
        codes = [c.post("/api/chat", json={"message": "hi"}).status_code for _ in range(5)]
        assert codes[:3] == [200, 200, 200] and codes[3:] == [429, 429]
        body = c.post("/api/chat", json={"message": "hi"}).get_json()
        assert body["error"]["code"] == "rate_limited"
        db.drop_all()
