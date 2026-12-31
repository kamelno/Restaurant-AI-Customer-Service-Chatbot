"""Restaurant knowledge base (info, hours, FAQ, policies) loaded from JSON."""
import json
from datetime import datetime, timezone
from pathlib import Path

from flask import current_app

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

DAY_KEYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_NAMES = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]


class RestaurantData:
    def __init__(self, path: str) -> None:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
        self.info = raw["restaurant"]
        self.hours = raw["hours"]
        self.delivery = raw["delivery"]
        self.payment_methods = raw["payment_methods"]
        self.reservation_rules = raw["reservations"]
        self.faq = raw.get("faq", [])
        self.menu = raw["menu"]

    @property
    def name(self) -> str:
        return self.info["name"]

    @property
    def currency(self) -> str:
        return self.info.get("currency", "USD")

    def local_now(self) -> datetime:
        """Current time in the restaurant's timezone (naive)."""
        try:
            tz = ZoneInfo(self.info.get("timezone", "UTC"))
            return datetime.now(tz).replace(tzinfo=None, second=0, microsecond=0)
        except Exception:
            return datetime.now(timezone.utc).replace(tzinfo=None, second=0, microsecond=0)

    def hours_for(self, weekday: int):
        return self.hours.get(DAY_KEYS[weekday])

    def hours_text(self) -> str:
        lines = []
        for i, key in enumerate(DAY_KEYS):
            h = self.hours.get(key)
            lines.append(f"{DAY_NAMES[i]}: " + (f"{h['open']} to {h['close']}" if h else "closed"))
        return "\n".join(lines)

    def location_text(self) -> str:
        return f"{self.name} is at {self.info['address']}."

    def contact_text(self) -> str:
        i = self.info
        return f"Phone: {i['phone']}\nEmail: {i['email']}\nWebsite: {i['website']}"

    def payment_text(self) -> str:
        return "We accept: " + ", ".join(self.payment_methods) + "."


def get_data() -> RestaurantData:
    return current_app.extensions["restaurant_data"]
