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

## 2026-12-19 18:32 UTC: review 3 (M4 modules, rules and the worker loop)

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

## 2026-12-19 18:40 UTC: review 4 (the branch as a whole, hardening)

Checked: the whole path from intake to export again with fresh eyes, error
handling, what reaches logs, request limits, budget accounting, ordering of
lists the UI relies on, cross-site requests against GET endpoints that change
state (draft export).

Changed:
- Unexpected errors return a short reference and keep the details in the
  server log; a missing record anywhere is a JSON 404.
- The calendar feed token is part of its URL, so it was written to the access
  log on every refresh. It is now masked there.
- Caddy caps API request bodies at 200 MB (each file is capped at 20 MB in
  the app already).
- The budget month was computed in two places, once by Michael's date and
  once by UTC's, so Today and the worker could disagree for an hour or two at
  a month's turn. Both now use `app.stats.month_bounds` on Michael's date.
- Today shows the month's cost against the budget and says when reading and
  drafting are paused.

Left on purpose:
- Draft export is a GET that marks the draft exported. Session cookies are
  SameSite=Strict, so another site cannot trigger it with Michael's session.
- Budget months are counted between midnights UTC of Michael's month: a call
  made in the first hour of a month in Amsterdam counts to the month before.
  Pennies; not worth a time-zone-aware query.

## 2026-12-19 18:58 UTC: review 5 (security pass, ahead of the M5 review)

Checked: login (passkeys, TOTP fallback, lockout, sessions, enrol links),
cross-site requests, headers on files the app serves, every place text from a
letter or from the model reaches a header, a file name or a tool, the new
search and reference endpoints.

Changed:
- A TOTP code could be used again within its 90-second window (pyotp's
  `verify` does not remember). The last used time step is now stored on the
  user and older codes are refused, so a code seen over a shoulder or in a
  screen recording is spent once it has worked.
- A draft whose subject had a letter outside Latin-1, such as Ł, broke the
  export with a 500: the subject goes into the download's file name, and HTTP
  headers are Latin-1. Downloads now send an
  ASCII file name plus the real name in RFC 5987 form; originals use the same
  helper.
- Search matches the references Michael accepted, not only what the reader
  proposed, so a corrected case number finds its letter.

Left on purpose:
- The login lockout lives in the backend process: a restart clears it. One
  process, VPN only, and five tries per 15 minutes; a stored counter is not
  worth it now.
- Search scans letters through the DAO (a few hundred a year). A full-text
  index can replace `app/search.py` behind the same function.
- For the M5 review with Michael: the threat list (stolen laptop with a live
  session, a hostile letter, a lost phone with the passkey, the server's
  disk) and which of them the VPN, passkeys and the no-send rule cover.

## 2026-12-19 19:18 UTC: review 6 (what was built since review 5)

Checked: search and the reference list, the Account screen, the Company admin
module's dates, moving a letter, the thread download, editable steps, the
phone layout, and every screen that saves a whole list at once.

Changed:
- Lost updates in the browser. Steps and the rules per company are saved as
  whole lists. Two quick clicks both started from the list as last loaded, so
  the second undid the first (add a step, then remove another: the new step
  was gone). Each change now builds on the list as last sent.
- Removing a passkey does not end sessions on that device. The Account screen
  now says so and points to "log out everywhere".
- Taxes and General no longer claim KvK letters; they belong to Company admin.

Left on purpose:
- Moving a letter counts as a correction of the filing in the reading score,
  also when the first filing was Michael's own slip. The score errs on the
  strict side, which suits a gate.
- A moved letter's sender stays linked to the old thread as well.
- The thread download is built in memory, capped at 200 MB. One user, a few
  letters per matter.
- Search lists threads by their own title and summary only; a reference finds
  the letter, and the letter links to its thread.

## 2026-12-19 22:54 UTC: review 7 (thread notes, deadlines, filing by reference)

The session stopped at 19:23 and picked up again at 22:54, so this review is
late.

Checked: the thread notes and renaming, adding and ticking off deadlines in
a thread, the reader proposing a thread by a shared reference, CI on the
branch.

Changed:
- CI went red on three pushes between 19:20 and 19:22: one line in the chat
  tool list was longer than ruff allows. Fixed in the next push; the head is
  green again. From now on the worker's lint runs before every push, not only
  its tests.

Left on purpose:
- A letter can name another matter's reference to be proposed for that
  thread. It stays a proposal with a note saying why; Michael accepts or
  changes it. References shorter than four characters are ignored.
- Reference values are matched exactly after tidying spaces. Dots or spaces
  written differently ("1234 56 789" against "1234.56.789") do not match yet.
