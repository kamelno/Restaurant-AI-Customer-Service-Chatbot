"""HTML pages: customer chat and admin dashboard."""
from flask import Blueprint, redirect, render_template, request, session, url_for

from .auth import check_password, login_session
from .extensions import limiter
from .services.ai import get_ai
from .services.knowledge import get_data
from flask import current_app

web = Blueprint("web", __name__)


@web.get("/")
def index():
    data = get_data()
    return render_template("index.html", r=data, hours=data.hours_text().split("\n"), ai_mode="openai" if get_ai().enabled else "demo")


@web.get("/admin")
def admin():
    if not session.get("is_admin"):
        return render_template("admin_login.html", error=request.args.get("error"),
                               configured=bool(current_app.config.get("ADMIN_PASSWORD"))), 200
    return render_template("admin.html", csrf=session["csrf"], r=get_data())


@web.post("/admin/login")
@limiter.limit(lambda: current_app.config["LOGIN_RATE_LIMIT"])
def admin_login():
    if check_password(request.form.get("password", "")):
        login_session()
        return redirect(url_for("web.admin"))
    return redirect(url_for("web.admin", error="1"))


@web.post("/admin/logout")
def admin_logout():
    session.clear()
    return redirect(url_for("web.admin"))
