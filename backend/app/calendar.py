"""The private ICS feed: open deadlines as all-day events, so they show in
Michael's own calendar app. The feed URL carries a random token (calendar apps
cannot log in with a passkey); only its hash is stored, and rotating it
revokes the old URL. It is reachable over the VPN only, like the rest."""

from __future__ import annotations

import hashlib
import secrets
from datetime import UTC, date, datetime, timedelta

from app.domain.models import Deadline, Thread

PRODID = "-//Digital secretary//Deadlines//EN"


def new_token() -> tuple[str, str]:
    """(token for the URL, hash to store)."""
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace(";", "\\;")
        .replace(",", "\\,")
        .replace("\r\n", "\\n")
        .replace("\n", "\\n")
    )


def _fold(line: str) -> str:
    """RFC 5545: lines of at most 75 octets, continued with a leading space."""
    raw = line.encode()
    if len(raw) <= 75:
        return line
    parts, start = [], 0
    while start < len(raw):
        end = min(start + (75 if start == 0 else 74), len(raw))
        while end < len(raw) and (raw[end] & 0xC0) == 0x80:  # don't split a UTF-8 character
            end -= 1
        parts.append(raw[start:end].decode())
        start = end
    return "\r\n ".join(parts)


def ics(
    deadlines: list[Deadline],
    threads: dict[str, Thread],
    origin: str,
    host: str,
    now: datetime | None = None,
    remind_days: int = 3,
) -> str:
    stamp = (now or datetime.now(UTC)).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        f"PRODID:{PRODID}",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        "X-WR-CALNAME:Secretary deadlines",
        "REFRESH-INTERVAL;VALUE=DURATION:PT1H",
    ]
    for d in sorted(deadlines, key=lambda x: (x.due, x.id)):
        thread = threads.get(d.thread_id or "")
        summary = d.title + (f" ({thread.title})" if thread else "")
        link = f"{origin}/#/threads/{thread.id}" if thread else f"{origin}/#/calendar"
        lines += [
            "BEGIN:VEVENT",
            f"UID:{d.id}@{host}",
            f"DTSTAMP:{stamp}",
            f"DTSTART;VALUE=DATE:{d.due:%Y%m%d}",
            f"DTEND;VALUE=DATE:{d.due + timedelta(days=1):%Y%m%d}",
            f"SUMMARY:{_escape(summary)}",
            f"DESCRIPTION:{_escape('Open in the secretary: ' + link)}",
            f"URL:{link}",
            "TRANSP:TRANSPARENT",
            "BEGIN:VALARM",
            "ACTION:DISPLAY",
            f"DESCRIPTION:{_escape(summary)}",
            f"TRIGGER:-P{remind_days}D",
            "END:VALARM",
            "END:VEVENT",
        ]
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def feed_window(today: date) -> tuple[date, date]:
    """Recent past (so a just-missed deadline still shows) and the year ahead."""
    return today - timedelta(days=60), today + timedelta(days=400)
