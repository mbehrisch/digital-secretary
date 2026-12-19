"""Calendar rules: deadlines that come back every period, made ahead of time.

A rule from a module manifest (say "VAT return, due the last day of the month
after each quarter") is switched on per entity. `apply()` then makes the
deadlines that fall due within the horizon, once each: every deadline a rule
makes carries a key of rule, entity and period, so running it again, or Michael
cancelling one, never brings a duplicate back.
"""

from __future__ import annotations

import calendar
from dataclasses import dataclass
from datetime import date

from app.dao.base import UnitOfWork
from app.domain.models import Deadline, Entity
from app.modules import CalendarRule, Module, calendar_rules

# Far enough to plan ahead, near enough to keep the calendar readable. A yearly
# return shows up a year ahead; a monthly one four months ahead.
HORIZON_DAYS = {"monthly": 120, "quarterly": 120, "yearly": 366}
MONTHS = {"monthly": 1, "quarterly": 3, "yearly": 12}


@dataclass(frozen=True)
class Occurrence:
    period: str  # "2026-12", "2026-Q4", "2026"
    label: str  # "December 2026", "Q4 2026", "2026"
    due: date


def _add_months(year: int, month: int, n: int) -> tuple[int, int]:
    total = year * 12 + (month - 1) + n
    return total // 12, total % 12 + 1


def _occurrence(rule: CalendarRule, year: int, start_month: int) -> Occurrence:
    step = MONTHS[rule.repeat]
    end_year, end_month = _add_months(year, start_month, step - 1)
    y, m = _add_months(end_year, end_month, rule.due.months_after_end)
    last = calendar.monthrange(y, m)[1]
    due = date(y, m, last if rule.due.day == "last" else rule.due.day)
    if rule.repeat == "monthly":
        name = date(year, start_month, 1).strftime("%B")
        return Occurrence(f"{year}-{start_month:02d}", f"{name} {year}", due)
    if rule.repeat == "quarterly":
        q = (start_month - 1) // 3 + 1
        return Occurrence(f"{year}-Q{q}", f"Q{q} {year}", due)
    return Occurrence(str(year), str(year), due)


def occurrences(
    rule: CalendarRule, today: date, horizon_days: int | None = None
) -> list[Occurrence]:
    """Occurrences due from today up to the horizon, oldest first."""
    horizon_days = HORIZON_DAYS[rule.repeat] if horizon_days is None else horizon_days
    step = MONTHS[rule.repeat]
    # Start far enough back that a period ended long ago but still due counts.
    y, m = _add_months(today.year, 1, -(rule.due.months_after_end + 12 + step))
    m = (m - 1) // step * step + 1  # align to the period start
    out = []
    for _ in range(64):
        occ = _occurrence(rule, y, m)
        if (occ.due - today).days > horizon_days:
            break
        if occ.due >= today:
            out.append(occ)
        y, m = _add_months(y, m, step)
    return out


def rule_key(rule: CalendarRule, entity: Entity, occ: Occurrence) -> str:
    return f"{rule.id}|{entity.id}|{occ.period}"


def apply(u: UnitOfWork, modules: tuple[Module, ...], today: date) -> list[Deadline]:
    """Make the missing deadlines for every enabled rule. Idempotent."""
    rules = calendar_rules(modules)
    made: list[Deadline] = []
    for entity in u.entities.list():
        for rule_id in entity.calendar_rules:
            rule = rules.get(rule_id)
            if rule is None or entity.kind not in rule.for_kinds:
                continue  # module removed, or not for this kind: the rule simply stops
            for occ in occurrences(rule, today):
                key = rule_key(rule, entity, occ)
                if u.deadlines.list(rule_key=key):
                    continue
                title = rule.title.format(period=occ.label, entity=entity.name)
                made.append(u.deadlines.create(Deadline(title=title, due=occ.due, rule_key=key)))
    return made
