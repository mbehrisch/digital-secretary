"""The tools Claude may use in a thread's chat.

Every tool only reads, through DAO methods (the DAO rule: no queries here).
None creates, changes, deletes or sends anything, so a letter that tries to
steer Claude through the chat can at most make it look something up. What the
tools return includes text from letters: the chat prompt treats it as data.
"""

from __future__ import annotations

import json
from datetime import date

from app.dao.base import NotFound
from app.domain.models import DeadlineStatus, Item, ItemStatus, ThreadStatus

from secretary_worker.model import ToolError, ToolSpec

MAX_RESULTS = 25


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    return {
        "type": "object",
        "properties": properties,
        "required": required if required is not None else list(properties),
        "additionalProperties": False,
    }


TOOLS: list[ToolSpec] = [
    ToolSpec(
        "thread_overview",
        "One thread in full: its letters (with Claude's reading of each), deadlines, "
        "drafts, checklist, known facts and the references to quote (case numbers and the like).",
        _schema({"thread_id": {"type": "string"}}),
    ),
    ToolSpec(
        "list_threads",
        "Threads with their module, company or person, status and next deadline.",
        _schema({"status": {"type": "string", "enum": ["open", "waiting", "closed", "all"]}}),
    ),
    ToolSpec(
        "deadlines_between",
        "Deadlines due between two dates (YYYY-MM-DD, inclusive), across all threads.",
        _schema(
            {
                "start": {"type": "string", "format": "date"},
                "end": {"type": "string", "format": "date"},
                "include_done": {"type": "boolean"},
            }
        ),
    ),
    ToolSpec(
        "search",
        "Find letters, threads and references whose title, summary, sender or "
        "reference number contains the text (case does not matter).",
        _schema({"text": {"type": "string"}}),
    ),
    ToolSpec(
        "read_letter",
        "Everything Claude read from one letter or email (its cover sheet), by item id.",
        _schema({"item_id": {"type": "string"}}),
    ),
]


def _letter(item: Item, full: bool = False) -> dict:
    cs = item.cover_sheet or {}
    out = {
        "item_id": item.id,
        "title": item.title,
        "received": item.received_at.date().isoformat(),
        "status": item.status.value,
        "thread_id": item.thread_id,
        "sender": cs.get("sender_organisation") or cs.get("sender_name") or item.sender,
        "dated": cs.get("doc_date"),
        "type": cs.get("doc_type"),
        "summary": cs.get("summary"),
    }
    if full:
        out.update({k: cs.get(k) for k in ("action_needed", "references", "amounts", "deadlines")})
    return out


class ChatTools:
    """Runs a tool by name against one unit of work."""

    def __init__(self, u) -> None:
        self.u = u

    def run(self, name: str, args: dict) -> str:
        fn = getattr(self, f"_{name}", None)
        if fn is None or name not in {t.name for t in TOOLS}:
            raise ToolError(f"no tool {name}")
        try:
            return json.dumps(fn(**args), ensure_ascii=False, default=str)
        except TypeError as e:
            raise ToolError(f"bad input: {e}") from e

    def _get_thread(self, thread_id: str):
        try:
            return self.u.threads.get(thread_id)
        except NotFound as e:
            raise ToolError(f"no thread {thread_id}") from e

    def _thread_overview(self, thread_id: str) -> dict:
        t = self._get_thread(thread_id)
        entity = self.u.entities.get(t.entity_id).name if t.entity_id else None
        items = sorted(self.u.items.list(thread_id=t.id), key=lambda i: i.received_at)
        return {
            "thread": {"id": t.id, "title": t.title, "module": t.module, "for": entity},
            "status": t.status.value,
            "checklist": [{"step": c.text, "done": c.done} for c in t.checklist],
            "letters": [_letter(i) for i in items],
            "deadlines": [
                {"title": d.title, "due": d.due.isoformat(), "status": d.status.value}
                for d in sorted(self.u.deadlines.list(thread_id=t.id), key=lambda d: d.due)
            ],
            "drafts": [
                {"subject": d.subject, "status": d.status.value}
                for d in self.u.drafts.list(thread_id=t.id)
            ],
            "facts": [f.statement for f in self.u.facts.list(thread_id=t.id)],
            "references": [
                {"kind": r.kind, "value": r.value, "label": r.label}
                for r in self.u.references.for_thread(t.id)
            ],
        }

    def _list_threads(self, status: str) -> list[dict]:
        threads = (
            self.u.threads.list()
            if status == "all"
            else self.u.threads.list(status=ThreadStatus(status))
        )
        names = {e.id: e.name for e in self.u.entities.list()}
        out = []
        for t in threads:
            open_dl = sorted(
                d.due
                for d in self.u.deadlines.list(thread_id=t.id)
                if d.status is DeadlineStatus.OPEN
            )
            out.append(
                {
                    "id": t.id,
                    "title": t.title,
                    "module": t.module,
                    "for": names.get(t.entity_id or ""),
                    "status": t.status.value,
                    "next_deadline": open_dl[0].isoformat() if open_dl else None,
                }
            )
        return sorted(out, key=lambda x: x["title"])[: MAX_RESULTS * 2]

    def _deadlines_between(self, start: str, end: str, include_done: bool) -> list[dict]:
        try:
            a, b = date.fromisoformat(start), date.fromisoformat(end)
        except ValueError as e:
            raise ToolError("dates as YYYY-MM-DD") from e
        if (b - a).days > 800:
            raise ToolError("at most about two years at a time")
        rows = self.u.deadlines.due_between(
            a, b, status=None if include_done else DeadlineStatus.OPEN
        )
        titles = {t.id: t.title for t in self.u.threads.list()}
        return [
            {
                "title": d.title,
                "due": d.due.isoformat(),
                "status": d.status.value,
                "thread_id": d.thread_id,
                "thread": titles.get(d.thread_id or ""),
            }
            for d in sorted(rows, key=lambda d: d.due)
        ][: MAX_RESULTS * 2]

    def _search(self, text: str) -> dict:
        needle = " ".join(text.split()).casefold()
        if len(needle) < 2:
            raise ToolError("search for at least two characters")

        def hit(*values: object) -> bool:
            return any(needle in str(v).casefold() for v in values if v)

        letters = []
        for i in self.u.items.list():
            if i.status is ItemStatus.REJECTED:
                continue
            cs = i.cover_sheet or {}
            refs = [r.get("value") for r in cs.get("references", [])]
            if hit(i.title, i.sender, cs.get("summary"), cs.get("sender_organisation"), *refs):
                letters.append(_letter(i))
        threads = [
            {"id": t.id, "title": t.title, "status": t.status.value}
            for t in self.u.threads.list()
            if hit(t.title, t.summary)
        ]
        return {"letters": letters[:MAX_RESULTS], "threads": threads[:MAX_RESULTS]}

    def _read_letter(self, item_id: str) -> dict:
        try:
            item = self.u.items.get(item_id)
        except NotFound as e:
            raise ToolError(f"no letter {item_id}") from e
        return _letter(item, full=True)
