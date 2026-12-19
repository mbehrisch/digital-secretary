"""Inbox: upload, list, accept, reject, retry; and the originals themselves."""

from __future__ import annotations

from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel

from app import inbox, stats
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
from app.dao.base import NotFound, UnitOfWork
from app.domain.models import Document, Item, ItemSource, ItemStatus, User, now
from app.files import MAX_BYTES, FileStore
from app.intake import Part, ingest
from app.modules import Module

router = APIRouter(prefix="/api", tags=["inbox"], dependencies=PROTECTED)


class ItemView(BaseModel):
    item: Item
    documents: list[Document]
    cost_usd: float


class UploadResult(BaseModel):
    items: list[ItemView]
    duplicates: list[str]
    refused: list[str]


def _view(u: UnitOfWork, item: Item) -> ItemView:
    runs = u.model_runs.list(item_id=item.id)
    return ItemView(
        item=item,
        documents=u.documents.list(item_id=item.id),
        cost_usd=round(sum(r.cost_usd for r in runs), 4),
    )


@router.post("/items", response_model=UploadResult, status_code=201)
async def upload(
    files_in: Annotated[list[UploadFile], File(alias="files")],
    file_under: Annotated[str | None, Form()] = None,
    u: UnitOfWork = Depends(uow),
    store: FileStore = Depends(files),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> UploadResult:
    """Each file becomes its own item, like letters dropped on the desk one by one."""
    if file_under:
        get_or_404(u.threads.get, file_under, "thread")
    result = UploadResult(items=[], duplicates=[], refused=[])
    for f in files_in[:50]:
        data = await f.read(MAX_BYTES + 1)
        name = f.filename or "upload"
        got = ingest(
            u,
            store,
            ItemSource.UPLOAD,
            title=name,
            parts=[Part(name, data)],
            file_under=file_under,
        )
        result.duplicates += got.duplicates
        result.refused += got.refused
        if got.item:
            result.items.append(ItemView(item=got.item, documents=got.documents, cost_usd=0))
    u.commit()
    for v in result.items:
        log.write(user.id, "item.upload", v.item.id, files=[d.filename for d in v.documents])
    return result


@router.get("/items", response_model=list[ItemView])
def list_items(
    status: str | None = None,
    thread_id: str | None = None,
    u: UnitOfWork = Depends(uow),
) -> list[ItemView]:
    """status: one status or several, comma-separated, e.g. new,processing,proposed."""
    wanted = [ItemStatus(s) for s in status.split(",")] if status else list(ItemStatus)
    rows: list[Item] = []
    for s in wanted:
        rows += u.items.list(status=s, thread_id=thread_id) if thread_id else u.items.list(status=s)
    rows.sort(key=lambda i: i.received_at, reverse=True)
    return [_view(u, i) for i in rows]


@router.get("/items/{item_id}", response_model=ItemView)
def get_item(item_id: str, u: UnitOfWork = Depends(uow)) -> ItemView:
    return _view(u, get_or_404(u.items.get, item_id, "item"))


def _decide(fn, u: UnitOfWork, log: AuditLog, user: User, item_id: str, action: str, **kw):
    try:
        item = fn(u, item_id, **kw)
    except NotFound as e:
        raise HTTPException(404, f"not found: {e}") from None
    except inbox.InboxError as e:
        raise HTTPException(409, str(e)) from None
    view = _view(u, item)  # before commit: a committed unit of work is closed
    u.commit()
    log.write(user.id, action, item.id, thread=item.thread_id)
    return view


@router.post("/items/{item_id}/accept", response_model=ItemView)
def accept(
    item_id: str,
    body: inbox.AcceptRequest,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
    mods: tuple[Module, ...] = Depends(modules),
) -> ItemView:
    return _decide(
        inbox.accept,
        u,
        log,
        user,
        item_id,
        "item.accept",
        req=body,
        modules=mods,
    )


@router.post("/items/{item_id}/move", response_model=ItemView)
def move(
    item_id: str,
    body: inbox.MoveRequest,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> ItemView:
    """File an accepted letter in another thread."""
    return _decide(inbox.move, u, log, user, item_id, "item.move", req=body)


@router.post("/items/{item_id}/reject", response_model=ItemView)
def reject(
    item_id: str,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> ItemView:
    return _decide(inbox.reject, u, log, user, item_id, "item.reject")


@router.post("/items/{item_id}/retry", response_model=ItemView)
def retry(
    item_id: str,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> ItemView:
    return _decide(inbox.retry, u, log, user, item_id, "item.retry")


# Originals are untrusted. They are served only in the formats intake allows,
# never sniffed by the browser, and inside a CSP sandbox so a crafted PDF or
# text file cannot run script in the app's origin.
_SERVE_AS = {
    "message/rfc822": "text/plain; charset=utf-8",
    "text/plain": "text/plain; charset=utf-8",
}


@router.get("/documents/{document_id}/original")
def original(
    document_id: str,
    download: bool = False,
    u: UnitOfWork = Depends(uow),
    store: FileStore = Depends(files),
) -> Response:
    doc: Document = get_or_404(u.documents.get, document_id, "document")
    try:
        data = store.read(doc.storage_path)
    except (FileNotFoundError, ValueError):
        raise HTTPException(410, "original missing from the archive") from None
    disposition = "attachment" if download else "inline"
    headers = {
        "Content-Disposition": content_disposition(disposition, doc.filename),
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "private, max-age=3600",
        # Browsers show PDFs in their own viewer, outside the page's origin, and
        # refuse to show them at all under a sandbox policy.
        "Content-Security-Policy": "default-src 'none'"
        if doc.mime_type == "application/pdf"
        else "sandbox; default-src 'none'; img-src 'self' data:; style-src 'unsafe-inline'",
    }
    return Response(data, media_type=_SERVE_AS.get(doc.mime_type, doc.mime_type), headers=headers)


@router.get("/stats/reading", response_model=stats.ReadingStats)
def reading_stats(days: int = 30, u: UnitOfWork = Depends(uow)) -> stats.ReadingStats:
    """How well Claude read what arrived in the last `days` days."""
    if not 1 <= days <= 3660:
        raise HTTPException(422, "days: 1 to 3660")
    end = now() + timedelta(seconds=1)
    return stats.reading(u, end - timedelta(days=days), end)
