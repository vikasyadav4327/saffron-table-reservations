# Saffron Table | Hosted fictional backend demo

This add-on preserves the original local `app.py` and its Python/SQLite transactional reservation Store. It layers a separate hosted entrypoint and an adapted copy of the original responsive interface over that Store. **This is an independent AI-assisted portfolio demonstration for an invented restaurant.** No actual reservations, customer information, messages or payments are collected.

**[Verified public demo](https://saffron-table-reservations.onrender.com/)** — Render Free may sleep, wake slowly or reset temporary synthetic session data.

## Run the hosted adapter locally

Python 3.10+ standard library, no third-party dependencies.

```bash
python -B hosted/hosted_app.py --test-loopback --port 8778
```

Open http://127.0.0.1:8778. The explicit test mode binds to loopback and uses an HTTP-only test origin with a non-Secure cookie (otherwise localhost HTTP could not use it). Normal deployment instead binds to 0.0.0.0 using the provider PORT; it requires the exact configured public HTTPS hostname, issues Secure + HttpOnly + SameSite=Strict session cookies, and rejects unexpected Host and Origin on write requests. No session token is embedded in source.

## Deploy a free Render Web Service (not a static site)

1. Use the existing portfolio Git repository only after the new hosted files are reviewed and committed. Add the `hosted/` folder and `render.yaml` at repo root; keep existing `app.py` untouched.
2. Render service type **Web Service**, runtime Python, free instance (one instance). Build command `python --version`, start command `python -B hosted/hosted_app.py`, health check `/health`. Root directory remains repo root. No paid disk, database, secret or external provider required.
3. Render injects `PORT` and `RENDER_EXTERNAL_HOSTNAME`. If needed, explicitly set `DEMO_PUBLIC_HOST` to the exact assigned public hostname, without scheme, slash, port or wildcard. The application only accepts that Host and matches the configured HTTPS Origin on every mutation. Do not set arbitrary wildcard host access. Health is intentionally anonymous and state-free for platform probes.
4. Open the exact assigned HTTPS URL; test menu, reservation, staff diary and cancellation in one session, then a second browser profile. Confirm the first session's synthetic records cannot be read or cancelled from the second. Cookie must be Secure, HttpOnly and SameSite=Strict. Confirm no payment, name, contact fields or real integration.
5. Free services sleep after inactivity and can take around a minute to wake. SQLite is ephemeral: all fictional sessions are lost on sleep/restart/redeploy. Do not represent this demo as a production restaurant system. Confirm the Free plan and account usage/spend limits in Render before enabling service; no paid upgrade or persistent disk.

Render docs: https://render.com/docs/free and https://render.com/docs/your-first-deploy.

## Design and safeguards

- Each visitor's opaque randomly generated browser-session cookie maps to a separate temporary SQLite database seeded with three synthetic reservations. Session inactivity TTL 30 minutes, maximum 2 hours. Expired inactive files are cleaned on API access. The browser session itself isn't a real customer identity. No shared visitor diary; capacity and cancellation are session-specific.
- Original `Store.book` and `Store.cancel` retain transaction and validation logic with a 22-seat limit per seating. The hosted layer adds CSRF token bound to that session, strict Origin/Host, JSON body size cap 2 KB, original fixed inputs + opaque idempotency keys only, and a 100-record per-diary limit.
- Global cap 128 sessions, 30 new sessions per minute, 100 API actions/minute and 25 mutations/minute per session, 32 server worker threads. This bounds resources for a small portfolio demo, not a production SLA or guarantee against denial of service. Logs do not include request cookies, body or IP addresses.
- Reset affects only the current synthetic diary. No user credentials, free-text contact fields, real payment, external network APIs or telemetry. Content Security Policy, no-store, no framing, same-origin fetch only, and noindex.
- The standard-library HTTP server is intentionally a compact demonstration host, not production infrastructure. For a real restaurant, staff auth/permissions, operational database, backups, retention/privacy policy, deployment-grade server and observability would still need design and validation.

## Local QA

```bash
python -B -m unittest discover -s hosted/tests -p test_hosted.py -v
```

Four hosted integration suites cover per-session isolation, idempotency/capacity/cancel/reset, Host/Origin/CSRF and cookie options, malformed bodies and strict synthetic inputs, expiry/rate limiting. Real headless Chrome tested at 320, 390 and 1440 pixels with original design assets: menu filters, booking, diary, cancellation restoring available seats, reset, zero external requests or JavaScript errors. The public free service additionally passed independent HTTPS health, homepage, two-session isolation, booking/idempotency, cross-origin and cross-session rejection, cancellation and reset checks. These tests do not imply production readiness.

For reproducible optional Chrome QA, set `PYTHON_EXE` and `CHROME_EXE` to your installed executables and run `node hosted/tests/browser_qa.cjs` (Node 22+ with WebSocket). Screenshots are written to a new temporary directory.
