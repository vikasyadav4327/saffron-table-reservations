# Saffron Table V3 | Restaurant website + local reservation management

**Independent fictional portfolio case study.** A warm, original hospitality brand and a complete local reservation journey for a simulated restaurant: hero food imagery, 14 priced menu items with dietary/category filters, time-slot availability, reservation reference, and a staff diary that can cancel bookings and recover capacity.

**Business problem demonstrated:** connect customer-facing design with the operational need to avoid overbooking. Each fictional 90-minute seating has 22 seats; the server verifies date, party and remaining seats in a transactional SQLite write. Two browsers selecting the same stale time are handled with a conflict and updated capacity. Cancellation preserves an audit record; identical request retries don't create another booking.

**Evidence:** 17 automated unit/API tests and 10 real desktop/mobile Chromium workflows, including server restart, concurrent capacity writes, idempotency, date/weekday schedule, persisted records, cancellation and responsive/keyboard usability. Actual screenshots are included. Not real customer outcomes or proven commercial conversions.

**Skills:** responsive web design, custom art direction and original generated assets, semantic HTML/CSS, vanilla JS, REST-style JSON APIs, Python, transactional SQLite, concurrency/validation, accessibility basics and automated browser QA.

**Scope:** privately runnable local demo only. No real reservation, data, identity, payment, external messaging, hosting or client experience claims. Production integrations, staff authentication, privacy and security review must be scoped separately.
