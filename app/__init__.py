"""Application factory."""
import logging
from pathlib import Path

from dotenv import load_dotenv
from flask import Flask, request
from werkzeug.exceptions import HTTPException

from .api.responses import fail
from .config import BASE_DIR, CONFIGS
from .extensions import db, limiter


def create_app(config_name: str = "default", overrides: dict = None) -> Flask:
    if config_name != "testing":
        load_dotenv(BASE_DIR / ".env")
    app = Flask(__name__)
    app.config.from_object(CONFIGS[config_name]())
    if overrides:
        app.config.update(overrides)

    logging.basicConfig(level=app.config.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if app.config["SQLALCHEMY_DATABASE_URI"].startswith("sqlite:///") and ":memory:" not in app.config["SQLALCHEMY_DATABASE_URI"]:
        Path(app.config["SQLALCHEMY_DATABASE_URI"].replace("sqlite:///", "", 1)).parent.mkdir(parents=True, exist_ok=True)

    db.init_app(app)
    limiter.init_app(app)

    from .services.ai import build_ai_service
    from .services.knowledge import RestaurantData
    app.extensions["restaurant_data"] = RestaurantData(app.config["RESTAURANT_DATA_FILE"])
    app.extensions["ai_service"] = build_ai_service(app)

    from .api.routes import api
    from .web import web
    app.register_blueprint(api)
    app.register_blueprint(web)

    with app.app_context():
        from . import models  # noqa: F401
        db.create_all()

    _register_hooks(app)
    mode = "OpenAI" if app.extensions["ai_service"].enabled else "DEMO (no OPENAI_API_KEY set)"
    app.logger.info("AI mode: %s", mode)
    return app


def _register_hooks(app: Flask) -> None:
    @app.after_request
    def security_headers(resp):
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["Referrer-Policy"] = "same-origin"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self' https://fonts.googleapis.com; "
            "font-src https://fonts.gstatic.com; img-src 'self' data:; script-src 'self'; "
            "frame-ancestors 'none'; form-action 'self'"
        )
        if request.path.startswith("/api/") or request.path.startswith("/admin"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    @app.errorhandler(HTTPException)
    def http_error(e: HTTPException):
        if request.path.startswith("/api/"):
            codes = {400: "bad_request", 404: "not_found", 405: "method_not_allowed",
                     413: "payload_too_large", 429: "rate_limited"}
            return fail(codes.get(e.code, "http_error"), e.description if e.code != 429 else "Too many requests. Please slow down.", e.code)
        return e

    @app.errorhandler(Exception)
    def unexpected(e: Exception):
        app.logger.exception("Unhandled error")  # stack trace only; request bodies are never logged
        if request.path.startswith("/api/"):
            return fail("internal_error", "Something went wrong on our side. Please try again.", 500)
        return "Internal server error", 500
