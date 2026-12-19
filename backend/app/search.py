"""Find letters and threads by a piece of text.

Used by the search box (GET /api/search) and by the chat's search tool, so
both find the same things. A plain case-insensitive substring match over the
fields Michael would remember: title, sender, summary, references. At a few
hundred letters a year a scan through the DAO is fast enough; a full-text
index can replace it behind this function when it is not.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.dao.base import UnitOfWork
from app.domain.models import Item, ItemStatus, Thread

MIN_LENGTH = 2


class SearchTooShort(ValueError):
    pass


@dataclass(frozen=True)
class Found:
    letters: list[Item]  # newest first
    threads: list[Thread]  # most recently changed first
    more: bool  # True when either list was cut at the limit


def _norm(text: str) -> str:
    return " ".join(text.split()).casefold()


def search(u: UnitOfWork, text: str, limit: int = 25) -> Found:
    needle = _norm(text)
    if len(needle) < MIN_LENGTH:
        raise SearchTooShort(f"search for at least {MIN_LENGTH} characters")

    def hit(*values: object) -> bool:
        return any(needle in _norm(str(v)) for v in values if v)

    # References Michael accepted (and corrected) are nodes linked to the
    # documents; the reader's proposal stays on the cover sheet.
    by_reference = {
        d.item_id
        for r in u.references.list()
        if hit(r.value, r.label)
        for d in u.references.documents(r.id)
    }
    letters = []
    for i in u.items.list():
        if i.status is ItemStatus.REJECTED:
            continue
        cs = i.cover_sheet or {}
        refs = [r.get("value") for r in cs.get("references", []) if isinstance(r, dict)]
        if i.id in by_reference or hit(
            i.title,
            i.sender,
            cs.get("summary"),
            cs.get("sender_organisation"),
            cs.get("sender_name"),
            *refs,
        ):
            letters.append(i)
    letters.sort(key=lambda i: i.received_at, reverse=True)

    threads = [t for t in u.threads.list() if hit(t.title, t.summary)]
    threads.sort(key=lambda t: t.updated_at, reverse=True)

    more = len(letters) > limit or len(threads) > limit
    return Found(letters=letters[:limit], threads=threads[:limit], more=more)
