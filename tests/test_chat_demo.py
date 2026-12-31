import pytest

from app.extensions import db
from app.models import Reservation


def chat(client, message, session_id=None):
    r = client.post("/api/chat", json={"message": message, "session_id": session_id})
    assert r.status_code == 200, r.get_json()
    return r.get_json()["data"]


def test_greeting_and_demo_mode_flag(client):
    d = chat(client, "Hello!")
    assert d["mode"] == "demo" and "Tide & Table" in d["reply"]
    assert len(d["session_id"]) == 32 and d["suggestions"]


def test_opening_hours_from_knowledge_base(client):
    d = chat(client, "What are your opening hours?")
    assert "Monday: closed" in d["reply"] and "Friday: 12:00 to 23:00" in d["reply"]


@pytest.mark.parametrize("msg,fragment", [
    ("Where are you located?", "14 Harbor Lane"),
    ("What's your phone number?", "+1 (555) 010-2040"),
    ("Do you deliver?", "$4.00"),
    ("Can I pay with Apple Pay?", "Apple Pay"),
    ("Is there parking nearby?", "car park"),
    ("Do you allow dogs?", "terrace"),
    ("What is your reservation policy?", "15 minutes"),
])
def test_faq_and_info_answers(client, msg, fragment):
    assert fragment in chat(client, msg)["reply"]


def test_unrelated_question_redirected(client):
    d = chat(client, "Who won the football match yesterday?")
    assert "only help with Tide & Table" in d["reply"] and d["cards"] == []


def test_item_price_lookup(client):
    d = chat(client, "How much is the Grilled Sea Bass?")
    assert "29.00" in d["reply"]


def test_unavailable_item_flagged_and_not_carded(client):
    d = chat(client, "Tell me about the Lobster Roll")
    assert "unavailable" in d["reply"] and d["cards"] == []


def test_vegan_budget_recommendations_respect_filters(client, app):
    d = chat(client, "Recommend something vegan under $10")
    assert d["cards"], "expected at least one recommendation"
    for c in d["cards"]:
        assert "vegan" in c["tags"] and c["price"] <= 10 and c["available"]


def test_recommendations_never_invent_items(client, app):
    from app.services.menu import all_items
    real = {i["name"]: i["price"] for i in all_items(app.extensions["restaurant_data"], include_unavailable=True)}
    for q in ["suggest a main", "I want seafood", "something spicy", "dessert ideas", "gluten free starters", "pasta please"]:
        for c in chat(client, q)["cards"]:
            assert real[c["name"]] == c["price"]


def test_no_match_says_so(client):
    d = chat(client, "recommend a vegan main under $5")
    assert d["cards"] == [] and "couldn't find" in d["reply"]


def test_message_validation(client):
    assert client.post("/api/chat", json={}).status_code == 422
    assert client.post("/api/chat", json={"message": "   "}).status_code == 422
    assert client.post("/api/chat", json={"message": "x" * 1001}).status_code == 422
    assert client.post("/api/chat", json={"message": "hi", "session_id": "bad id!"}).status_code == 422
    assert client.post("/api/chat", data="nope", content_type="text/plain").status_code == 400


def test_full_reservation_conversation_saves_pending_reservation(client, open_date):
    sid = chat(client, "I'd like to book a table")["session_id"]
    d = chat(client, open_date.isoformat(), sid); assert "time" in d["reply"].lower()
    d = chat(client, "7pm", sid); assert "guests" in d["reply"].lower()
    d = chat(client, "4", sid); assert "name" in d["reply"].lower()
    d = chat(client, "Amira Hassan", sid); assert "phone" in d["reply"].lower()
    d = chat(client, "+1 555 123 4567", sid); assert "special requests" in d["reply"].lower()
    d = chat(client, "Window table please", sid)
    assert "Please check your request" in d["reply"] and Reservation.query.count() == 0  # nothing saved before consent
    d = chat(client, "yes", sid)
    assert d["reservation"]["status"] == "pending"
    assert "pending" in d["reply"] and "guaranteed" in d["reply"]
    assert "confirmed your" not in d["reply"].lower()
    r = Reservation.query.one()
    assert (r.name, r.phone, r.guests, r.reservation_time, r.source) == ("Amira Hassan", "+15551234567", 4, "19:00", "chat")
    assert r.special_requests == "Window table please"


def test_all_details_in_one_message(client, open_date):
    sid = chat(client, f"Book a table for 2 on {open_date.isoformat()} at 7pm, my name is Sam Lee, phone 555-222-3333")["session_id"]
    d = chat(client, "no", sid)  # special requests
    assert "Please check your request" in d["reply"] and "Sam Lee" in d["reply"]
    d = chat(client, "yes", sid)
    assert Reservation.query.one().guests == 2 and d["reservation"]["id"]


def test_invalid_details_are_rejected_and_reasked(client, closed_date):
    sid = chat(client, "book a table")["session_id"]
    d = chat(client, closed_date.isoformat(), sid)
    assert "closed" in d["reply"] and "date" in d["reply"].lower()
    d = chat(client, "yesterday at 7pm", sid)
    assert Reservation.query.count() == 0


def test_too_many_guests_reasked(client, open_date):
    sid = chat(client, f"book for 20 people on {open_date.isoformat()} at 7pm")["session_id"]
    d = chat(client, "99", sid)
    assert "between 1 and 10" in d["reply"]


def test_cancel_mid_flow_saves_nothing(client, open_date):
    sid = chat(client, f"book a table on {open_date.isoformat()}")["session_id"]
    d = chat(client, "cancel", sid)
    assert "Nothing was saved" in d["reply"] and Reservation.query.count() == 0
    assert "only help" in chat(client, "what is the capital of France", sid)["reply"]  # flow ended


def test_declining_final_confirmation_saves_nothing(client, open_date):
    sid = chat(client, f"book for 2 on {open_date.isoformat()} at 7pm my name is Sam Lee phone 5552223333")["session_id"]
    chat(client, "none", sid)
    d = chat(client, "no", sid)
    assert "haven't saved anything" in d["reply"] and Reservation.query.count() == 0


def test_fully_booked_slot_asks_for_other_time(client, open_date, app):
    from conftest import valid_payload
    limit = app.extensions["restaurant_data"].reservation_rules["max_parties_per_slot"]
    for _ in range(limit):
        client.post("/api/reservations", json=valid_payload(open_date))
    sid = chat(client, f"book for 2 on {open_date.isoformat()} at 7pm my name is Sam Lee phone 5552223333")["session_id"]
    chat(client, "no", sid)
    d = chat(client, "yes", sid)
    assert "fully booked" in d["reply"] and d["reservation"] is None
    assert Reservation.query.count() == limit


def test_sessions_are_isolated(client, open_date):
    a = chat(client, "book a table")["session_id"]
    b = chat(client, "hello")["session_id"]
    assert a != b and "only help" not in chat(client, "hi again", b)["reply"]
    assert "date" in chat(client, "hmm", a)["reply"].lower()


def test_phone_and_name_not_written_to_logs(client, open_date, caplog):
    import logging
    caplog.set_level(logging.DEBUG)
    sid = chat(client, f"book for 2 on {open_date.isoformat()} at 7pm my name is Zelda Fitzgerald phone 5559998888")["session_id"]
    chat(client, "no", sid); chat(client, "yes", sid)
    log_text = caplog.text
    assert "Reservation 1 created" in log_text
    assert "Zelda" not in log_text and "5559998888" not in log_text
