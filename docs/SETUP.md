# Setup guide

## Requirements
Python 3.10 or newer (developed and tested on 3.12). No other services are needed: the default database is a local SQLite file.

## 1. Install
```bash
git clone https://github.com/kamelno/Restaurant-AI-Customer-Service-Chatbot.git
cd Restaurant-AI-Customer-Service-Chatbot
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

## 2. Configure
```bash
cp .env.example .env             # Windows: copy .env.example .env
```
Edit `.env`:
- `ADMIN_PASSWORD` and `ADMIN_API_KEY`: set both to enable the staff dashboard and admin API (generate long random values).
- `OPENAI_API_KEY`: optional. Leave empty for demo mode.
- `SECRET_KEY`: set a random value so admin sessions survive restarts.

## 3. Run
```bash
python run.py                    # http://127.0.0.1:5000
```
- Customer chat: `/`
- Staff dashboard: `/admin`
- Production: `gunicorn wsgi:app` behind HTTPS, with `SESSION_COOKIE_SECURE=true`.

The database file is created automatically in `instance/` on first start.

## 4. Test
```bash
pytest -q
```
Tests use an in-memory database and a fake OpenAI client. They need no API key and make no network calls.

## 5. Customise for another restaurant
Edit `data/restaurant.json`: name, address, hours, delivery text, payment methods, reservation rules, FAQs and the menu (items have `price`, `available` and `tags` such as `vegetarian`, `vegan`, `gluten_free`, `spicy`, `contains_nuts`). Restart the server. The demo engine and the OpenAI prompt are both built from this file.

## Embedding in another site
The chat is a plain REST API (`POST /api/chat`). Any website or messaging bridge can call it; keep the returned `session_id` per visitor. If the site is on another origin, add CORS (for example `flask-cors`) restricted to that origin.

## Troubleshooting
- `/admin` says admin access is disabled: `ADMIN_PASSWORD` is empty.
- Replies carry "AI service temporarily unavailable": the OpenAI call failed (key, quota, network); the app switched to basic mode automatically. Check the server log for the error type.
- 429 responses: rate limit hit; adjust the `*_RATE_LIMIT` variables.
