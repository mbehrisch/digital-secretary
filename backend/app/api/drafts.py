"""Drafts: ask Claude for one, edit, approve, export. Never send."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app import drafts
from app.api.deps import PROTECTED, audit, content_disposition, current_user, get_or_404, uow
from app.audit import AuditLog
from app.auth.routes import require_owner
from app.dao.base import NotFound, UnitOfWork
from app.domain.models import Draft, DraftStatus, User

router = APIRouter(prefix="/api", tags=["drafts"], dependencies=PROTECTED)


class DraftAsk(BaseModel):
    instructions: str = Field(min_length=1, max_length=4000)
    recipient: str = Field(default="", max_length=200)


class DraftEdit(BaseModel):
    subject: str | None = Field(default=None, max_length=300)
    body: str | None = Field(default=None, max_length=50_000)
    recipient: str | None = Field(default=None, max_length=200)


class Redraft(BaseModel):
    instructions: str = Field(default="", max_length=4000)


def _run(fn, u: UnitOfWork, log: AuditLog, user: User, action: str, *args) -> Draft:
    try:
        d = fn(u, *args)
    except NotFound as e:
        raise HTTPException(404, f"not found: {e}") from None
    except drafts.DraftError as e:
        raise HTTPException(409, str(e)) from None
    u.commit()
    log.write(user.id, action, d.id, thread=d.thread_id, status=d.status.value)
    return d


@router.get("/drafts", response_model=list[Draft])
def list_drafts(status: DraftStatus | None = None, u: UnitOfWork = Depends(uow)) -> list[Draft]:
    return u.drafts.list(status=status) if status else u.drafts.list()


@router.get("/drafts/{draft_id}", response_model=Draft)
def get_draft(draft_id: str, u: UnitOfWork = Depends(uow)) -> Draft:
    return get_or_404(u.drafts.get, draft_id, "draft")


@router.post("/threads/{thread_id}/drafts", response_model=Draft, status_code=201)
def ask(
    thread_id: str,
    body: DraftAsk,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Draft:
    return _run(
        drafts.request, u, log, user, "draft.request", thread_id, body.instructions, body.recipient
    )


@router.patch("/drafts/{draft_id}", response_model=Draft)
def edit(
    draft_id: str,
    body: DraftEdit,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Draft:
    changes = body.model_dump(exclude_none=True)
    return _run(drafts.edit, u, log, user, "draft.edit", draft_id, changes)


@router.post("/drafts/{draft_id}/approve", response_model=Draft)
def approve(
    draft_id: str,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(require_owner),
) -> Draft:
    return _run(drafts.approve, u, log, user, "draft.approve", draft_id, user)


@router.post("/drafts/{draft_id}/redraft", response_model=Draft)
def redraft(
    draft_id: str,
    body: Redraft,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Draft:
    return _run(drafts.redraft, u, log, user, "draft.redraft", draft_id, body.instructions)


@router.post("/drafts/{draft_id}/discard", response_model=Draft)
def discard(
    draft_id: str,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Draft:
    return _run(drafts.discard, u, log, user, "draft.discard", draft_id)


@router.get("/drafts/{draft_id}/export")
def export(
    draft_id: str,
    format: str = "eml",
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(require_owner),
) -> Response:
    """A file for Michael to open in his own mail app or editor and send himself."""
    try:
        d, content, media, name = drafts.export(u, draft_id, format)
    except NotFound:
        raise HTTPException(404, "draft not found") from None
    except drafts.DraftError as e:
        raise HTTPException(409, str(e)) from None
    u.commit()
    log.write(user.id, "draft.export", d.id, format=format)
    return Response(
        content,
        media_type=media,
        headers={
            "Content-Disposition": content_disposition("attachment", name),
            "X-Content-Type-Options": "nosniff",
        },
    )
