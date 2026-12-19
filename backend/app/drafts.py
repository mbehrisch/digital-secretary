"""Draft life cycle. Claude writes (worker), Michael edits and approves, the app
exports a file for him to send himself. There is no send step anywhere.

    requested -> draft -> approved -> exported
                   ^  edit resets an approval  |
                 discarded (from any but exported)
"""

from __future__ import annotations

from email.message import EmailMessage
from email.utils import formatdate

from app.dao.base import UnitOfWork
from app.domain.models import Draft, DraftStatus, User, now


class DraftError(ValueError):
    pass


def request(uow: UnitOfWork, thread_id: str, instructions: str, recipient: str = "") -> Draft:
    uow.threads.get(thread_id)  # NotFound -> 404
    return uow.drafts.create(
        Draft(
            thread_id=thread_id,
            instructions=instructions.strip(),
            recipient=recipient.strip(),
            status=DraftStatus.REQUESTED,
        )
    )


def edit(uow: UnitOfWork, draft_id: str, changes: dict) -> Draft:
    d = uow.drafts.get(draft_id)
    if d.status not in (DraftStatus.DRAFT, DraftStatus.APPROVED):
        raise DraftError(f"a {d.status.value} draft cannot be edited")
    # Changing an approved text withdraws the approval: what is exported is
    # always exactly what was approved.
    return uow.drafts.update(
        d.model_copy(
            update={
                **changes,
                "status": DraftStatus.DRAFT,
                "approved_by": None,
                "approved_at": None,
            }
        )
    )


def approve(uow: UnitOfWork, draft_id: str, user: User) -> Draft:
    d = uow.drafts.get(draft_id)
    if d.status is not DraftStatus.DRAFT:
        raise DraftError(f"a {d.status.value} draft cannot be approved")
    if not d.body.strip():
        raise DraftError("the draft is empty")
    return uow.drafts.update(
        d.model_copy(
            update={"status": DraftStatus.APPROVED, "approved_by": user.id, "approved_at": now()}
        )
    )


def redraft(uow: UnitOfWork, draft_id: str, instructions: str) -> Draft:
    d = uow.drafts.get(draft_id)
    if d.status in (DraftStatus.EXPORTED, DraftStatus.REQUESTED):
        raise DraftError(f"a {d.status.value} draft cannot be redrafted")
    more = instructions.strip()
    return uow.drafts.update(
        d.model_copy(
            update={
                "status": DraftStatus.REQUESTED,
                "instructions": (d.instructions + "\n\nChanges asked: " + more).strip()
                if more
                else d.instructions,
                "approved_by": None,
                "approved_at": None,
                "notes": "",
                "error": None,
            }
        )
    )


def discard(uow: UnitOfWork, draft_id: str) -> Draft:
    d = uow.drafts.get(draft_id)
    if d.status is DraftStatus.EXPORTED:
        raise DraftError("an exported draft stays as a record")
    return uow.drafts.update(d.model_copy(update={"status": DraftStatus.DISCARDED}))


def export(uow: UnitOfWork, draft_id: str, fmt: str) -> tuple[Draft, bytes, str, str]:
    """(draft, content, media type, file name). Only approved text leaves the app."""
    d = uow.drafts.get(draft_id)
    if d.status not in (DraftStatus.APPROVED, DraftStatus.EXPORTED):
        raise DraftError("approve the draft before exporting it")
    stem = "".join(c if c.isalnum() or c in " -_" else "_" for c in d.subject)[:60] or "draft"
    if fmt == "eml":
        msg = EmailMessage()
        if "@" in d.recipient and "\n" not in d.recipient:
            try:
                msg["To"] = d.recipient
            except (ValueError, IndexError):  # not an address after all: leave To empty
                pass
        msg["Subject"] = " ".join(d.subject.split())
        msg["Date"] = formatdate(localtime=True)
        msg["X-Unsent"] = "1"  # mail apps open it as a new message to check and send
        msg.set_content(d.body)
        content, media, name = bytes(msg), "message/rfc822", f"{stem}.eml"
    elif fmt == "txt":
        text = (
            f"To: {d.recipient}\n" if d.recipient else ""
        ) + f"Subject: {d.subject}\n\n{d.body}\n"
        content, media, name = text.encode(), "text/plain; charset=utf-8", f"{stem}.txt"
    else:
        raise DraftError("format must be eml or txt")
    if d.status is not DraftStatus.EXPORTED:
        d = uow.drafts.update(d.model_copy(update={"status": DraftStatus.EXPORTED}))
    return d, content, media, name
