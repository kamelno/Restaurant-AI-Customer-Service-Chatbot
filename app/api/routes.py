"""REST API blueprint."""
import logging

from flask import Blueprint, current_app, request
from sqlalchemy import text

from ..auth import admin_required
from ..extensions import db, limiter
from ..models import Reservation
from ..services import chat as chat_service
from ..services import menu as menu_service
from ..services import reservations as res_service
from ..services.ai import get_ai
from ..services.knowledge import get_data
from .responses import fail, ok

api = Blueprint("api", __name__, url_prefix="/api")
log = logging.getLogger(__name__)


def _json_body():
    body = request.get_json(silent=True)
    return body if isinstance(body, dict) else None


def _validation(e: res_service.ReservationValidationError):
    return fail("validation_error", "Some fields are invalid.", 422, e.errors)


@api.post("/chat")
@limiter.limit(lambda: current_app.config["CHAT_RATE_LIMIT"])
def chat():
    body = _json_body()
    if body is None:
        return fail("invalid_json", "Request body must be a JSON object.", 400)
    message = body.get("message")
    if not isinstance(message, str) or not message.strip():
        return fail("validation_error", "'message' is required.", 422, {"message": "Enter a message."})
    if len(message) > chat_service.MAX_MESSAGE_CHARS:
        return fail("validation_error", "Message too long.", 422,
                    {"message": f"Keep messages under {chat_service.MAX_MESSAGE_CHARS} characters."})
    session_id = body.get("session_id")
    if session_id is not None and not chat_service.valid_session_id(session_id):
        return fail("validation_error", "Invalid session_id.", 422,
                    {"session_id": "Use 8 to 64 letters, digits, '-' or '_'."})
    return ok(chat_service.handle_message(message.strip(), session_id))


@api.get("/menu")
def menu():
    data = get_data()
    include = request.args.get("include_unavailable", "").lower() in {"1", "true"}
    return ok({"restaurant": data.name, "currency": data.currency,
               "categories": menu_service.get_menu(data, include_unavailable=include)})


@api.get("/health")
def health():
    try:
        db.session.execute(text("SELECT 1"))
        db_status = "ok"
    except Exception:
        db_status = "error"
    ai = get_ai()
    status = "ok" if db_status == "ok" else "degraded"
    return ok({"status": status, "database": db_status, "ai_mode": "openai" if ai.enabled else "demo"},
              200 if status == "ok" else 503)


@api.post("/reservations")
@limiter.limit(lambda: current_app.config["RESERVATION_RATE_LIMIT"])
def create_reservation():
    body = _json_body()
    if body is None:
        return fail("invalid_json", "Request body must be a JSON object.", 400)
    try:
        res = res_service.create_reservation(body, get_data(), source="api")
    except res_service.ReservationValidationError as e:
        return _validation(e)
    except res_service.SlotUnavailable as e:
        return fail("slot_unavailable", str(e), 409)
    log.info("Reservation %s created via API", res.id)
    payload = res.to_public_dict()
    payload["message"] = "Request received. It is pending confirmation by the restaurant."
    return ok(payload, 201)


@api.get("/reservations")
@admin_required
def list_reservations():
    status = request.args.get("status")
    if status and status not in res_service.STATUSES:
        return fail("validation_error", "Invalid status filter.", 422, {"status": f"Use one of {res_service.STATUSES}"})
    try:
        page = max(1, int(request.args.get("page", 1)))
        per_page = min(100, max(1, int(request.args.get("per_page", 25))))
    except ValueError:
        return fail("validation_error", "page and per_page must be integers.", 422)
    return ok(res_service.list_reservations(status, request.args.get("date"), request.args.get("q"), page, per_page))


@api.get("/reservations/stats")
@admin_required
def reservation_stats():
    return ok(res_service.stats())


def _get_or_404(reservation_id: int):
    res = db.session.get(Reservation, reservation_id)
    return res, (None if res else fail("not_found", "Reservation not found.", 404))


@api.get("/reservations/<int:reservation_id>")
@admin_required
def get_reservation(reservation_id):
    res, err = _get_or_404(reservation_id)
    return err or ok(res.to_dict())


@api.patch("/reservations/<int:reservation_id>")
@admin_required
def update_reservation(reservation_id):
    res, err = _get_or_404(reservation_id)
    if err:
        return err
    body = _json_body()
    if body is None:
        return fail("invalid_json", "Request body must be a JSON object.", 400)
    try:
        res = res_service.update_reservation(res, body, get_data())
    except res_service.ReservationValidationError as e:
        return _validation(e)
    except res_service.InvalidTransition as e:
        return fail("invalid_transition", str(e), 409)
    except res_service.SlotUnavailable as e:
        return fail("slot_unavailable", str(e), 409)
    log.info("Reservation %s updated by admin", res.id)
    return ok(res.to_dict())


@api.delete("/reservations/<int:reservation_id>")
@admin_required
def delete_reservation(reservation_id):
    """Cancels the reservation (soft delete) so the audit trail is kept."""
    res, err = _get_or_404(reservation_id)
    if err:
        return err
    try:
        res = res_service.cancel_reservation(res)
    except res_service.InvalidTransition as e:
        return fail("invalid_transition", str(e), 409)
    log.info("Reservation %s cancelled by admin", res.id)
    return ok(res.to_dict())
