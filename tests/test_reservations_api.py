import pytest

from conftest import valid_payload


def post(client, payload):
    return client.post("/api/reservations", json=payload)


def test_create_reservation_returns_pending_and_hides_personal_data(client, open_date):
    r = post(client, valid_payload(open_date))
    assert r.status_code == 201
    data = r.get_json()["data"]
    assert data["status"] == "pending"
    assert "phone" not in data and "name" not in data
    assert "pending" in data["message"].lower()


@pytest.mark.parametrize("field,value,fragment", [
    ("name", "A", "2 to 80"),
    ("phone", "abc", "valid phone"),
    ("phone", "123", "valid phone"),
    ("guests", 0, "between 1 and"),
    ("guests", 11, "between 1 and"),
    ("guests", "many", "between 1 and"),
    ("date", "20-12-2030", "YYYY-MM-DD"),
    ("date", "2020-01-01", "past"),
    ("time", "7pm", "HH:MM"),
    ("time", "19:10", "every 15 minutes"),
    ("time", "08:00", "bookings from"),
    ("time", "23:45", "bookings from"),
    ("special_requests", "x" * 301, "300"),
])
def test_validation_rejects_bad_fields(client, open_date, field, value, fragment):
    r = post(client, valid_payload(open_date, **{field: value}))
    assert r.status_code == 422
    err = r.get_json()["error"]
    assert err["code"] == "validation_error"
    assert fragment in err["details"][field]


def test_missing_required_fields_listed(client):
    r = post(client, {})
    assert r.status_code == 422
    assert set(r.get_json()["error"]["details"]) == {"name", "phone", "date", "time", "guests"}


def test_closed_day_rejected(client, closed_date):
    r = post(client, valid_payload(closed_date))
    assert r.status_code == 422 and "closed" in r.get_json()["error"]["details"]["date"]


def test_date_too_far_ahead_rejected(client, open_date):
    from datetime import timedelta
    r = post(client, valid_payload(open_date, date=(open_date + timedelta(days=200)).isoformat()))
    assert r.status_code == 422 and "ahead" in r.get_json()["error"]["details"]["date"]


def test_non_json_body_rejected(client):
    r = client.post("/api/reservations", data="not json", content_type="text/plain")
    assert r.status_code == 400 and r.get_json()["error"]["code"] == "invalid_json"


def test_capacity_limit_returns_409(client, open_date, app):
    limit = app.extensions["restaurant_data"].reservation_rules["max_parties_per_slot"]
    for _ in range(limit):
        assert post(client, valid_payload(open_date)).status_code == 201
    r = post(client, valid_payload(open_date))
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "slot_unavailable"
    assert post(client, valid_payload(open_date, time="20:00")).status_code == 201


# ---- admin endpoints ----
def test_admin_endpoints_require_auth(client, open_date):
    rid = post(client, valid_payload(open_date)).get_json()["data"]["id"]
    for method, url in [("get", "/api/reservations"), ("get", f"/api/reservations/{rid}"),
                        ("patch", f"/api/reservations/{rid}"), ("delete", f"/api/reservations/{rid}"),
                        ("get", "/api/reservations/stats")]:
        r = getattr(client, method)(url)
        assert r.status_code == 401, (method, url)
        assert r.get_json()["error"]["code"] == "unauthorized"


def test_wrong_api_key_rejected(client):
    r = client.get("/api/reservations", headers={"Authorization": "Bearer wrong"})
    assert r.status_code == 401


def test_list_and_filter(client, admin_headers, open_date):
    post(client, valid_payload(open_date, name="Zed Zaki"))
    post(client, valid_payload(open_date, name="Mona Ali", time="20:00"))
    body = client.get("/api/reservations", headers=admin_headers).get_json()["data"]
    assert body["total"] == 2 and body["items"][0]["phone"]  # admins see personal data
    assert [i["time"] for i in body["items"]] == ["19:00", "20:00"]
    q = client.get("/api/reservations?q=mona", headers=admin_headers).get_json()["data"]
    assert q["total"] == 1 and q["items"][0]["name"] == "Mona Ali"
    assert client.get("/api/reservations?status=confirmed", headers=admin_headers).get_json()["data"]["total"] == 0
    assert client.get("/api/reservations?status=bogus", headers=admin_headers).status_code == 422
    assert client.get(f"/api/reservations?date={open_date.isoformat()}", headers=admin_headers).get_json()["data"]["total"] == 2


def test_get_one_and_404(client, admin_headers, open_date):
    rid = post(client, valid_payload(open_date)).get_json()["data"]["id"]
    r = client.get(f"/api/reservations/{rid}", headers=admin_headers)
    assert r.status_code == 200 and r.get_json()["data"]["name"] == "Amira Hassan"
    assert client.get("/api/reservations/9999", headers=admin_headers).status_code == 404


def test_status_workflow(client, admin_headers, open_date):
    rid = post(client, valid_payload(open_date)).get_json()["data"]["id"]
    url = f"/api/reservations/{rid}"
    assert client.patch(url, json={"status": "completed"}, headers=admin_headers).status_code == 409  # skip a step
    assert client.patch(url, json={"status": "confirmed"}, headers=admin_headers).get_json()["data"]["status"] == "confirmed"
    assert client.patch(url, json={"status": "completed"}, headers=admin_headers).get_json()["data"]["status"] == "completed"
    assert client.patch(url, json={"status": "cancelled"}, headers=admin_headers).status_code == 409
    assert client.patch(url, json={"status": "weird"}, headers=admin_headers).status_code == 422
    assert client.patch(url, json={}, headers=admin_headers).status_code == 422
    assert client.patch(url, json={"id": 5}, headers=admin_headers).status_code == 422


def test_patch_edit_details_revalidated(client, admin_headers, open_date):
    rid = post(client, valid_payload(open_date)).get_json()["data"]["id"]
    url = f"/api/reservations/{rid}"
    ok = client.patch(url, json={"guests": 6, "time": "19:30"}, headers=admin_headers)
    assert ok.status_code == 200 and ok.get_json()["data"]["guests"] == 6 and ok.get_json()["data"]["time"] == "19:30"
    assert client.patch(url, json={"guests": 99}, headers=admin_headers).status_code == 422
    assert client.patch(url, json={"time": "03:00"}, headers=admin_headers).status_code == 422


def test_delete_cancels(client, admin_headers, open_date):
    rid = post(client, valid_payload(open_date)).get_json()["data"]["id"]
    r = client.delete(f"/api/reservations/{rid}", headers=admin_headers)
    assert r.status_code == 200 and r.get_json()["data"]["status"] == "cancelled"
    assert client.delete(f"/api/reservations/{rid}", headers=admin_headers).status_code == 200  # idempotent
    assert client.patch(f"/api/reservations/{rid}", json={"guests": 2}, headers=admin_headers).status_code == 409
    assert client.delete("/api/reservations/9999", headers=admin_headers).status_code == 404


def test_cancelled_reservation_frees_slot(client, admin_headers, open_date, app):
    limit = app.extensions["restaurant_data"].reservation_rules["max_parties_per_slot"]
    ids = [post(client, valid_payload(open_date)).get_json()["data"]["id"] for _ in range(limit)]
    client.delete(f"/api/reservations/{ids[0]}", headers=admin_headers)
    assert post(client, valid_payload(open_date)).status_code == 201


def test_stats(client, admin_headers, open_date):
    post(client, valid_payload(open_date))
    s = client.get("/api/reservations/stats", headers=admin_headers).get_json()["data"]
    assert s["total"] == 1 and s["by_status"]["pending"] == 1
