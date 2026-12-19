"""The reader: takes NEW items, asks the model for a cover sheet, and leaves the
item PROPOSED for Michael to check in the Inbox.

Three short transactions per item, so the slow model call never holds one open:
claim (NEW -> PROCESSING), gather (read-only), save (PROPOSED, or back to NEW
with a backoff, or FAILED). One worker process runs the reader; a second one
would need an atomic claim in the DAO first.

The model's answer is untrusted like the document it came from. It is checked
against what was offered (modules, document types, threads, entities) and only
ever fills proposal fields. Nothing is filed, dated or sent from here.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from app.audit import AuditLog
from app.domain.cover_sheet import CoverSheet
from app.domain.models import Item, ItemStatus, ModelRun, ThreadStatus, now
from app.files import FileStore, UnsupportedFile, sniff_mime
from app.modules import GENERAL, Module
from app.stats import month_bounds

from secretary_worker import emails
from secretary_worker.model import (
    Attachment,
    ModelError,
    ReadRequest,
    ReadResult,
    SecretaryModel,
    ThreadOption,
    Usage,
)

log = logging.getLogger("secretary.reader")

MAX_REQUEST_BYTES = 22 * 1024 * 1024  # raw bytes; base64 adds a third, the API takes 32 MB
BACKOFF = [timedelta(minutes=1), timedelta(minutes=10), timedelta(hours=1)]


class Reader:
    def __init__(
        self,
        db,
        files: FileStore,
        model: SecretaryModel,
        modules: tuple[Module, ...],
        audit: AuditLog,
        *,
        max_attempts: int = 3,
        monthly_budget_usd: float | None = None,
        clock: Callable[[], datetime] = now,
        timezone: str = "Europe/Amsterdam",
    ) -> None:
        self.db = db
        self.files = files
        self.model = model
        self.modules = modules
        self.audit = audit
        self.max_attempts = max_attempts
        self.monthly_budget_usd = monthly_budget_usd
        self.clock = clock
        self.tz = ZoneInfo(timezone)  # "today" for deadlines is Michael's day

    # -- housekeeping --------------------------------------------------------

    def recover(self) -> int:
        """Items left PROCESSING by a worker that died go back to NEW."""
        with self.db.uow() as u:
            stuck = u.items.list(status=ItemStatus.PROCESSING)
            for item in stuck:
                u.items.update(item.model_copy(update={"status": ItemStatus.NEW}))
            u.commit()
        if stuck:
            log.warning("recovered %d item(s) left processing", len(stuck))
        return len(stuck)

    def month_spend(self) -> float:
        return month_spend(self.db, self.clock().astimezone(self.tz).date())

    def over_budget(self) -> bool:
        return self.monthly_budget_usd is not None and self.month_spend() >= self.monthly_budget_usd

    # -- one item ------------------------------------------------------------

    def read_next(self) -> Item | None:
        """Read the oldest item that is due. Returns it in its new state, or None
        when there is nothing to do (or the monthly budget is used up)."""
        item = self._claim()
        if item is None:
            return None
        try:
            request = self._gather(item)
        except _Unreadable as e:
            return self._finish_failed(item, str(e), usage=None)
        try:
            result = self.model.read(request)
        except ModelError as e:
            log.warning("item %s: %s", item.id, e)
            if e.retryable and item.attempts < self.max_attempts:
                return self._finish_retry(item, str(e), e.usage)
            return self._finish_failed(item, str(e), e.usage)
        return self._finish_proposed(item, request, result)

    def _claim(self) -> Item | None:
        if self.over_budget():
            log.warning("monthly model budget reached; reading paused")
            return None
        t = self.clock()
        with self.db.uow() as u:
            due = [
                i
                for i in u.items.list(status=ItemStatus.NEW)
                if i.next_attempt_at is None or i.next_attempt_at <= t
            ]
            if not due:
                return None
            item = min(due, key=lambda i: i.received_at)
            item = u.items.update(
                item.model_copy(
                    update={"status": ItemStatus.PROCESSING, "attempts": item.attempts + 1}
                )
            )
            u.commit()
        return item

    def _gather(self, item: Item) -> ReadRequest:
        with self.db.uow() as u:
            docs = u.documents.list(item_id=item.id)
            entities = u.entities.list()
            names = {e.id: e.name for e in entities}
            threads = [
                ThreadOption(t.id, t.title, t.module, names.get(t.entity_id or ""))
                for t in u.threads.list()
                if t.status is not ThreadStatus.CLOSED
            ]
        if not docs:
            raise _Unreadable("item has no documents")
        attachments: list[Attachment] = []
        for d in docs:
            try:
                data = self.files.read(d.storage_path)
            except (FileNotFoundError, ValueError) as e:
                raise _Unreadable(f"original missing: {d.filename}") from e
            attachments.append(Attachment(d.filename, d.mime_type, data))
            if d.mime_type == "message/rfc822" and item.source.value != "gmail":
                # An uploaded .eml carries its attachments inside; Gmail items
                # already have them as separate documents.
                attachments += _readable_parts(emails.attachments(data))
        if sum(len(a.data) for a in attachments) > MAX_REQUEST_BYTES:
            raise _Unreadable("too large to read in one go; split the file")
        return ReadRequest(
            attachments=attachments,
            modules=self.modules,
            entities=[e.name for e in entities],
            threads=threads,
            today=self.clock().astimezone(self.tz).date(),
            sender=item.sender,
            module_hint=item.proposed_module,
        )

    # -- outcomes ------------------------------------------------------------

    def _record_run(self, u, item: Item, usage: Usage | None, error: str | None) -> None:
        record_run(u, "read", usage, error, item_id=item.id)

    def _finish_proposed(self, item: Item, req: ReadRequest, result: ReadResult) -> Item:
        sheet, notes = resolve(result.cover_sheet, req, self.modules)
        notes = result.notes + notes
        with self.db.uow() as u:
            current = u.items.get(item.id)
            if current.status is not ItemStatus.PROCESSING:
                # Michael acted on it meanwhile (accepted, rejected): keep his decision.
                self._record_run(u, item, result.usage, None)
                u.commit()
                return current
            if _is_open(req, current):
                thread_id = current.proposed_thread_id
            else:
                thread_id = sheet.thread_id
                match = _thread_by_reference(u, sheet, {t.id for t in req.threads})
                if match and match[0] != thread_id:
                    thread_id = match[0]
                    notes.append(
                        f"Proposed the existing thread: reference {match[1]} is on a letter there."
                    )
            entity_id = next((e.id for e in u.entities.list() if e.name == sheet.entity), None)
            stored = sheet.model_dump(mode="json")
            stored["reader"] = {
                "model": result.usage.model,
                "prompt_version": result.usage.prompt_version,
                "read_at": self.clock().isoformat(),
                "notes": notes,
            }
            updated = u.items.update(
                current.model_copy(
                    update={
                        "status": ItemStatus.PROPOSED,
                        "title": sheet.title[:200] or current.title,
                        "cover_sheet": stored,
                        "proposed_module": sheet.module,
                        "proposed_thread_id": thread_id,
                        "proposed_thread_title": None if thread_id else sheet.new_thread_title,
                        "proposed_entity_id": entity_id,
                        "error": None,
                        "next_attempt_at": None,
                    }
                )
            )
            self._record_run(u, item, result.usage, None)
            u.commit()
        self.audit.write(
            "worker",
            "item.read",
            item.id,
            model=result.usage.model,
            prompt=result.usage.prompt_version,
            cost_usd=result.usage.cost_usd,
        )
        return updated

    def _finish_retry(self, item: Item, error: str, usage: Usage | None) -> Item:
        wait = BACKOFF[min(item.attempts, len(BACKOFF)) - 1]
        with self.db.uow() as u:
            updated = u.items.update(
                u.items.get(item.id).model_copy(
                    update={
                        "status": ItemStatus.NEW,
                        "error": error[:500],
                        "next_attempt_at": self.clock() + wait,
                    }
                )
            )
            self._record_run(u, item, usage, error[:500])
            u.commit()
        return updated

    def _finish_failed(self, item: Item, error: str, usage: Usage | None) -> Item:
        with self.db.uow() as u:
            updated = u.items.update(
                u.items.get(item.id).model_copy(
                    update={"status": ItemStatus.FAILED, "error": error[:500]}
                )
            )
            self._record_run(u, item, usage, error[:500])
            u.commit()
        self.audit.write("worker", "item.read_failed", item.id, error=error[:200])
        return updated


def record_run(
    u,
    purpose: str,
    usage: Usage | None,
    error: str | None,
    *,
    item_id: str | None = None,
    thread_id: str | None = None,
) -> None:
    """Every model call that ran is kept, failed ones too: they cost money."""
    if usage is None:
        return
    u.model_runs.create(
        ModelRun(
            purpose=purpose,
            model=usage.model,
            prompt_version=usage.prompt_version,
            item_id=item_id,
            thread_id=thread_id,
            input_tokens=usage.input_tokens,
            output_tokens=usage.output_tokens,
            cache_read_tokens=usage.cache_read_tokens,
            cache_write_tokens=usage.cache_write_tokens,
            cost_usd=usage.cost_usd,
            ok=error is None,
            error=error,
        )
    )


def month_spend(db, day: date) -> float:
    """What Claude cost in the calendar month of `day` (Michael's day, not UTC's)."""
    start, end = month_bounds(day)
    with db.uow() as u:
        return u.model_runs.usage_between(start, end).cost_usd


class _Unreadable(Exception):
    pass


def _readable_parts(parts: list[Attachment]) -> list[Attachment]:
    out = []
    for p in parts:
        try:
            out.append(Attachment(p.filename, sniff_mime(p.data, p.filename), p.data))
        except UnsupportedFile:
            continue
    return out


def _thread_by_reference(u, sheet: CoverSheet, open_threads: set[str]) -> tuple[str, str] | None:
    """An open thread that already holds a letter with one of this letter's
    references (an assessment or case number), with the matching value. A
    shared number says more than a similar title. Only a proposal: Michael
    still accepts it."""
    for ref in sheet.references:
        value = " ".join(ref.value.split())
        if len(value) < 4:  # too short to identify a matter
            continue
        for known in u.references.list(value=value):
            for doc in u.references.documents(known.id):
                if not doc.item_id:
                    continue
                item = u.items.get(doc.item_id)
                if item.thread_id in open_threads:
                    return item.thread_id, value
    return None


def _is_open(req: ReadRequest, item: Item) -> bool:
    """Michael filed it under a thread at upload, and that thread is still open."""
    return bool(item.proposed_thread_id) and any(
        t.id == item.proposed_thread_id for t in req.threads
    )


def resolve(
    sheet: CoverSheet, req: ReadRequest, modules: tuple[Module, ...]
) -> tuple[CoverSheet, list[str]]:
    """Hold the answer to what was offered. Anything outside it is replaced by a
    safe default and noted, never passed on."""
    notes: list[str] = []
    by_id = {m.id: m for m in modules}
    module = by_id.get(sheet.module)
    if module is None:
        notes.append(f"unknown module {sheet.module!r}, using general")
        module = by_id[GENERAL]
    types = [dt.id for dt in module.doc_types]
    doc_type = sheet.doc_type
    if doc_type not in types:
        fallback = f"{module.id}.other" if f"{module.id}.other" in types else types[0]
        notes.append(f"unknown document type {doc_type!r}, using {fallback}")
        doc_type = fallback
    thread_id = sheet.thread_id
    if thread_id and not any(t.id == thread_id for t in req.threads):
        notes.append("proposed a thread that was not offered; proposing a new one")
        thread_id = None
    new_title = None if thread_id else (sheet.new_thread_title or sheet.title)
    entity = sheet.entity if sheet.entity in req.entities else None
    if sheet.entity and entity is None:
        notes.append(f"addressed to {sheet.entity!r}, which is not a registered entity")
    deadlines = [d for d in sheet.deadlines if d.due_date() is not None]
    if len(deadlines) < len(sheet.deadlines):
        notes.append("dropped deadlines without a valid date")
    return (
        sheet.model_copy(
            update={
                "module": module.id,
                "doc_type": doc_type,
                "thread_id": thread_id,
                "new_thread_title": new_title,
                "entity": entity,
                "deadlines": deadlines,
                "confidence": min(max(sheet.confidence, 0.0), 1.0),
            }
        ),
        notes,
    )
