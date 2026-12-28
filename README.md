# Saffron Table V3 — restaurant site and seating diary

**Independent fictional portfolio project.** This is an independent AI-assisted restaurant prototype with a local and hosted demonstration, not a real client, venue or live dining booking service. It demonstrates a customer-facing restaurant website and a small end-to-end restaurant workflow, with no contact data, payments or external messages.

**[Open the verified live demo on Render](https://saffron-table-reservations.onrender.com/)** — real Python/SQLite backend, fictional session-only reservations. The free service may take about a minute to wake after inactivity. Your isolated demo diary expires or resets when the free host restarts; no real bookings, customer data or payments are collected.

![Restaurant home](screenshots/01-desktop.png)

## Run

1. Extract the ZIP.
2. Open a terminal in the extracted project directory (the directory containing app.py).
3. Run Python 3.10+ (no runtime package installation):

```sh
python app.py --seed-demo
```

4. Open **http://127.0.0.1:8777** in your browser.
5. Click **Staff demo diary** to see **http://127.0.0.1:8777/admin**. Choose the date of the demo reservation to see it. Ctrl+C stops the server.

`--seed-demo` adds three synthetic bookings once to the next future open day, if capacity permits. Run without that option for an empty first-time database. The app selects the next open future seating date initially; choose any within 30 days. It saves a local SQLite DB named `saffron-demo.sqlite3`; this is created on first run, not bundled. Optional `--db path/to/file.sqlite3` selects a separate scratch DB, and `--port 8778` changes the port. Use the exact printed loopback URL, not file:// or localhost. The server deliberately binds **127.0.0.1 only**.

## Customer journey

- Read a real working menu of 14 fictional priced dishes. Browse All / Small plates / Mains / Desserts / Drinks and combine with Vegetarian, Vegan or Gluten-free. Tags describe sample ingredients, not certified allergen safety.
- Click **Find your table**. Select a valid date and one to six guests; available sample slots and remaining seat counts come from the local server. Use a seating button to choose time, then optionally select an occasion.
- **Reserve demo table** creates a persisted synthetic reservation/reference. It contains only date, time, party size, occasion, reference and status; no actual restaurant reservation. The remaining seat count changes immediately. Double-click is disabled while pending; if the connection drops, retry the same unchanged selection safely using the same in-memory request key.

![Booking with available seat counts](screenshots/03-booking.png)
![Local confirmation](screenshots/04-confirmed.png)

## Staff journey

- Open the demo diary. Choose a service date and see booked tables (reservation count), guests, cancellation count, capacity per scheduled seating and the reservation records.
- Filter All / Booked / Cancelled. Cancel an active record with a confirmation dialog, which preserves the audit row and releases the reserved seats. Refresh or reopen the customer page to see updated availability.
- Staff screen and cancellation are intentionally local demo only, with **no login/authentication**. Anyone with local access can view/cancel synthetic records. No real customer records should be entered.

![Staff diary](screenshots/05-admin.png)
![Staff diary after cancellation](screenshots/07-admin-after-cancellation.png)
![Mobile landing](screenshots/06-mobile.png)

## Technical design

Python standard-library threaded HTTP server + SQLite, vanilla accessible HTML/CSS/JS; locally bundled imagery. No external services, external fonts, public hosting, third-party runtime packages or credentials.

- 90-minute **non-overlapping seating pools**, one shared capacity of 22 seats each. Tue–Thu 5:00, 6:30, 8:00 PM; Fri–Sat additionally 9:30 PM; Sun noon/1:30 PM; Monday closed. This is a simplified seat pool, not table assignment or real-time dining duration management.
- Server accepts dates within today+30 calendar days using server's local date/time and excludes past times. Party count is integer 1–6, occasion enumerated. Same-origin JSON writes, strict host check for exact loopback, bounded HTTP socket timeout/content length, rejection of duplicate JSON keys/non-standard JSON constants, and security headers. No CORS or public binding. This is **not an authenticated production service**.
- Booking transactions use SQLite BEGIN IMMEDIATE, recompute remaining seats, reject conflicts (409) and insert booking + request key atomically. Concurrent requests cannot overfill a seating through this API; cancellation updates existing status in a transaction, releasing capacity once. Idempotent identical retry key returns original reference/status; reuse key on a different selection is 409. No automatic retry across reloads; after ambiguous connection interruption and reload inspect diary before rebooking. External direct database mutation is outside this guarantee.
- Database uses explicit connection closure, WAL, busy timeout and foreign keys. Reopen/restart preserves records. Each read uses a coherent snapshot for its date; stale client capacity does not override transactional checks.

### Schema

```
reservations(ref TEXT PK, day TEXT, slot TEXT, guests INTEGER CHECK 1..6,
  occasion TEXT CHECK enum, status TEXT CHECK Booked/Cancelled,
  created_at TEXT, cancelled_at TEXT NULL)
booking_keys(key TEXT PK, ref TEXT UNIQUE FK reservations.ref)
settings(name TEXT PK, value TEXT)
INDEX idx_slot (day, slot, status)
```

Capacity derived from SUM(guests) for Booked rows. Dates ISO YYYY-MM-DD, slot HH:MM local server time. Request keys are 32 lowercase hex characters generated in the browser, stored solely for retry deduplication; reference is random 12 uppercase hex, not an authentication secret.

### Local API

| Method | Path | Purpose |
|---|---|---|
| GET | /api/config | Date range, suggested open date, capacity |
| GET | /api/availability?date=YYYY-MM-DD | Future seating slots with remaining/total seats |
| POST | /api/reservations | JSON date,time,guests,occasion,request_key; 201 or validation/conflict error |
| GET | /api/admin?date=YYYY-MM-DD | All day records, total/remaining by slot |
| POST | /api/cancel | JSON ref; 200, 404 or 409 |

Errors contain JSON `{"error":"message"}`. Capacity conflicts return 409, invalid inputs 400, missing/oversized body 413, incomplete/ambiguous framing or malformed JSON 400, body read timeout 408 where a response can be sent, non-JSON 415, cross-origin/incorrect Host 403. Internal SQLite unavailability yields 503.

## Verification

```sh
python -m unittest discover -s tests -p "test*.py" -v
# Optional browser QA dependency (not app runtime):
python -m pip install playwright
python -m playwright install chromium
python tests/browser_qa.py
```

Existing Chromium can be selected with the CHROMIUM_PATH environment variable. Tests use isolated temporary DBs and loopback servers, fixed synthetic calendar fixtures, and don't alter your demo DB. Independent repository QA: **22 core/API tests passed** on isolated SQLite/loopback servers, including the 17 original tests and five independent response/concurrency/scope regressions. The supplied V3 author also ran 10 Chromium workflows; its screenshots were independently inspected, but the browser flows were not independently rerun in this review. See QA.md. Verify menu controls, schedule weekday consistency, stale capacity conflict across two browsers, capacity release after cancellation, same-key retry concurrency, no extra writes/overselling, server restart persistence and no JS errors/external requests in sampled flows. Screenshots are actual browser captures in the simulated app. Mobile 390/320 viewport and keyboard nav verified. Non-image sampled active text/control contrast minimum 6.17:1 in desktop default, confirmation, admin and mobile default; photographic overlay visually inspected, not included in numeric contrast sample. Disabled controls/hidden text/native popups excluded. No full WCAG certification, physical device, screen-reader, Safari/Firefox, Windows runtime or production penetration/load testing claimed.

## File guide

`app.py` local transactional server and DB logic; `static/` design, JavaScript, local artwork; `tests/` unit/API/browser QA source; `screenshots/` actual evidence; `ASSETS.md` asset provenance; `PORTFOLIO.md` honest case study. Original development snapshots remain outside this clean repository. No real customer, generated demand/revenue claims, payment or paid dependencies. For production: HTTPS, authenticated staff roles, request/CSRF hardening, server deployment, monitoring/backups, time zone, table/duration semantics, actual venue rules and privacy/accessibility review are separately scoped.

## Hosted portfolio demo

A separate [Render Free hosted adapter](hosted/README.md) reuses the actual Python/SQLite transactional Store with isolated synthetic browser-session diaries, strict request checks, temporary data and no real bookings or customer information. The original loopback-only project is unchanged. The hosted adapter passed local API and real Chrome tests. Independent HTTPS smoke testing of the live service passed health, home page, synthetic booking, idempotency, isolated staff diary, cross-session cancellation rejection, origin/CSRF rejection, cancellation restoring capacity, and reset. Browser-session cookies are Secure, HttpOnly and SameSite=Strict. The live link above is verified; no paid database or production service is claimed.
