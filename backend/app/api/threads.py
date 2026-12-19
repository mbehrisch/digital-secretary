"""Threads, entities and modules."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import dossier, rules
from app.api.deps import (
    PROTECTED,
    audit,
    content_disposition,
    current_user,
    files,
    get_or_404,
    modules,
    uow,
)
from app.audit import AuditLog
from app.dao.base import UnitOfWork
from app.domain.models import (
    ChatMessage,
    ChatRole,
    ChatStatus,
    ChecklistItem,
    Contact,
    Deadline,
    Document,
    Draft,
    Entity,
    Fact,
    Item,
    Reference,
    Thread,
    ThreadStatus,
    User,
    now,
)
from app.files import FileStore
from app.modules import Module, calendar_rules, thread_template

router = APIRouter(prefix="/api", tags=["threads"], dependencies=PROTECTED)


class ThreadCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    module: str
    entity_id: str | None = None
    summary: str = ""
    template: str | None = None  # a module thread template; its checklist is copied in


class StepIn(BaseModel):
    text: str = Field(min_length=1, max_length=300)
    done: bool = False


class ThreadPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    status: ThreadStatus | None = None
    summary: str | None = Field(default=None, max_length=5000)  # Michael's notes
    entity_id: str | None = None
    checklist: list[StepIn] | None = Field(default=None, max_length=50)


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
    references: list[Reference]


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
    checklist: list[ChecklistItem] = []
    if body.template:
        tpl = thread_template(mods, body.template)
        if tpl is None or not tpl.id.startswith(body.module + "."):
            raise HTTPException(422, f"no template {body.template} in module {body.module}")
        checklist = [ChecklistItem(text=x) for x in tpl.checklist]
    t = u.threads.create(Thread(**body.model_dump(), checklist=checklist))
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
        references=u.references.for_thread(t.id),
    )


@router.get("/threads/{thread_id}/dossier")
def download_dossier(
    thread_id: str,
    u: UnitOfWork = Depends(uow),
    store: FileStore = Depends(files),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Response:
    """The thread as a .zip (originals and an overview) for Michael to pass on himself."""
    get_or_404(u.threads.get, thread_id, "thread")
    try:
        name, data = dossier.build(u, store, thread_id, now())
    except dossier.DossierTooLarge as e:
        raise HTTPException(413, str(e)) from None
    log.write(user.id, "thread.dossier", thread_id, bytes=len(data))
    return Response(
        data,
        media_type="application/zip",
        headers={
            "Content-Disposition": content_disposition("attachment", name),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "no-store",
        },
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
    if "checklist" in changes:
        changes["checklist"] = [
            ChecklistItem(text=" ".join(c.text.split()), done=c.done) for c in body.checklist or []
        ]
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


class EntityRules(BaseModel):
    calendar_rules: list[str] = Field(max_length=50)


class RulesApplied(BaseModel):
    entity: Entity
    deadlines_made: list[Deadline]


@router.put("/entities/{entity_id}/rules", response_model=RulesApplied)
def set_entity_rules(
    entity_id: str,
    body: EntityRules,
    request: Request,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
    mods: tuple[Module, ...] = Depends(modules),
) -> RulesApplied:
    """Switch calendar rules on or off for an entity, and make the deadlines due
    soon. Switching a rule off keeps the deadlines it made; cancel them by hand."""
    ent = get_or_404(u.entities.get, entity_id, "entity")
    known = calendar_rules(mods)
    wanted = list(dict.fromkeys(body.calendar_rules))
    if unknown := [r for r in wanted if r not in known]:
        raise HTTPException(422, f"unknown calendar rules: {', '.join(unknown)}")
    if wrong := [r for r in wanted if ent.kind not in known[r].for_kinds]:
        raise HTTPException(422, f"not for a {ent.kind}: {', '.join(wrong)}")
    ent = u.entities.update(ent.model_copy(update={"calendar_rules": wanted}))
    made = rules.apply(u, mods, request.app.state.settings.today())
    u.commit()
    log.write(user.id, "entity.rules", ent.id, rules=wanted, made=len(made))
    return RulesApplied(entity=ent, deadlines_made=made)


class ChatAsk(BaseModel):
    text: str = Field(min_length=1, max_length=4000)


@router.get("/threads/{thread_id}/chat", response_model=list[ChatMessage])
def get_chat(thread_id: str, u: UnitOfWork = Depends(uow)) -> list[ChatMessage]:
    get_or_404(u.threads.get, thread_id, "thread")
    return sorted(u.chat.list(thread_id=thread_id), key=lambda m: m.created_at)


@router.post("/threads/{thread_id}/chat", response_model=ChatMessage, status_code=201)
def ask_in_chat(
    thread_id: str,
    body: ChatAsk,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> ChatMessage:
    """A question for Claude about this thread. The worker answers it; Claude
    can only look things up."""
    get_or_404(u.threads.get, thread_id, "thread")
    m = u.chat.create(
        ChatMessage(
            thread_id=thread_id,
            role=ChatRole.USER,
            text=body.text.strip(),
            status=ChatStatus.PENDING,
        )
    )
    u.commit()
    log.write(user.id, "chat.ask", m.id, thread=thread_id)
    return m
