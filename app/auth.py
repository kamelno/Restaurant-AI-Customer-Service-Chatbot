"""Admin authentication.

Two ways in, both disabled unless configured:
  * API key (ADMIN_API_KEY): `Authorization: Bearer <key>` or `X-API-Key: <key>` for scripts/integrations.
  * Browser session (ADMIN_PASSWORD): login form, signed cookie, CSRF token on mutating requests.
"""
import hmac
import secrets
from functools import wraps

from flask import current_app, request, session

from .api.responses import fail

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def _eq(a: str, b: str) -> bool:
    return bool(a) and bool(b) and hmac.compare_digest(a.encode(), b.encode())


def check_password(candidate: str) -> bool:
    return _eq(candidate or "", current_app.config.get("ADMIN_PASSWORD", ""))


def login_session() -> str:
    session.clear()
    session["is_admin"] = True
    session["csrf"] = secrets.token_urlsafe(32)
    return session["csrf"]


def _provided_key() -> str:
    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("X-API-Key", "").strip()


def admin_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        key = _provided_key()
        if key:
            if _eq(key, current_app.config.get("ADMIN_API_KEY", "")):
                return view(*args, **kwargs)
            return fail("unauthorized", "Invalid API key.", 401)
        if session.get("is_admin"):
            if request.method not in SAFE_METHODS and not _eq(
                request.headers.get("X-CSRF-Token", ""), session.get("csrf", "")
            ):
                return fail("csrf_failed", "Missing or invalid CSRF token.", 403)
            return view(*args, **kwargs)
        return fail("unauthorized", "Admin authentication required.", 401)

    return wrapper
