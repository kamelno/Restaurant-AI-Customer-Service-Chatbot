"""Rule-based assistant used in demo mode and as the fallback when OpenAI is unavailable.

It is deliberately simple and deterministic: keyword intents, menu filtering, and a
slot-filling reservation flow. It only ever states facts from the restaurant data file.
"""
import logging
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Optional

from . import menu as menu_service
from . import reservations as res_service
from .knowledge import DAY_NAMES, RestaurantData

log = logging.getLogger(__name__)

WEEKDAYS = {n.lower(): i for i, n in enumerate(DAY_NAMES)}
WEEKDAYS.update({n.lower()[:3]: i for i, n in enumerate(DAY_NAMES)})
MONTHS = {m: i + 1 for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"])}
MONTHS.update({k[:3]: v for k, v in list(MONTHS.items())})
NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                "seven": 7, "eight": 8, "nine": 9, "ten": 10, "a couple": 2}
FIELD_ORDER = ["date", "time", "guests", "name", "phone", "special_requests"]
ABORT = re.compile(r"\b(cancel|stop|never ?mind|forget it|abort|start over)\b", re.I)
YES = re.compile(r"^\s*(yes|yep|yeah|y|confirm|correct|ok|okay|sure|submit|book it|that'?s right)\b", re.I)
NO = re.compile(r"^\s*(no|nope|n|not really|none|nothing|no thanks)\b", re.I)


@dataclass
class DemoReply:
    reply: str
    cards: list = field(default_factory=list)
    suggestions: list = field(default_factory=list)
    reservation: Optional[dict] = None


# ---------- parsing helpers ----------
def parse_date(text: str, today: date) -> Optional[date]:
    t = text.lower()
    m = re.search(r"\b(\d{4})-(\d{2})-(\d{2})\b", t)
    if m:
        try:
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return None
    if re.search(r"\b(today|tonight|this evening)\b", t):
        return today
    if re.search(r"\btomorrow\b", t):
        return today + timedelta(days=1)
    months = "|".join(sorted(MONTHS, key=len, reverse=True))
    for pat, order in ((rf"\b({months})\.? (\d{{1,2}})(?:st|nd|rd|th)?\b", "md"),
                       (rf"\b(\d{{1,2}})(?:st|nd|rd|th)? (?:of )?({months})\b", "dm")):
        m = re.search(pat, t)
        if m:
            mon, day = (m.group(1), m.group(2)) if order == "md" else (m.group(2), m.group(1))
            try:
                d = date(today.year, MONTHS[mon], int(day))
                return d if d >= today else date(today.year + 1, MONTHS[mon], int(day))
            except ValueError:
                return None
    m = re.search(r"\b(" + "|".join(sorted(WEEKDAYS, key=len, reverse=True)) + r")\b", t)
    if m:
        delta = (WEEKDAYS[m.group(1)] - today.weekday()) % 7
        return today + timedelta(days=delta)
    return None


def parse_time(text: str) -> Optional[str]:
    t = text.lower()
    if re.search(r"\bnoon\b", t):
        return "12:00"
    m = re.search(r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm|a\.m\.|p\.m\.)", t)
    if m:
        h, mi = int(m.group(1)), int(m.group(2) or 0)
        pm = m.group(3).startswith("p")
        if not 1 <= h <= 12:
            return None
        h = h % 12 + (12 if pm else 0)
        return f"{h:02d}:{mi:02d}"
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", t)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    m = re.search(r"\bat (\d{1,2})\b(?!\s*(?:people|guests|persons))", t)
    if m and 1 <= int(m.group(1)) <= 12:
        h = int(m.group(1))
        return f"{(h + 12 if h < 11 else h):02d}:00"  # "at 7" in a restaurant context means evening
    return None


def parse_guests(text: str, bare_ok: bool) -> Optional[int]:
    t = text.lower()
    m = re.search(r"\b(?:for|party of|table for|of)\s+(\d{1,2})\b(?!\s*(?::|am|pm))", t)
    if not m:
        m = re.search(r"\b(\d{1,2})\s*(?:people|guests|persons|pax|adults|of us)\b", t)
    if m:
        return int(m.group(1))
    for word, n in NUMBER_WORDS.items():
        if re.search(rf"\b(?:for|party of|table for)?\s*{word}\b\s*(?:people|guests|persons|of us)?", t) and (
            bare_ok or re.search(rf"\b{word}\s+(people|guests|persons|of us)\b|\b(for|party of)\s+{word}\b", t)
        ):
            return n
    if bare_ok:
        m = re.fullmatch(r"\s*(\d{1,2})\s*[.!]?\s*", t)
        if m:
            return int(m.group(1))
    return None


