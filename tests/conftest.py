from datetime import timedelta

import pytest

from app import create_app
from app.extensions import db
from app.services.knowledge import DAY_KEYS


@pytest.fixture()
def app():
    app = create_app("testing")
    with app.app_context():
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def admin_headers(app):
    return {"Authorization": f"Bearer {app.config['ADMIN_API_KEY']}"}


@pytest.fixture()
def open_date(app):
    """An ISO date 3 to 9 days ahead on which the restaurant is open (never a Monday)."""
    data = app.extensions["restaurant_data"]
    d = data.local_now().date() + timedelta(days=3)
    while data.hours_for(d.weekday()) is None:
        d += timedelta(days=1)
    return d


@pytest.fixture()
def closed_date(app):
    """Next date on which the restaurant is closed (Monday in the sample data)."""
    data = app.extensions["restaurant_data"]
    d = data.local_now().date() + timedelta(days=2)
    while data.hours_for(d.weekday()) is not None:
        d += timedelta(days=1)
    return d


def valid_payload(open_date, **over):
    p = {"name": "Amira Hassan", "phone": "+1 555 123 4567", "date": open_date.isoformat(),
         "time": "19:00", "guests": 4, "special_requests": "Window table please"}
    p.update(over)
    return p
