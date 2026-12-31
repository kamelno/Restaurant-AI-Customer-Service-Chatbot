"""Database models."""
import json
from datetime import datetime, timezone

from .extensions import db


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Reservation(db.Model):
    __tablename__ = "reservations"

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(80), nullable=False)
    phone = db.Column(db.String(32), nullable=False)
    reservation_date = db.Column(db.Date, nullable=False, index=True)
    reservation_time = db.Column(db.String(5), nullable=False)  # "HH:MM", restaurant local time
    guests = db.Column(db.Integer, nullable=False)
    special_requests = db.Column(db.String(300), nullable=True)
    status = db.Column(db.String(16), nullable=False, default="pending", index=True)
    source = db.Column(db.String(16), nullable=False, default="api")
    created_at = db.Column(db.DateTime(timezone=True), default=_utcnow)
    updated_at = db.Column(db.DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    def to_dict(self) -> dict:
        """Full record. Contains personal data: admin use only."""
        return {
            "id": self.id,
            "name": self.name,
            "phone": self.phone,
            "date": self.reservation_date.isoformat(),
            "time": self.reservation_time,
            "guests": self.guests,
            "special_requests": self.special_requests or "",
            "status": self.status,
            "source": self.source,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }

    def to_public_dict(self) -> dict:
        """Safe to return to the person who just booked: no name or phone."""
        return {
            "id": self.id,
            "date": self.reservation_date.isoformat(),
            "time": self.reservation_time,
            "guests": self.guests,
            "status": self.status,
        }


class ChatSession(db.Model):
    """Conversation history and in-progress reservation draft for one browser session."""

    __tablename__ = "chat_sessions"

    id = db.Column(db.String(64), primary_key=True)
    history_json = db.Column(db.Text, nullable=False, default="[]")
    draft_json = db.Column(db.Text, nullable=False, default="{}")
    updated_at = db.Column(db.DateTime(timezone=True), default=_utcnow, onupdate=_utcnow)

    @property
    def history(self) -> list:
        return json.loads(self.history_json or "[]")

    @history.setter
    def history(self, value: list) -> None:
        self.history_json = json.dumps(value)

    @property
    def draft(self) -> dict:
        return json.loads(self.draft_json or "{}")

    @draft.setter
    def draft(self, value: dict) -> None:
        self.draft_json = json.dumps(value)
