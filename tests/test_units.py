from datetime import date

import pytest

from app.services import demo_engine as de
from app.services import reservations as rs

TODAY = date(2026, 12, 17)  # a Thursday


@pytest.mark.parametrize("text,expected", [
    ("tomorrow", date(2026, 12, 18)), ("today", TODAY), ("tonight", TODAY),
    ("this friday", date(2026, 12, 18)), ("on saturday", date(2026, 12, 19)), ("thursday", TODAY),
    ("2026-12-25", date(2026, 12, 25)), ("December 24", date(2026, 12, 24)), ("24th of december", date(2026, 12, 24)),
    ("jan 5", date(2027, 1, 5)), ("no date here", None), ("2026-13-45", None),
])
def test_parse_date(text, expected):
    assert de.parse_date(text, TODAY) == expected


@pytest.mark.parametrize("text,expected", [
    ("7pm", "19:00"), ("7:30 pm", "19:30"), ("12am", "00:00"), ("12pm", "12:00"), ("noon", "12:00"),
    ("19:45", "19:45"), ("at 8", "20:00"), ("hello", None), ("13pm", None),
])
def test_parse_time(text, expected):
    assert de.parse_time(text) == expected


@pytest.mark.parametrize("text,bare,expected", [
    ("for 4", False, 4), ("table for 2", False, 2), ("6 people", False, 6), ("party of 8", False, 8),
    ("4", True, 4), ("4", False, None), ("two of us", False, 2), ("at 7pm", False, None),
])
def test_parse_guests(text, bare, expected):
    assert de.parse_guests(text, bare) == expected


def test_phone_parsing_ignores_dates():
    assert de.parse_phone("call me on +1 (555) 123-4567") == "+15551234567"
    assert de.parse_phone("2026-12-25") is None


@pytest.mark.parametrize("raw,expected", [
    ("+44 20 7946 0958", "+442079460958"), ("555-123-4567", "5551234567"), ("12345", None),
    ("+1234567890123456", None), ("abc1234567", None), (None, None), (5551234567, None),
])
def test_normalize_phone(raw, expected):
    assert rs.normalize_phone(raw) == expected


def test_normalize_time():
    assert rs.normalize_time("9:00") == "09:00" and rs.normalize_time("24:00") is None and rs.normalize_time("9") is None


def test_same_day_booking_needs_notice(app):
    data = app.extensions["restaurant_data"]
    now = data.local_now().replace(hour=12, minute=0)
    # a Friday: open until 23:00 so only the notice rule can fail
    friday = next(d for d in (now.date().replace(day=1) + __import__("datetime").timedelta(days=i) for i in range(60))
                  if d.weekday() == 4 and d >= now.date())
    now = now.replace(year=friday.year, month=friday.month, day=friday.day)
    _, err = rs.validate_time("12:30", friday, data, now)
    assert "notice" in err
    ok, err = rs.validate_time("14:00", friday, data, now)
    assert ok == "14:00" and err is None
