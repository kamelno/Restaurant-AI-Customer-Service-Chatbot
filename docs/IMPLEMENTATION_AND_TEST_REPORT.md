# Implementation and testing report

Environment: Python 3.12.3, Linux container, no OpenAI key, no access to api.openai.com. Dates in results are from the run on 2026-12-17.

## What was built
Flask app factory with SQLAlchemy/SQLite models, REST API (8 required endpoints plus `/api/reservations/stats`), reservation service with validation, capacity and status workflow, OpenAI service with server-side tool calling and fallback, rule-based demo engine, chat UI, staff dashboard, rate limiting, CSRF-protected admin sessions and API-key auth, documentation.

## Automated tests
`pytest -q`: **116 passed** (6 admin/auth, 12 mocked OpenAI, 6 API basics, 25 chat/demo, 28 reservations API, 39 unit tests). Also run in a fresh virtualenv built only from `requirements.txt`: 116 passed.

## Manual run against a live server (demo mode, no API key)
Started `python run.py` and called it with curl: `/api/health` reported `ai_mode: demo`; `/api/menu`; `/api/chat` returned real menu cards for a vegetarian budget request; empty chat message returned 422; reservation created (201, status pending, no name/phone in response); admin list without credentials returned 401; with API key returned the record; PATCH confirmed it; DELETE cancelled it; `/`, `/admin` and static assets returned 200; session login returned 302 and the dashboard contained a CSRF token; the server log contained no customer name or phone. JavaScript files passed `node --check`.

## Bugs found by testing and fixed
1. Vegan/vegetarian recommendation requests were answered by the generic FAQ instead of menu items (intent routing). Fixed: diet and budget requests route to recommendations; allergy questions still go to the FAQ.
2. During a booking, replying "no" or "yes" to a name prompt was accepted as the customer's name. Fixed: yes/no words are rejected as names.
3. Several test expectations were date-dependent (Sunday closes earlier); tests corrected to match the sample opening hours.

## Not verified (limitations)
- The real OpenAI API was never called. Integration is tested with a fake client (request shape, tool execution, error fallback, loop limit).
- The UI was not opened in a real browser, so layout, responsiveness and the typing indicator were not visually checked. No screenshots exist.
- No load or concurrency testing. SQLite and in-memory rate limiting suit a single process.
- No measured business results; none are claimed.
