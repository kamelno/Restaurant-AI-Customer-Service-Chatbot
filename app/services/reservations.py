"""Reservation validation and persistence. The single source of truth for booking rules."""
import re
from datetime import date, datetime, timedelta
from typing import Optional

from sqlalchemy import func

from ..extensions import db
from ..models import Reservation
from .knowledge import RestaurantData

STATUSES = ("pending", "confirmed", "cancelled", "completed", "no_show")
ACTIVE_STATUSES = ("pending", "confirmed")
TRANSITIONS = {
    "pending": {"confirmed", "cancelled"},
    "confirmed": {"completed", "cancelled", "no_show"},
    "cancelled": set(),
    "completed": set(),
    "no_show": set(),
}
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


class ReservationValidationError(Exception):
    def __init__(self, errors: dict) -> None:
        super().__init__("Invalid reservation data")
        self.errors = errors


class SlotUnavailable(Exception):
    pass


class InvalidTransition(Exception):
    pass


def normalize_phone(raw) -> Optional[str]:
    """Accept 7-15 digits with an optional leading +; return a cleaned string or None."""
    if not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not re.fullmatch(r"\+?[\d\s\-().]{7,25}", cleaned):
        return None
    digits = re.sub(r"\D", "", cleaned)
    if not 7 <= len(digits) <= 15:
        return None
    return ("+" if cleaned.startswith("+") else "") + digits


