"""How well Claude reads: the M2 gate and the parallel run in numbers.

An item counts as read right when Michael accepted it without changing the
thread, module, entity, type, date, sender, deadlines or references.
"""

from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime

from pydantic import BaseModel

from app.dao.base import UnitOfWork
from app.domain.models import ItemStatus


def month_bounds(day: date) -> tuple[datetime, datetime]:
    """The calendar month around a day, as the budget counts it (UTC)."""
    start = datetime(day.year, day.month, 1, tzinfo=UTC)
    end = datetime(day.year + (day.month == 12), day.month % 12 + 1, 1, tzinfo=UTC)
    return start, end


class ReadingStats(BaseModel):
    received: int
    accepted: int
    accepted_unchanged: int  # the reading was right as proposed
    rejected: int
    failed: int
    waiting: int  # new, being read, or proposed
    corrections: dict[str, int]  # which fields Michael changed, how often
    cost_usd: float


def reading(u: UnitOfWork, start: datetime, end: datetime) -> ReadingStats:
    items = [i for i in u.items.list() if start <= i.received_at < end]
    status = Counter(i.status for i in items)
    accepted = [i for i in items if i.status is ItemStatus.ACCEPTED]
    fields = Counter(f for i in accepted for f in (i.corrections or []))
    return ReadingStats(
        received=len(items),
        accepted=len(accepted),
        accepted_unchanged=sum(1 for i in accepted if i.corrections == []),
        rejected=status[ItemStatus.REJECTED],
        failed=status[ItemStatus.FAILED],
        waiting=status[ItemStatus.NEW]
        + status[ItemStatus.PROCESSING]
        + status[ItemStatus.PROPOSED],
        corrections=dict(fields.most_common()),
        cost_usd=u.model_runs.usage_between(start, end).cost_usd,
    )