def parse_phone(text: str) -> Optional[str]:
    cleaned = re.sub(r"\b\d{4}-\d{2}-\d{2}\b", " ", text)
    m = re.search(r"\+?\d[\d\s\-().]{5,}\d", cleaned)
    return res_service.normalize_phone(m.group(0)) if m else None


def parse_name(text: str) -> Optional[str]:
    m = re.search(r"(?:my name is|name is|i am|i'm|this is|under|name:)\s+([A-Za-z][A-Za-z '\-]{1,60})", text, re.I)
    if m:
        return re.split(r"\b(?:and|my|phone|tel|number|for|at|on)\b", m.group(1), maxsplit=1, flags=re.I)[0].strip().title() or None
    return None


# ---------- engine ----------
class DemoEngine:
    def __init__(self, data: RestaurantData) -> None:
        self.data = data

    # public entry point
    def respond(self, message: str, draft: dict) -> DemoReply:
        """Mutates `draft` (the persisted reservation-in-progress)."""
        text = message.strip()
        if draft.get("active"):
            return self._continue_reservation(text, draft)
        low = text.lower()
        intent = self._detect_intent(low)
        handler = getattr(self, f"_intent_{intent}")
        return handler(text, draft)

    # ----- intents -----
    def _detect_intent(self, low: str) -> str:
        def has(*words):
            return any(re.search(rf"\b{w}", low) for w in words)

        if has("book", "reserve", "reservation", "table for", "booking"):
            if has("policy", "policies", "deposit", "hold", "late"):
                return "reservation_policy"
            return "reservation_start"
        if has("hello", "hi\\b", "hey", "good morning", "good evening", "good afternoon", "greetings"):
            return "greeting"
        if has("thank", "thanks", "cheers"):
            return "thanks"
        if has("bye", "goodbye", "see you"):
            return "goodbye"
        # Diet and budget questions are best answered with real menu items, not a generic FAQ
        # (allergy questions still go to the FAQ, which tells people to talk to staff).
        if has("vegetarian", "vegan", "gluten", "recommend", "suggest", r"under \$?\d", "budget") and not has("allerg", "celiac"):
            return "recommend"
        faq_hit = self._match_faq(low)
        if faq_hit:
            return "faq"
        if has("hours", "open", "close", "closing", "when are you", "what time do you"):
            return "hours"
        if has("where", "address", "location", "directions", "find you"):
            return "location"
        if has("phone", "call", "contact", "email", "number"):
            return "contact"
        if has("deliver", "takeaway", "take-away", "take out", "takeout", "order online"):
            return "delivery"
        if has("pay", "card", "cash", "visa", "mastercard", "apple pay", "google pay"):
            return "payment"
        if menu_service.find_item_by_name(self.data, low):
            return "item"
        if has("recommend", "suggest", "vegetarian", "vegan", "gluten", "spicy", "cheap", "budget",
               "under", "hungry", "craving", "i want", "i'd like", "i would like", "dessert", "starter",
               "appetizer", "main", "drink", "seafood", "fish", "meat", "pasta", "best", "popular"):
            return "recommend"
        if has("menu", "price", "prices", "cost", "how much", "dish", "dishes", "eat", "food", "serve"):
            return "menu"
        return "unrelated"

    def _suggestions(self, kind: str = "default") -> list:
        if kind == "reservation":
            return ["Cancel booking"]
        return ["Book a table", "Show the menu", "Vegetarian options", "Opening hours"]

    def _intent_greeting(self, text, draft):
        return DemoReply(f"Hello! Welcome to {self.data.name}. I can answer questions, suggest dishes, or request a table for you. What would you like to do?",
                         suggestions=self._suggestions())

    def _intent_thanks(self, text, draft):
        return DemoReply("You're welcome! Anything else I can help with?", suggestions=self._suggestions())

    def _intent_goodbye(self, text, draft):
        return DemoReply(f"Thanks for chatting. We hope to see you at {self.data.name} soon!")

    def _intent_hours(self, text, draft):
        return DemoReply("Our opening hours:\n" + self.data.hours_text(), suggestions=["Book a table", "Where are you?"])

    def _intent_location(self, text, draft):
        return DemoReply(self.data.location_text(), suggestions=["Opening hours", "Is there parking?"])

    def _intent_contact(self, text, draft):
        return DemoReply(self.data.contact_text(), suggestions=self._suggestions())

    def _intent_delivery(self, text, draft):
        return DemoReply(self.data.delivery["summary"], suggestions=["Payment methods", "Show the menu"])

    def _intent_payment(self, text, draft):
        return DemoReply(self.data.payment_text(), suggestions=self._suggestions())

    def _intent_reservation_policy(self, text, draft):
        return DemoReply(self.data.reservation_rules["policy"], suggestions=["Book a table"])

    def _match_faq(self, low: str):
        best, best_score = None, 0
        for f in self.data.faq:
            score = sum(1 for k in f["keywords"] if re.search(rf"\b{re.escape(k)}\b", low))
            if score > best_score:
                best, best_score = f, score
        return best

    def _intent_faq(self, text, draft):
        f = self._match_faq(text.lower())
        return DemoReply(f["answer"], suggestions=self._suggestions())

    def _intent_item(self, text, draft):
        item = menu_service.find_item_by_name(self.data, text.lower())
        status = "" if item["available"] else " It is currently unavailable."
        return DemoReply(f"{item['name']} is {item['price']:.2f} {self.data.currency}. {item['description']}{status}",
                         cards=[item] if item["available"] else [], suggestions=self._suggestions())

    def _intent_menu(self, text, draft):
        lines = []
        for cat in menu_service.get_menu(self.data):
            lines.append(f"{cat['category']}: " + ", ".join(f"{i['name']} ({i['price']:.2f})" for i in cat["items"]))
        return DemoReply(f"Here is our current menu in {self.data.currency}:\n" + "\n".join(lines),
                         suggestions=["Vegetarian options", "Something under 15", "Recommend a main"])

    def _intent_recommend(self, text, draft):
        low = text.lower()
        dietary = []
        if "vegan" in low: dietary.append("vegan")
        if re.search(r"vegetarian|veggie", low): dietary.append("vegetarian")
        if re.search(r"gluten[- ]free|celiac|coeliac", low): dietary.append("gluten_free")
        m = re.search(r"(?:under|below|less than|max(?:imum)?|up to|budget(?: of)?|within)\s*\$?(\d+(?:\.\d+)?)", low)
        max_price = float(m.group(1)) if m else None
        category = None
        for word in ("starter", "appetizer", "main", "entree", "dessert", "drink"):
            if re.search(rf"\b{word}s?\b", low):
                category = word
                break
        exclude_nuts = bool(re.search(r"nut[- ]free|no nuts|without nuts|nut allergy", low))
        items = menu_service.search(self.data, query=low, max_price=max_price, dietary=dietary,
                                    category=category, exclude_nuts=exclude_nuts, limit=3)
        if not items:
            return DemoReply("I couldn't find an available dish matching all of that. Try a different budget or category, or ask to see the full menu.",
                             suggestions=["Show the menu", "Vegetarian options"])
        extra = " Dietary tags come from our menu data; please confirm serious allergies with staff." if (dietary or exclude_nuts) else ""
        return DemoReply("Here are my suggestions from our menu:" + extra, cards=items,
                         suggestions=["Book a table", "Show the menu"])

    def _intent_unrelated(self, text, draft):
        return DemoReply(f"I can only help with {self.data.name}: our menu, opening hours, delivery, and table reservations. What would you like to know?",
                         suggestions=self._suggestions())

    # ----- reservation flow -----
    def _intent_reservation_start(self, text, draft):
        draft.clear()
        draft.update({"active": True, "awaiting": None, "values": {}})
        reply = self._absorb(text, draft)
        return reply

    def _continue_reservation(self, text: str, draft: dict) -> DemoReply:
        if ABORT.search(text):
            draft.clear()
            return DemoReply("No problem, I've cancelled that booking. Nothing was saved. Anything else I can help with?", suggestions=self._suggestions())
        if draft.get("awaiting") == "confirm":
            if YES.match(text):
                return self._submit(draft)
            if NO.match(text):
                draft.clear()
                return DemoReply("Okay, I haven't saved anything. Say 'book a table' to start again, or ask me anything else.", suggestions=self._suggestions())
            return DemoReply("Please reply 'yes' to submit this request, or 'no' to cancel.\n\n" + self._summary(draft["values"]),
                             suggestions=["Yes, submit", "No, cancel"])
        return self._absorb(text, draft)

    def _absorb(self, text: str, draft: dict) -> DemoReply:
        values = draft["values"]
        awaiting = draft.get("awaiting")
        now = self.data.local_now()
        found = {}
        # Targeted answer for the field we asked about
        if awaiting == "name":
            plain = re.fullmatch(r"[A-Za-z][A-Za-z '\-]{1,60}", text.strip()) and not (YES.match(text) or NO.match(text))
            found["name"] = parse_name(text) or (text.strip().title() if plain else None)
        elif awaiting == "phone":
            found["phone"] = parse_phone(text)
        elif awaiting == "special_requests":
            found["special_requests"] = "" if NO.match(text) else text.strip()
        elif awaiting == "guests":
            found["guests"] = parse_guests(text, bare_ok=True)
        # General extraction (users often give several details at once)
        d = parse_date(text, now.date())
        if d and awaiting != "special_requests": found.setdefault("date", d.isoformat())
        t = parse_time(text)
        if t and awaiting not in ("special_requests", "phone"): found.setdefault("time", t)
        g = parse_guests(text, bare_ok=False)
        if g and awaiting not in ("special_requests",): found.setdefault("guests", g)
        n = parse_name(text)
        if n and awaiting != "special_requests": found.setdefault("name", n)
        p = parse_phone(text) if awaiting != "special_requests" else None
        if p: found.setdefault("phone", p)

        candidate = {**values, **{k: v for k, v in found.items() if v is not None and k != "special_requests"}}
        if found.get("special_requests") is not None:
            candidate["special_requests"] = found["special_requests"]
        check = res_service.validate_fields(
            {k: v for k, v in candidate.items() if k != "special_requests" or v},
            self.data, now, require_all=False)
        problems = []
        for key, msg in check["errors"].items():
            problems.append(msg)
            candidate.pop(key, None)
        values.clear()
        values.update(candidate)
        if "date" in check["cleaned"]:
            values["date"] = check["cleaned"]["date"].isoformat()

        prefix = (" ".join(problems) + " ") if problems else ""
        for key in FIELD_ORDER:
            if key == "special_requests":
                if "special_requests" not in values and key != awaiting:
                    draft["awaiting"] = key
                    return DemoReply(prefix + self._question(key), suggestions=["No special requests", "Cancel booking"])
                continue
            if key not in values:
                draft["awaiting"] = key
                return DemoReply(prefix + self._question(key, values), suggestions=self._suggestions("reservation"))
        draft["awaiting"] = "confirm"
        return DemoReply(prefix + "Please check your request:\n" + self._summary(values) + "\n\nShall I submit it? (yes / no)",
                         suggestions=["Yes, submit", "No, cancel"])

    def _question(self, key: str, values: Optional[dict] = None) -> str:
        r = self.data.reservation_rules
        return {
            "date": "Happy to help with a table request. Which date would you like? (for example 'Friday' or '2026-12-20')",
            "time": "What time would you like? (for example 7pm or 19:30)",
            "guests": f"How many guests will there be? (1 to {r['max_party_size']})",
            "name": "What name should the booking be under?",
            "phone": "What phone number can we reach you on?",
            "special_requests": "Any special requests, such as allergies or a birthday? Say 'no' if none.",
        }[key]

    def _summary(self, v: dict) -> str:
        d = date.fromisoformat(v["date"])
        lines = [f"Name: {v['name']}", f"Phone: {v['phone']}",
                 f"Date: {DAY_NAMES[d.weekday()]} {v['date']}", f"Time: {v['time']}", f"Guests: {v['guests']}"]
        if v.get("special_requests"):
            lines.append(f"Requests: {v['special_requests']}")
        return "\n".join(lines)

    def _submit(self, draft: dict) -> DemoReply:
        values = dict(draft["values"])
        try:
            res = res_service.create_reservation(values, self.data, source="chat")
        except res_service.SlotUnavailable:
            draft["values"].pop("time", None)
            draft["awaiting"] = "time"
            return DemoReply("Sorry, that time is fully booked. What other time would you like?", suggestions=["Cancel booking"])
        except res_service.ReservationValidationError as e:
            for k in e.errors:
                draft["values"].pop(k, None)
            draft["awaiting"] = None
            reply = self._absorb("", draft)
            reply.reply = "Some details need fixing: " + " ".join(e.errors.values()) + " " + reply.reply
            return reply
        draft.clear()
        log.info("Reservation %s created via demo chat", res.id)
        return DemoReply(
            f"Your reservation request #{res.id} has been submitted for {res.reservation_date.isoformat()} at {res.reservation_time} "
            f"for {res.guests}. Its status is pending: our team will confirm it, so please don't treat the table as guaranteed until then.",
            reservation=res.to_public_dict(), suggestions=self._suggestions())