def normalize_time(raw) -> Optional[str]:
    if not isinstance(raw, str):
        return None
    m = _TIME_RE.match(raw.strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def _to_minutes(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _parse_date(raw) -> Optional[date]:
    if isinstance(raw, date):
        return raw
    if not isinstance(raw, str):
        return None
    try:
        return date.fromisoformat(raw.strip())
    except ValueError:
        return None


def validate_date(raw, data: RestaurantData, now: datetime) -> tuple:
    d = _parse_date(raw)
    if d is None:
        return None, "Date must be in YYYY-MM-DD format."
    rules = data.reservation_rules
    if d < now.date():
        return None, "That date is in the past."
    if d > now.date() + timedelta(days=rules["max_advance_days"]):
        return None, f"We take bookings up to {rules['max_advance_days']} days ahead."
    if data.hours_for(d.weekday()) is None:
        return None, "We are closed on that day."
    return d, None


def validate_time(raw, d: Optional[date], data: RestaurantData, now: datetime) -> tuple:
    t = normalize_time(raw)
    if t is None:
        return None, "Time must be in HH:MM (24-hour) format."
    rules = data.reservation_rules
    if _to_minutes(t) % rules["slot_minutes"] != 0:
        return None, f"Bookings start every {rules['slot_minutes']} minutes (for example 19:00 or 19:15)."
    if d is not None:
        hours = data.hours_for(d.weekday())
        if hours:
            last = _to_minutes(hours["close"]) - rules["last_seating_before_close_minutes"]
            if not _to_minutes(hours["open"]) <= _to_minutes(t) <= last:
                latest = f"{last // 60:02d}:{last % 60:02d}"
                return None, f"On that day we take bookings from {hours['open']} to {latest}."
        slot = datetime.combine(d, datetime.min.time()) + timedelta(minutes=_to_minutes(t))
        if slot < now + timedelta(minutes=rules["min_notice_minutes"]):
            return None, f"Bookings need at least {rules['min_notice_minutes']} minutes notice."
    return t, None


def validate_fields(payload: dict, data: RestaurantData, now: datetime, require_all: bool = True) -> dict:
    """Return (cleaned values, errors). Only keys present are checked unless require_all."""
    errors, cleaned = {}, {}
    required = ["name", "phone", "date", "time", "guests"]
    if require_all:
        for key in required:
            if payload.get(key) in (None, ""):
                errors[key] = "This field is required."

    if payload.get("name") not in (None, ""):
        name = payload["name"].strip() if isinstance(payload["name"], str) else ""
        if not 2 <= len(name) <= 80:
            errors["name"] = "Name must be 2 to 80 characters."
        else:
            cleaned["name"] = re.sub(r"\s+", " ", name)

    if payload.get("phone") not in (None, ""):
        phone = normalize_phone(payload["phone"])
        if phone is None:
            errors["phone"] = "Enter a valid phone number (7 to 15 digits)."
        else:
            cleaned["phone"] = phone

    if payload.get("guests") not in (None, ""):
        g = payload["guests"]
        max_party = data.reservation_rules["max_party_size"]
        if isinstance(g, bool) or not isinstance(g, int):
            try:
                g = int(str(g).strip())
            except ValueError:
                g = None
        if g is None or not 1 <= g <= max_party:
            errors["guests"] = f"Number of guests must be between 1 and {max_party}. For larger groups please call us."
        else:
            cleaned["guests"] = g

    d = None
    if payload.get("date") not in (None, ""):
        d, err = validate_date(payload["date"], data, now)
        if err:
            errors["date"] = err
        else:
            cleaned["date"] = d

    if payload.get("time") not in (None, ""):
        t, err = validate_time(payload["time"], d if "date" in cleaned else None, data, now)
        if err:
            errors["time"] = err
        else:
            cleaned["time"] = t

    sr = payload.get("special_requests")
    if sr not in (None, ""):
        if not isinstance(sr, str) or len(sr.strip()) > 300:
            errors["special_requests"] = "Special requests must be text of at most 300 characters."
        else:
            cleaned["special_requests"] = sr.strip()
    return {"cleaned": cleaned, "errors": errors}


def _slot_count(d: date, t: str, exclude_id: Optional[int] = None) -> int:
    q = db.session.query(func.count(Reservation.id)).filter(
        Reservation.reservation_date == d,
        Reservation.reservation_time == t,
        Reservation.status.in_(ACTIVE_STATUSES),
    )
    if exclude_id:
        q = q.filter(Reservation.id != exclude_id)
    return q.scalar() or 0


def create_reservation(payload: dict, data: RestaurantData, source: str = "api") -> Reservation:
    result = validate_fields(payload, data, data.local_now(), require_all=True)
    if result["errors"]:
        raise ReservationValidationError(result["errors"])
    c = result["cleaned"]
    if _slot_count(c["date"], c["time"]) >= data.reservation_rules["max_parties_per_slot"]:
        raise SlotUnavailable("That time is fully booked.")
    res = Reservation(
        name=c["name"], phone=c["phone"], reservation_date=c["date"],
        reservation_time=c["time"], guests=c["guests"],
        special_requests=c.get("special_requests"), status="pending", source=source,
    )
    db.session.add(res)
    db.session.commit()
    return res


def update_reservation(res: Reservation, payload: dict, data: RestaurantData) -> Reservation:
    """Apply a partial update. Status changes follow TRANSITIONS; other fields are re-validated."""
    allowed = {"status", "name", "phone", "date", "time", "guests", "special_requests"}
    unknown = set(payload) - allowed
    if unknown:
        raise ReservationValidationError({k: "Unknown or read-only field." for k in unknown})
    if not payload:
        raise ReservationValidationError({"_": "Provide at least one field to update."})

    errors = {}
    if "status" in payload:
        new = payload["status"]
        if new not in STATUSES:
            errors["status"] = f"Status must be one of: {', '.join(STATUSES)}."
        elif new != res.status and new not in TRANSITIONS[res.status]:
            raise InvalidTransition(f"Cannot change status from '{res.status}' to '{new}'.")

    editable = {k: v for k, v in payload.items() if k != "status"}
    merged = {
        "name": res.name, "phone": res.phone, "guests": res.guests,
        "date": res.reservation_date, "time": res.reservation_time,
    }
    merged.update(editable)
    if editable:
        if res.status not in ACTIVE_STATUSES:
            raise InvalidTransition(f"A {res.status} reservation can no longer be edited.")
        timing_changed = bool({"date", "time"} & set(editable))
        result = validate_fields(merged if timing_changed else editable, data, data.local_now(), require_all=False)
        errors.update(result["errors"])
        if not errors:
            c = result["cleaned"]
            d = c.get("date", res.reservation_date)
            t = c.get("time", res.reservation_time)
            if timing_changed and _slot_count(d, t, exclude_id=res.id) >= data.reservation_rules["max_parties_per_slot"]:
                raise SlotUnavailable("That time is fully booked.")
            if "name" in c: res.name = c["name"]
            if "phone" in c: res.phone = c["phone"]
            if "guests" in c: res.guests = c["guests"]
            if "date" in c: res.reservation_date = c["date"]
            if "time" in c: res.reservation_time = c["time"]
            if "special_requests" in editable: res.special_requests = c.get("special_requests", "")
    if errors:
        raise ReservationValidationError(errors)
    if "status" in payload:
        res.status = payload["status"]
    db.session.commit()
    return res


def cancel_reservation(res: Reservation) -> Reservation:
    if res.status == "cancelled":
        return res
    if "cancelled" not in TRANSITIONS[res.status]:
        raise InvalidTransition(f"A {res.status} reservation cannot be cancelled.")
    res.status = "cancelled"
    db.session.commit()
    return res


def list_reservations(status=None, date_str=None, q=None, page=1, per_page=25) -> dict:
    query = Reservation.query
    if status:
        query = query.filter(Reservation.status == status)
    if date_str:
        d = _parse_date(date_str)
        if d:
            query = query.filter(Reservation.reservation_date == d)
    if q:
        like = f"%{q.strip()}%"
        query = query.filter(Reservation.name.ilike(like) | Reservation.phone.ilike(like))
    query = query.order_by(Reservation.reservation_date.asc(), Reservation.reservation_time.asc(), Reservation.id.asc())
    total = query.count()
    items = query.offset((page - 1) * per_page).limit(per_page).all()
    return {"items": [r.to_dict() for r in items], "total": total, "page": page, "per_page": per_page}


def stats() -> dict:
    rows = db.session.query(Reservation.status, func.count(Reservation.id)).group_by(Reservation.status).all()
    counts = {s: 0 for s in STATUSES}
    counts.update({s: n for s, n in rows})
    return {"by_status": counts, "total": sum(counts.values())}
