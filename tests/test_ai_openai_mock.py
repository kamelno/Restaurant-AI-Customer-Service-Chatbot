"""OpenAI integration tests with a fake client (the real API is never called)."""
import pytest
from helpers import FakeClient, text_reply, tool_reply

from app.models import Reservation
from app.services.ai import OpenAIService


@pytest.fixture()
def use_client(app):
    def _use(*responses):
        fake = FakeClient(*responses)
        app.extensions["ai_service"] = OpenAIService("", "test-model", client=fake)
        return fake
    return _use


def chat(client, message, sid=None):
    r = client.post("/api/chat", json={"message": message, "session_id": sid})
    assert r.status_code == 200
    return r.get_json()["data"]


def test_plain_reply_uses_openai_mode(client, use_client):
    fake = use_client(text_reply("We open at noon."))
    d = chat(client, "when do you open?")
    assert d["mode"] == "openai" and d["reply"] == "We open at noon."
    call = fake.calls[0]
    assert call["model"] == "test-model"
    system = call["messages"][0]["content"]
    assert "Grilled Sea Bass" in system and "14 Harbor Lane" in system and "NEVER say a table is confirmed" in system
    assert {t["function"]["name"] for t in call["tools"]} == {"search_menu", "create_reservation"}
    assert client.get("/api/health").get_json()["data"]["ai_mode"] == "openai"


def test_conversation_context_is_sent(client, use_client):
    fake = use_client(text_reply("Hi!"), text_reply("It is vegan."))
    sid = chat(client, "hello")["session_id"]
    chat(client, "is the sorbet vegan?", sid)
    roles = [m["role"] for m in fake.calls[1]["messages"]]
    assert roles == ["system", "user", "assistant", "user"]


def test_menu_tool_returns_real_items_as_cards(client, use_client):
    fake = use_client(tool_reply(("search_menu", {"dietary": ["vegan"], "max_price": 10})), text_reply("Try the Lemon Sorbet."))
    d = chat(client, "vegan dessert under 10?")
    assert d["mode"] == "openai" and [c["name"] for c in d["cards"]] == ["Fresh Lemonade", "Sparkling Elderflower", "Lemon Sorbet"]
    tool_msg = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"][0]
    assert "Lemon Sorbet" in tool_msg["content"] and "Lobster" not in tool_msg["content"]


def test_reservation_tool_saves_pending_and_reports_it(client, use_client, open_date):
    args = {"name": "Amira Hassan", "phone": "+1 555 123 4567", "date": open_date.isoformat(), "time": "19:00", "guests": 4}
    fake = use_client(tool_reply(("create_reservation", args)), text_reply("Submitted, pending confirmation."))
    d = chat(client, "yes, book it")
    assert d["reservation"]["status"] == "pending"
    r = Reservation.query.one()
    assert r.status == "pending" and r.source == "chat" and r.guests == 4
    tool_msg = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"][0]
    assert '"status": "pending"' in tool_msg["content"]


def test_reservation_tool_validation_failure_not_saved(client, use_client, closed_date):
    args = {"name": "Amira", "phone": "123", "date": closed_date.isoformat(), "time": "19:00", "guests": 40}
    fake = use_client(tool_reply(("create_reservation", args)), text_reply("Sorry, I need valid details."))
    d = chat(client, "book it")
    assert d["reservation"] is None and Reservation.query.count() == 0
    tool_msg = [m for m in fake.calls[1]["messages"] if m["role"] == "tool"][0]
    assert '"ok": false' in tool_msg["content"] and "phone" in tool_msg["content"] and "date" in tool_msg["content"]


def test_malformed_and_unknown_tool_calls_are_handled(client, use_client):
    use_client(tool_reply(("create_reservation", "{not json"), ("drop_database", {})), text_reply("Sorry, something went wrong."))
    d = chat(client, "book")
    assert d["mode"] == "openai" and Reservation.query.count() == 0


@pytest.mark.parametrize("failure", [RuntimeError("network down"), TimeoutError("slow"), text_reply("")])
def test_openai_failure_falls_back_to_demo(client, use_client, failure):
    use_client(failure)
    d = chat(client, "What are your opening hours?")
    assert d["mode"] == "fallback" and "temporarily unavailable" in d["reply"] and "Friday" in d["reply"]


def test_endless_tool_loop_is_stopped(client, use_client):
    use_client(*[tool_reply(("search_menu", {})) for _ in range(6)])
    assert chat(client, "hi")["mode"] == "fallback"


def test_service_without_key_is_disabled_and_never_builds_client(app):
    svc = OpenAIService("", "m")
    assert svc.enabled is False and svc._client is None


def test_real_client_construction_uses_key_and_timeout(monkeypatch):
    captured = {}

    class Dummy:
        def __init__(self, **kw):
            captured.update(kw)

    import openai
    monkeypatch.setattr(openai, "OpenAI", Dummy)
    svc = OpenAIService("sk-test-123", "m", timeout=7)
    assert svc.enabled and svc.client is not None
    assert captured == {"api_key": "sk-test-123", "timeout": 7}
