"""Deadlines, the calendar, the private ICS feed and the Today overview."""

from __future__ import annotations

import json
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.deps import PROTECTED, audit, current_user, get_or_404, uow
from app.audit import AuditLog
from app.calendar import feed_window, hash_token, ics, new_token
from app.dao.base import UnitOfWork
from app.domain.models import Deadline, DeadlineStatus, Draft, DraftStatus, ItemStatus, User
from app.stats import month_bounds

router = APIRouter(prefix="/api", tags=["calendar"], dependencies=PROTECTED)
BACKUP_STATUS = "backup-status.json"  # in the audit volume, see deploy/backup/backup.sh
feed = APIRouter(prefix="/api", tags=["calendar"])  # token in the URL, no session


class DeadlineView(BaseModel):
    deadline: Deadline
    thread_title: str | None


class DeadlineCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due: date
    thread_id: str | None = None


class DeadlinePatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    due: date | None = None
    status: DeadlineStatus | None = None


def _views(u: UnitOfWork, rows: list[Deadline]) -> list[DeadlineView]:
    titles = {t.id: t.title for t in u.threads.list()}
    return [DeadlineView(deadline=d, thread_title=titles.get(d.thread_id or "")) for d in rows]


@router.get("/deadlines", response_model=list[DeadlineView])
def list_deadlines(
    start: date,
    end: date,
    status: DeadlineStatus | None = None,
    u: UnitOfWork = Depends(uow),
) -> list[DeadlineView]:
    if end < start or (end - start).days > 800:
        raise HTTPException(422, "pick a range of at most about two years")
    return _views(u, u.deadlines.due_between(start, end, status=status))


@router.post("/deadlines", response_model=Deadline, status_code=201)
def create_deadline(
    body: DeadlineCreate,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Deadline:
    if body.thread_id:
        get_or_404(u.threads.get, body.thread_id, "thread")
    d = u.deadlines.create(Deadline(**body.model_dump()))
    u.commit()
    log.write(user.id, "deadline.create", d.id, due=d.due.isoformat())
    return d


@router.patch("/deadlines/{deadline_id}", response_model=Deadline)
def patch_deadline(
    deadline_id: str,
    body: DeadlinePatch,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> Deadline:
    d = get_or_404(u.deadlines.get, deadline_id, "deadline")
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    d = u.deadlines.update(d.model_copy(update=changes))
    u.commit()
    log.write(user.id, "deadline.update", d.id, **{k: str(v) for k, v in changes.items()})
    return d


class FeedLink(BaseModel):
    url: str


@router.post("/calendar/feed", response_model=FeedLink)
def rotate_feed(
    request: Request,
    u: UnitOfWork = Depends(uow),
    log: AuditLog = Depends(audit),
    user: User = Depends(current_user),
) -> FeedLink:
    """A new private feed URL. The old one stops working. Shown once."""
    token, digest = new_token()
    u.users.update(user.model_copy(update={"calendar_token_hash": digest}))
    u.commit()
    log.write(user.id, "calendar.feed_rotated", user.id)
    return FeedLink(url=f"{request.app.state.settings.origin}/api/calendar/{token}.ics")


@feed.get("/calendar/{token}.ics", include_in_schema=False)
def calendar_feed(token: str, request: Request, u: UnitOfWork = Depends(uow)) -> Response:
    user = u.users.find_by_calendar_token_hash(hash_token(token))
    if user is None or user.disabled:
        raise HTTPException(404)
    start, end = feed_window(request.app.state.settings.today())
    rows = u.deadlines.due_between(start, end, status=DeadlineStatus.OPEN)
    threads = {t.id: t for t in u.threads.list()}
    settings = request.app.state.settings
    body = ics(rows, threads, settings.origin, settings.host)
    return Response(
        body,
        media_type="text/calendar; charset=utf-8",
        headers={"Cache-Control": "private, max-age=300", "X-Robots-Tag": "noindex"},
    )


class InboxCounts(BaseModel):
    to_check: int
    being_read: int
    failed: int


class DraftLine(BaseModel):
    draft: Draft
    thread_title: str | None


class Today(BaseModel):
    overdue: list[DeadlineView]
    due_soon: list[DeadlineView]  # the next 14 days
    inbox: InboxCounts
    approvals: list[DraftLine]  # written, waiting for Michael to check and approve
    to_export: list[DraftLine]  # approved, not yet exported for sending
    month_cost_usd: float
    monthly_budget_usd: float | None  # the worker pauses reading and drafting at this
    last_backup: date | None  # written by deploy/backup/backup.sh when it succeeds


def _last_backup(audit_dir) -> date | None:
    try:
        return date.fromisoformat(json.loads((audit_dir / BACKUP_STATUS).read_text())["date"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


@router.get("/today", response_model=Today)
def today(request: Request, u: UnitOfWork = Depends(uow)) -> Today:
    t = request.app.state.settings.today()
    open_ = DeadlineStatus.OPEN
    overdue = u.deadlines.due_between(t - timedelta(days=365), t - timedelta(days=1), open_)
    soon = u.deadlines.due_between(t, t + timedelta(days=14), open_)
    month_start, next_month = month_bounds(t)
    titles = {th.id: th.title for th in u.threads.list()}

    def lines(status: DraftStatus) -> list[DraftLine]:
        rows = sorted(u.drafts.list(status=status), key=lambda d: d.updated_at)
        return [DraftLine(draft=d, thread_title=titles.get(d.thread_id)) for d in rows]

    return Today(
        overdue=_views(u, overdue),
        due_soon=_views(u, soon),
        inbox=InboxCounts(
            to_check=len(u.items.list(status=ItemStatus.PROPOSED)),
            being_read=len(u.items.list(status=ItemStatus.NEW))
            + len(u.items.list(status=ItemStatus.PROCESSING)),
            failed=len(u.items.list(status=ItemStatus.FAILED)),
        ),
        approvals=lines(DraftStatus.DRAFT),
        to_export=lines(DraftStatus.APPROVED),
        month_cost_usd=u.model_runs.usage_between(month_start, next_month).cost_usd,
        monthly_budget_usd=request.app.state.settings.monthly_budget_usd,
        last_backup=_last_backup(request.app.state.settings.audit_dir),
    )
