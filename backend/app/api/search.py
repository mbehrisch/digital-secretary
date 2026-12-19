"""The search box: letters and threads by a piece of text."""

from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.api.deps import PROTECTED, uow
from app.dao.base import UnitOfWork
from app.domain.models import ItemStatus, ThreadStatus
from app.search import SearchTooShort, search

router = APIRouter(prefix="/api", tags=["search"], dependencies=PROTECTED)


class LetterHit(BaseModel):
    item_id: str
    title: str
    received_at: datetime
    status: ItemStatus
    sender: str | None
    summary: str | None
    thread_id: str | None
    thread_title: str | None


class ThreadHit(BaseModel):
    id: str
    title: str
    module: str | None
    status: ThreadStatus


class SearchResult(BaseModel):
    letters: list[LetterHit]
    threads: list[ThreadHit]
    more: bool


@router.get("/search", response_model=SearchResult)
def find(q: str = Query(max_length=200), u: UnitOfWork = Depends(uow)) -> SearchResult:
    try:
        found = search(u, q)
    except SearchTooShort as e:
        raise HTTPException(422, str(e)) from e
    titles = {t.id: t.title for t in u.threads.list()}
    return SearchResult(
        letters=[
            LetterHit(
                item_id=i.id,
                title=i.title,
                received_at=i.received_at,
                status=i.status,
                sender=(i.cover_sheet or {}).get("sender_organisation") or i.sender,
                summary=(i.cover_sheet or {}).get("summary"),
                thread_id=i.thread_id,
                thread_title=titles.get(i.thread_id) if i.thread_id else None,
            )
            for i in found.letters
        ],
        threads=[
            ThreadHit(id=t.id, title=t.title, module=t.module, status=t.status)
            for t in found.threads
        ],
        more=found.more,
    )
