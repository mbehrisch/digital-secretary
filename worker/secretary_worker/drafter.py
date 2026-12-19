"""The drafter: writes requested drafts. A draft only ever becomes text to
check; approval and export happen in the app, sending happens outside it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

from app.audit import AuditLog
from app.domain.models import DeadlineStatus, Draft, DraftStatus, now
from app.files import FileStore

from secretary_worker.model import (
    Attachment,
    DraftRequest,
    ModelError,
    SecretaryModel,
)
from secretary_worker.pipeline import month_spend, record_run

log = logging.getLogger("secretary.drafter")

RECENT_ORIGINALS = 3  # the latest letters go along as originals; older ones as summaries
MAX_ORIGINAL_BYTES = 15 * 1024 * 1024


def letter_summary(item) -> str:
    cs = item.cover_sheet or {}
    lines = [f"[{item.received_at:%Y-%m-%d}] {item.title}"]
    if cs.get("sender_organisation") or cs.get("sender_name"):
        lines.append(f"From: {cs.get('sender_organisation') or ''} {cs.get('sender_name') or ''}")
    if cs.get("doc_date"):
        lines.append(f"Dated: {cs['doc_date']}")
    if cs.get("summary"):
        lines.append(cs["summary"])
    for r in cs.get("references", []):
        lines.append(f"Reference {r.get('kind')}: {r.get('value')} ({r.get('label')})")
    for a in cs.get("amounts", []):
        lines.append(f"Amount: {a.get('label')} {a.get('currency')} {a.get('amount')}")
    return "\n".join(lines)


class Drafter:
    def __init__(
        self,
        db,
        files: FileStore,
        model: SecretaryModel,
        audit: AuditLog,
        *,
        monthly_budget_usd: float | None = None,
        clock: Callable[[], datetime] = now,
        timezone: str = "Europe/Amsterdam",
    ) -> None:
        self.db, self.files, self.model, self.audit = db, files, model, audit
        self.monthly_budget_usd = monthly_budget_usd
        self.clock = clock
        self.tz = ZoneInfo(timezone)

    def write_next(self) -> Draft | None:
        if self.monthly_budget_usd is not None and (
            month_spend(self.db, self.clock().astimezone(self.tz).date()) >= self.monthly_budget_usd
        ):
            return None
        with self.db.uow() as u:
            waiting = sorted(
                u.drafts.list(status=DraftStatus.REQUESTED), key=lambda d: d.created_at
            )
            if not waiting:
                return None
            draft = waiting[0]
        # A failed draft is not retried by itself: it goes back to Michael with
        # the reason, and he asks again. That way a broken thread or a refusal
        # cannot spend the budget in a loop.
        try:
            with self.db.uow() as u:
                request = self._gather(u, draft)
        except Exception as e:  # noqa: BLE001 - any failure here belongs on the draft
            log.exception("draft %s: gathering the thread failed", draft.id)
            return self._fail(draft, f"could not gather the thread: {e}", None)
        try:
            result = self.model.draft(request)
        except ModelError as e:
            log.warning("draft %s: %s", draft.id, e)
            return self._fail(draft, str(e), e.usage)
        with self.db.uow() as u:
            current = u.drafts.get(draft.id)
            if current.status is not DraftStatus.REQUESTED:  # discarded meanwhile
                record_run(u, "draft", result.usage, None, thread_id=draft.thread_id)
                u.commit()
                return current
            notes = "\n".join(f"- {n}" for n in result.notes)
            updated = u.drafts.update(
                current.model_copy(
                    update={
                        "status": DraftStatus.DRAFT,
                        "subject": result.subject[:300],
                        "body": result.body,
                        "recipient": current.recipient or result.recipient[:200],
                        "model": result.usage.model,
                        "prompt_version": result.usage.prompt_version,
                        "notes": notes,
                        "error": None,
                    }
                )
            )
            record_run(u, "draft", result.usage, None, thread_id=draft.thread_id)
            u.commit()
        self.audit.write(
            "worker",
            "draft.written",
            draft.id,
            model=result.usage.model,
            cost=result.usage.cost_usd,
        )
        return updated

    def _fail(self, draft: Draft, error: str, usage) -> Draft:
        with self.db.uow() as u:
            current = u.drafts.get(draft.id)
            if current.status is DraftStatus.REQUESTED:
                current = u.drafts.update(
                    current.model_copy(update={"status": DraftStatus.DRAFT, "error": error[:500]})
                )
            record_run(u, "draft", usage, error[:500], thread_id=draft.thread_id)
            u.commit()
        return current

    def _gather(self, u, draft: Draft) -> DraftRequest:
        thread = u.threads.get(draft.thread_id)
        entity = u.entities.get(thread.entity_id).name if thread.entity_id else None
        items = sorted(u.items.list(thread_id=thread.id), key=lambda i: i.received_at)
        attachments: list[Attachment] = []
        size = 0
        for item in reversed(items[-RECENT_ORIGINALS:]):
            for doc in u.documents.list(item_id=item.id):
                try:
                    data = self.files.read(doc.storage_path)
                except (FileNotFoundError, ValueError):
                    continue
                if size + len(data) > MAX_ORIGINAL_BYTES:
                    continue
                size += len(data)
                attachments.append(Attachment(doc.filename, doc.mime_type, data))
        deadlines = [
            f"{d.due.isoformat()}: {d.title}"
            for d in sorted(u.deadlines.list(thread_id=thread.id), key=lambda d: d.due)
            if d.status is DeadlineStatus.OPEN
        ]
        earlier = [
            f"Subject: {d.subject}\n{d.body}"
            for d in u.drafts.list(thread_id=thread.id)
            if d.status in (DraftStatus.APPROVED, DraftStatus.EXPORTED) and d.id != draft.id
        ][-3:]
        return DraftRequest(
            instructions=draft.instructions,
            recipient=draft.recipient,
            thread_title=thread.title,
            module=thread.module,
            entity=entity,
            letters=[letter_summary(i) for i in items],
            attachments=list(reversed(attachments)),
            deadlines=deadlines,
            facts=[f.statement for f in u.facts.list(thread_id=thread.id)],
            earlier_drafts=earlier,
            current_draft=f"Subject: {draft.subject}\n{draft.body}" if draft.body.strip() else "",
            today=self.clock().astimezone(self.tz).date(),
        )
