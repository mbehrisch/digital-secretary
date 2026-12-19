"""Threads, entities and modules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from app.api.deps import PROTECTED, audit, current_user, get_or_404, modules, uow
from app.audit import AuditLog
from app.dao.base import UnitOfWork
from app.domain.models import (
    Contact,
    Deadline,
    Document,
    Draft,
    Entity,
    Fact,
    Item,
    Thread,
    ThreadStatus,
    User,
)
from app.modules import Module

router = APIRouter(prefix="/api", tags=["threads"], dependencies=PROTECTED)


class ThreadCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    module: str
    entity_id: str | None = None
    summary: str = ""


class ThreadPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: ThreadStatus | None = None
    summary: str | None = None
    entity_id: str | None = None


class ThreadSummary(BaseModel):
    thread: Thread
    items: int
    open_deadlines: int
    next_due: str | None


class ThreadDetail(BaseModel):
    thread: Thread
    items: list[Item]
    documents: list[Document]
    deadlines: list[Deadline]
    drafts: list[Draft]
    facts: list[Fact]
    contacts: list[Contact]


@router.get("/threads", response_model=list[ThreadSummary])
def list_threads(
    module: str | None = None,
    status: ThreadStatus | None = None,
    u: UnitOfWork = Depends(uow),
) -> list[ThreadSummary]:
    filters: dict[str, object] = {}
    if module:
        filters["module"] = module
    if status:
        filters["status"] = status
    out = []
    for t in u.threads.list(**filters):
        open_dl = sorted(
            (d for d in u.deadlines.list(thread_id=t.id) if d.status.value == "open"),
            key=lambda d: d.due,
        )
        out.append(
            ThreadSummary(
                thread=t,
                items=len(u.items.list(thread_id=t.id)),
                open_deadlines=len(open_dl),
                next_due=open_dl[0].due.isoformat() if open_dl else None,
            )
        )
    out.sort(key=lambda s: (s.next_due is None, s.next_due or "", s.thread.title))
    return out


@router.post("/threads", response_model=Thread, status_code=201)
def create_thread(
    body: ThreadCreate,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
    mods: tuple[Module, ...] = Depends(modules),
) -> Thread:
    if body.module not in {m.id for m in mods}:
        raise HTTPException(422, f"unknown module {body.module}")
    if body.entity_id:
        get_or_404(u.entities.get, body.entity_id, "entity")
    t = u.threads.create(Thread(**body.model_dump()))
    u.commit()
    log.write(user.id, "thread.create", t.id, title=t.title)
    return t


@router.get("/threads/{thread_id}", response_model=ThreadDetail)
def get_thread(thread_id: str, u: UnitOfWork = Depends(uow)) -> ThreadDetail:
    t = get_or_404(u.threads.get, thread_id, "thread")
    return ThreadDetail(
        thread=t,
        items=u.items.list(thread_id=t.id),
        documents=u.documents.for_thread(t.id),
        deadlines=sorted(u.deadlines.list(thread_id=t.id), key=lambda d: d.due),
        drafts=u.drafts.list(thread_id=t.id),
        facts=u.facts.list(thread_id=t.id),
        contacts=u.threads.contacts(t.id),
    )


@router.patch("/threads/{thread_id}", response_model=Thread)
def patch_thread(
    thread_id: str,
    body: ThreadPatch,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Thread:
    t = get_or_404(u.threads.get, thread_id, "thread")
    changes = body.model_dump(exclude_unset=True)
    if changes.get("entity_id"):
        get_or_404(u.entities.get, changes["entity_id"], "entity")
    t = u.threads.update(t.model_copy(update=changes))
    u.commit()
    log.write(user.id, "thread.update", t.id, fields=sorted(changes))
    return t


@router.get("/entities", response_model=list[Entity])
def list_entities(u: UnitOfWork = Depends(uow)) -> list[Entity]:
    return u.entities.list()


@router.get("/modules", response_model=list[Module])
def list_modules(mods: tuple[Module, ...] = Depends(modules)) -> list[Module]:
    return list(mods)
