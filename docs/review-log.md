# Self-review log

Architecture and logic reviews during the build, newest last. Each entry lists
what was checked, what changed, and what is left on purpose.

## 2026-12-19 18:10 UTC: review 1 (M2 backend and reader)

Checked: DAO rule (no Cypher outside `dao/neo4j/queries.py`), the item life
cycle, transactions around the model call, trust boundaries, failure modes of
the folder and Gmail sources.

Changed:
- Gmail: a message that yields no item (too large, nothing importable) was
  fetched again on every poll. Now remembered for the life of the process.
- Worker heartbeat: written once per tick, so a long reading batch could look
  like a hung worker. Now written before every item.

Left on purpose:
- One worker reads. Claiming is list-then-update in one transaction, which is
  safe for one process only. A second reader needs an atomic claim in the DAO.
- The Inbox and thread lists query per row (cost, counts). Fine at this size
  (hundreds of items a year); revisit with a DAO query if it shows.
- A stored original whose transaction rolls back stays in `Originals/`. It is
  content-addressed, so the next import of the same file reuses it.

## 2026-12-19 18:25 UTC: review 2 (M3 calendar and drafts)

Checked: the draft life cycle (requested, draft, approved, exported), that
nothing can send, what a redraft sees, failure modes of the drafter, export
headers, the unauthenticated ICS feed.

Changed:
- Claude's "check before approving" notes were stored in the error field.
  Drafts now have `notes` (what to check) apart from `error` (why writing
  failed), so the screen can show them differently.
- A redraft sent only the new instructions; Claude could not see the text it
  was asked to change, nor Michael's own edits. The current text now goes
  along as `<current_draft>`, and the prompt says to keep his edits.
- The drafter took the first requested draft in store order, which Neo4j does
  not guarantee. Now oldest first.
- A draft whose thread could not be gathered raised on every poll. Any failure
  now lands on the draft once, with the reason; Michael asks again.
- Export: a subject with a line break could add a header to the .eml (the
  model writes subjects). Line breaks are folded into spaces, and a recipient
  that does not parse as an address is left out of To.

Left on purpose:
- The ICS feed is reachable without a session, by a long random token stored
  hashed, and only over the VPN. Rotating the token cuts off old subscribers.
- Drafts are not retried automatically. A refusal or an outage costs one call,
  not a loop.

## 2026-12-19 18:40 UTC: review 3 (M4 modules, rules and the worker loop)

Checked: the module contract (what a manifest may say, how it is validated),
calendar rules (period arithmetic, idempotence, cancelled deadlines, persons
versus companies), concurrency between the API and the worker, the worker's
job timer. CI had one red worker run, which led to the timer finding.

Changed:
- The worker's interval timer started at 0 on the monotonic clock, which
  counts from boot. On a fresh machine or CI runner, a job with an interval
  longer than the uptime (the 6-hour rules job, the folder poll) did not run
  at first. It now runs on the first tick. This was the flaky CI failure.
- Rules can be applied by the API (when Michael switches one on) and by the
  worker at the same moment. Neo4j now has a uniqueness constraint on
  `Deadline.rule_key`, so a race fails one transaction instead of making a
  duplicate; the next run finds the deadline there.
- Manifest ids are checked per kind (doc types, rules, templates), and a
  template may only name doc types its module has.

Left on purpose:
- Rule due dates are not moved off weekends or holidays. Earlier is the safe
  side, and the Dutch extension rule (Algemene termijnenwet) is for Michael to
  rely on, not the app.
- Switching a rule off keeps the deadlines it already made, so nothing
  disappears from the calendar by surprise; cancel them there.
- The taxes rules hold the standard due dates without an extension. Michael
  checks them as part of the M4 sign-off.
