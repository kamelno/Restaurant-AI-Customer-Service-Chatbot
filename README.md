# Restaurant AI Customer Service Chatbot

A Flask backend and web interface for a restaurant assistant that answers customer questions, recommends dishes from the real menu, and takes table reservation requests. It uses the OpenAI API when a key is configured and runs in a clearly labelled demo mode when it is not.

The bundled restaurant, "Tide & Table", is **fictional sample data** in `data/restaurant.json`. Swap in a real restaurant by editing that file.

## Features

- **Customer chat** (HTML/CSS/JS): chat bubbles, typing indicator, welcome message, suggested questions, menu cards, loading and error states, responsive layout.
- **FAQ and restaurant info**: hours, address, contact, delivery, payment methods, reservation policy, custom FAQs, all from one JSON file.
- **Menu intelligence**: categories, prices, availability and dietary tags. Recommendations filter by budget, diet, category and keywords, and only return items that exist in the menu.
- **Reservations**: collected through conversation, validated (date, hours, 15-minute slots, party size, phone, capacity), stored in SQLite. Requests are saved as `pending`; the assistant never says a table is confirmed. Staff confirm, complete, mark no-show or cancel.
- **Admin dashboard** (`/admin`): status counts, filters, search, one-click status changes.
- **REST API** with consistent JSON, validation, proper status codes and rate limiting. See [docs/API.md](docs/API.md).
- **OpenAI integration**: structured system prompt built from the data file, conversation context, tool calling (`search_menu`, `create_reservation`) executed server-side, automatic fallback to the built-in engine if the API call fails.
- **Demo mode**: with no `OPENAI_API_KEY` the app uses a rule-based engine. The UI shows "Demo mode: scripted replies, no AI" and every chat response carries `"mode": "demo"`.

## Architecture

```
app/
  __init__.py          application factory, security headers, JSON error handlers
  config.py            environment-based configuration
  models.py            Reservation, ChatSession (SQLAlchemy)
  auth.py              admin API key + session/CSRF authentication
  web.py               HTML pages (chat, admin login, dashboard)
  api/routes.py        REST endpoints          api/responses.py  JSON envelope
  services/
    knowledge.py       restaurant data loader (hours, FAQ, policies)
    menu.py            menu queries and recommendation filtering
    reservations.py    validation, capacity, status transitions, persistence
    prompts.py         system prompt and tool definitions for OpenAI
    ai.py              OpenAI client, tool execution, failure handling
    demo_engine.py     rule-based intents and reservation slot-filling
    chat.py            orchestration: session state, AI vs demo vs fallback
  templates/ static/   frontend
data/restaurant.json   sample restaurant, menu and FAQ
tests/                 pytest suite
docs/                  API.md, SETUP.md
```

Request flow for `POST /api/chat`: validate input, load the stored session, then either call OpenAI (tools run server-side against the same validated reservation service the REST API uses) or the demo engine. If OpenAI errors or times out, the same message is answered by the demo engine and the response is marked `"mode": "fallback"`.

## Technology stack

Python 3.12, Flask, Flask-SQLAlchemy (SQLite), Flask-Limiter, OpenAI Python SDK, HTML5/CSS3/vanilla JavaScript, pytest.

## Installation

```bash
git clone https://github.com/kamelno/Restaurant-AI-Customer-Service-Chatbot.git
cd Restaurant-AI-Customer-Service-Chatbot
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # then edit it
python run.py
```

Open `http://127.0.0.1:5000` for the chat and `/admin` for staff. More detail: [docs/SETUP.md](docs/SETUP.md).

## Environment configuration

| Variable | Purpose |
|---|---|
| `OPENAI_API_KEY` | Enables real AI mode. Empty means demo mode. |
| `OPENAI_MODEL` | Model name (default `gpt-4o-mini`). |
| `ADMIN_PASSWORD` | Dashboard login. Admin UI is disabled while empty. |
| `ADMIN_API_KEY` | Bearer key for admin API clients. Admin API is disabled while empty. |
| `SECRET_KEY` | Signs session cookies. |
| `DATABASE_URL` | Defaults to a local SQLite file in `instance/`. |
| `RESTAURANT_DATA_FILE` | Path to the restaurant JSON. |
| `*_RATE_LIMIT` | Per-IP limits for chat, reservations, login. |

Full list with comments: [.env.example](.env.example). There are no hardcoded keys or default passwords.

## Running tests

```bash
pytest -q
```

The suite covers the API (status codes, validation, auth, CSRF, rate limiting), the reservation rules and workflow, the demo engine, and the OpenAI integration using a fake client. It needs no API key and no network.

## Example requests

```bash
# Ask a question
curl -X POST http://127.0.0.1:5000/api/chat -H "Content-Type: application/json" \
  -d '{"message": "Recommend a vegetarian main under $22"}'

# Create a reservation request
curl -X POST http://127.0.0.1:5000/api/reservations -H "Content-Type: application/json" \
  -d '{"name":"Live Tester","phone":"+1 555 000 1111","date":"2026-12-22","time":"19:00","guests":3}'
# {"success": true, "data": {"id": 1, "date": "2026-12-22", "time": "19:00", "guests": 3,
#   "status": "pending", "message": "Request received. It is pending confirmation by the restaurant."}}

# List reservations (admin)
curl -H "Authorization: Bearer $ADMIN_API_KEY" http://127.0.0.1:5000/api/reservations
```

## API summary

| Method | Path | Access |
|---|---|---|
| POST | `/api/chat` | public, rate limited |
| GET | `/api/menu` | public |
| GET | `/api/health` | public |
| POST | `/api/reservations` | public, rate limited |
| GET | `/api/reservations`, `/api/reservations/stats` | admin |
| GET / PATCH / DELETE | `/api/reservations/<id>` | admin (DELETE cancels) |

Full reference: [docs/API.md](docs/API.md).

## Security and privacy

- Secrets come from environment variables; `.env` is git-ignored.
- Admin endpoints use constant-time key/password comparison; browser sessions use HttpOnly SameSite cookies and CSRF tokens; login is rate limited.
- Public responses never include customer names or phone numbers.
- Logs contain reservation IDs and error types only, never names, phone numbers or chat text.
- Content Security Policy and other security headers are set; the frontend writes text with `textContent`.

## Screenshots

No screenshots are checked in yet. After running the app, capture the chat (`/`) and dashboard (`/admin`) and place them in `docs/screenshots/`, then reference them here.

## GitHub deployment

```bash
git init
git remote add origin https://github.com/kamelno/Restaurant-AI-Customer-Service-Chatbot.git
git fetch origin                      # check what already exists remotely first
git add . && git commit -m "Initial commit"
git push -u origin main               # only after confirming it will not overwrite existing remote work
```
Confirm `git status` shows no `.env`, `.db` or virtual environment before pushing. For hosting, run `gunicorn wsgi:app` on a platform such as Render or Railway, set the environment variables there, and use a persistent volume or a hosted database via `DATABASE_URL`.

## Limitations and future improvements

- The **real OpenAI path has not been run against the live API** in development (no key or network access). It is tested with a fake client only. Try it with your own key before presenting it as verified.
- The frontend was served and syntax-checked but not exercised in a real browser during development.
- Demo mode understands English only and uses keyword rules, so phrasing outside its patterns falls back to a polite redirect.
- Customers cannot look up or cancel their own booking; changes go through staff or by phone.
- No email/SMS notifications, no table-level seating, one restaurant per deployment, single-process in-memory rate limiting (use Redis via `RATELIMIT_STORAGE_URI` for multiple workers).
- No measured business results are claimed for this project.
