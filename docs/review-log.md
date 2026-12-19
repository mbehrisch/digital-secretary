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
