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
