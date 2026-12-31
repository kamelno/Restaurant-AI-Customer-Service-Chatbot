"""Chat orchestration: session state, AI vs demo selection, graceful fallback."""
import logging
import re
import uuid
from typing import Optional

from ..extensions import db
from ..models import ChatSession
from .ai import AIUnavailable, get_ai
from .demo_engine import DemoEngine
from .knowledge import get_data

log = logging.getLogger(__name__)
MAX_MESSAGE_CHARS = 1000
MAX_HISTORY = 20
SESSION_ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")

DEFAULT_SUGGESTIONS = ["Book a table", "Show the menu", "Vegetarian options", "Opening hours"]


def valid_session_id(value: Optional[str]) -> bool:
    return bool(value) and bool(SESSION_ID_RE.match(value))


def handle_message(message: str, session_id: Optional[str]) -> dict:
    data, ai = get_data(), get_ai()
    session_id = session_id or uuid.uuid4().hex
    session = db.session.get(ChatSession, session_id)
    if session is None:
        session = ChatSession(id=session_id)
        db.session.add(session)

    history = session.history
    history.append({"role": "user", "content": message})
    draft = session.draft

    mode, cards, suggestions, reservation, reply = "demo", [], [], None, ""
    if ai.enabled and not draft.get("active"):
        try:
            result = ai.respond(history[-MAX_HISTORY:], data)
            reply, cards, reservation, mode = result.reply, result.cards, result.reservation, "openai"
            suggestions = DEFAULT_SUGGESTIONS if not reservation else []
        except AIUnavailable:
            mode = "fallback"
    elif ai.enabled:
        mode = "fallback"  # a demo reservation flow is mid-way: finish it consistently

    if mode != "openai":
        out = DemoEngine(data).respond(message, draft)
        reply, cards, suggestions, reservation = out.reply, out.cards, out.suggestions, out.reservation
        if mode == "fallback":
            reply = "(AI service temporarily unavailable, using basic mode.) " + reply

    history.append({"role": "assistant", "content": reply})
    session.history = history[-MAX_HISTORY:]
    session.draft = draft
    db.session.commit()
    return {
        "session_id": session_id, "reply": reply, "mode": mode, "cards": cards,
        "suggestions": suggestions, "reservation": reservation, "currency": data.currency,
    }
