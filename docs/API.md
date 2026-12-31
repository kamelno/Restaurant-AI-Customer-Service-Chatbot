# API reference

Base URL (local): `http://127.0.0.1:5000`. All API responses are JSON.

**Success:** `{"success": true, "data": {...}}`
**Error:** `{"success": false, "error": {"code": "...", "message": "...", "details": {...}}}`

| Status | Meaning |
|---|---|
| 200 / 201 | OK / created |
| 400 | Body is not a JSON object |
| 401 | Missing or invalid admin credentials |
| 403 | CSRF token missing (browser-session admin requests only) |
| 404 | Not found |
| 409 | Conflict: slot fully booked, or invalid status change |
| 422 | Validation failed; `error.details` maps field to message |
| 429 | Rate limit exceeded |
| 500 | Unexpected server error (details are logged, never returned) |

## Authentication

Public: `POST /api/chat`, `POST /api/reservations`, `GET /api/menu`, `GET /api/health`.
Admin (all other reservation endpoints): send `Authorization: Bearer <ADMIN_API_KEY>` (or `X-API-Key`). The browser dashboard uses a login session plus an `X-CSRF-Token` header. If `ADMIN_API_KEY` / `ADMIN_PASSWORD` are unset, admin access is disabled.

## POST /api/chat
Body: `{"message": "string (1-1000 chars)", "session_id": "optional, 8-64 chars [A-Za-z0-9_-]"}`

```bash
curl -X POST http://127.0.0.1:5000/api/chat -H "Content-Type: application/json" \
  -d '{"message": "Recommend a vegetarian main under $22"}'
```
Response `data` fields: `session_id` (send it back to keep context), `reply`, `mode` (`openai`, `demo`, or `fallback` when OpenAI failed and the basic engine answered), `cards` (menu items, always real menu entries), `suggestions` (quick replies), `reservation` (public summary if a request was just submitted, else null), `currency`.

## GET /api/menu
`?include_unavailable=true` also lists unavailable items. Returns `{restaurant, currency, categories: [{category, items: [{id, name, description, price, available, tags}]}]}`.

## GET /api/health
`{"status": "ok", "database": "ok", "ai_mode": "demo" | "openai"}` (503 if the database check fails).

## POST /api/reservations (public)
| Field | Rules |
|---|---|
| `name` | required, 2-80 chars |
| `phone` | required, 7-15 digits, optional leading `+` |
| `date` | required, `YYYY-MM-DD`, not in the past, within 60 days, restaurant open that day |
| `time` | required, `HH:MM` 24h, on a 15-minute step, inside opening hours (last seating 60 min before close), at least 60 min from now |
| `guests` | required, integer 1-10 |
| `special_requests` | optional, up to 300 chars |

```bash
curl -X POST http://127.0.0.1:5000/api/reservations -H "Content-Type: application/json" \
  -d '{"name":"Live Tester","phone":"+1 555 000 1111","date":"2026-12-22","time":"19:00","guests":3}'
```
```json
{"success": true, "data": {"id": 1, "date": "2026-12-22", "time": "19:00", "guests": 3, "status": "pending",
  "message": "Request received. It is pending confirmation by the restaurant."}}
```
New reservations are always `pending`. The public response never includes name or phone. 409 `slot_unavailable` if the time already has the maximum number of active bookings.

## GET /api/reservations (admin)
Query: `status`, `date` (YYYY-MM-DD), `q` (name or phone contains), `page`, `per_page` (max 100). Returns `{items, total, page, per_page}` ordered by date and time.

## GET /api/reservations/stats (admin)
`{"by_status": {"pending": n, "confirmed": n, ...}, "total": n}`

## GET /api/reservations/{id} (admin)
Full record including `name`, `phone`, `special_requests`, `source` (`chat` or `api`), timestamps.

## PATCH /api/reservations/{id} (admin)
Partial update of `status`, `name`, `phone`, `date`, `time`, `guests`, `special_requests`. Edited details are validated with the same rules as creation, including capacity.

Allowed status changes: `pending` to `confirmed` or `cancelled`; `confirmed` to `completed`, `no_show` or `cancelled`. Anything else returns 409 `invalid_transition`. Cancelled, completed and no-show reservations cannot be edited.

```bash
curl -X PATCH http://127.0.0.1:5000/api/reservations/1 -H "Authorization: Bearer $ADMIN_API_KEY" \
  -H "Content-Type: application/json" -d '{"status":"confirmed"}'
```

## DELETE /api/reservations/{id} (admin)
Cancels the reservation (soft delete, so the record stays for auditing) and frees its slot. Returns the updated record.
