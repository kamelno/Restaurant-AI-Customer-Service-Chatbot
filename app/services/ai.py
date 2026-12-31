"""OpenAI integration with server-side tool execution."""
import json
import logging
from typing import Optional

from flask import current_app

from . import menu as menu_service
from . import reservations as res_service
from .knowledge import RestaurantData
from .prompts import TOOLS, build_system_prompt

log = logging.getLogger(__name__)
MAX_TOOL_ROUNDS = 4


class AIUnavailable(Exception):
    """Raised when the OpenAI call fails, so the caller can fall back to demo mode."""


class AIResult:
    def __init__(self, reply: str, cards: list, reservation: Optional[dict]) -> None:
        self.reply, self.cards, self.reservation = reply, cards, reservation


class OpenAIService:
    def __init__(self, api_key: str, model: str, timeout: float = 20.0, client=None) -> None:
        self.model = model
        self.enabled = bool(api_key) or client is not None
        self._client = client
        self._api_key, self._timeout = api_key, timeout

    @property
    def client(self):
        if self._client is None:
            from openai import OpenAI  # imported lazily so demo mode never needs it
            self._client = OpenAI(api_key=self._api_key, timeout=self._timeout)
        return self._client

    def respond(self, history: list, data: RestaurantData) -> AIResult:
        """history: [{'role': 'user'|'assistant', 'content': str}, ...] ending with the user turn."""
        messages = [{"role": "system", "content": build_system_prompt(data, data.local_now())}] + history
        cards, reservation = [], None
        try:
            for _ in range(MAX_TOOL_ROUNDS):
                resp = self.client.chat.completions.create(
                    model=self.model, messages=messages, tools=TOOLS, temperature=0.3, max_tokens=500,
                )
                msg = resp.choices[0].message
                calls = getattr(msg, "tool_calls", None) or []
                if not calls:
                    text = (msg.content or "").strip()
                    if not text:
                        raise AIUnavailable("Empty model reply")
                    return AIResult(text, cards, reservation)
                messages.append({
                    "role": "assistant", "content": msg.content,
                    "tool_calls": [
                        {"id": c.id, "type": "function",
                         "function": {"name": c.function.name, "arguments": c.function.arguments}}
                        for c in calls
                    ],
                })
                for c in calls:
                    result, new_cards, new_res = self._run_tool(c.function.name, c.function.arguments, data)
                    if new_cards:
                        cards = new_cards
                    reservation = new_res or reservation
                    messages.append({"role": "tool", "tool_call_id": c.id, "content": json.dumps(result)})
            raise AIUnavailable("Too many tool rounds")
        except AIUnavailable:
            raise
        except Exception as exc:  # network, auth, rate limit, bad payloads...
            log.warning("OpenAI request failed: %s", type(exc).__name__)
            raise AIUnavailable(str(type(exc).__name__)) from exc

    def _run_tool(self, name: str, raw_args: str, data: RestaurantData):
        try:
            args = json.loads(raw_args or "{}")
            if not isinstance(args, dict):
                raise ValueError("arguments must be an object")
        except ValueError:
            return {"ok": False, "error": "Invalid tool arguments."}, None, None

        if name == "search_menu":
            try:
                limit = max(1, min(int(args.get("limit", 3)), 5))
                items = menu_service.search(
                    data, query=str(args.get("query", "")), max_price=args.get("max_price"),
                    dietary=args.get("dietary") or [], category=args.get("category"),
                    exclude_nuts=bool(args.get("exclude_nuts")), limit=limit,
                )
            except (TypeError, ValueError):
                return {"ok": False, "error": "Invalid search arguments."}, None, None
            return {"ok": True, "items": items, "currency": data.currency}, items, None

        if name == "create_reservation":
            try:
                res = res_service.create_reservation(args, data, source="chat")
            except res_service.ReservationValidationError as e:
                return {"ok": False, "errors": e.errors}, None, None
            except res_service.SlotUnavailable as e:
                return {"ok": False, "errors": {"time": str(e)}}, None, None
            log.info("Reservation %s created via AI chat", res.id)
            return (
                {"ok": True, "reservation_id": res.id, "status": res.status,
                 "note": "Submitted and pending confirmation by the restaurant team."},
                None, res.to_public_dict(),
            )
        return {"ok": False, "error": f"Unknown tool {name}"}, None, None


def build_ai_service(app) -> OpenAIService:
    cfg = app.config
    return OpenAIService(cfg["OPENAI_API_KEY"], cfg["OPENAI_MODEL"], cfg["OPENAI_TIMEOUT"])


def get_ai() -> OpenAIService:
    return current_app.extensions["ai_service"]
