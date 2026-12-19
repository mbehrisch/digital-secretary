"""A thread as one .zip: the originals plus an overview, for Michael to hand
to an accountant or adviser himself. The app sends nothing; this is a file to
download, like an exported draft.

Only what Michael decided goes in: letters he filed in the thread, their
originals, the deadlines, the references and approved or exported drafts.
Draft texts that wait for approval stay out.
"""

from __future__ import annotations

import io
import re
import zipfile
from datetime import datetime

from app.dao.base import UnitOfWork
from app.domain.models import DraftStatus, ItemStatus
from app.files import FileStore

MAX_BYTES = 200 * 1024 * 1024  # far above a matter's letters; a guard, not a limit to reach


class DossierTooLarge(ValueError):
    pass


def _safe(name: str) -> str:
    name = re.sub(r"[^\w.\- ]+", "_", name, flags=re.UNICODE).strip(" .")
    return name[:100] or "file"


def build(u: UnitOfWork, store: FileStore, thread_id: str, made_at: datetime) -> tuple[str, bytes]:
    """(file name, zip bytes). Raises NotFound for an unknown thread."""
    thread = u.threads.get(thread_id)
    entity = u.entities.get(thread.entity_id).name if thread.entity_id else None
    items = sorted(
        (i for i in u.items.list(thread_id=thread.id) if i.status is ItemStatus.ACCEPTED),
        key=lambda i: i.received_at,
    )
    docs = u.documents.for_thread(thread.id)
    deadlines = sorted(u.deadlines.list(thread_id=thread.id), key=lambda d: d.due)
    references = u.references.for_thread(thread.id)
    drafts = [
        d
        for d in u.drafts.list(thread_id=thread.id)
        if d.status in (DraftStatus.APPROVED, DraftStatus.EXPORTED)
    ]

    lines = [f"# {thread.title}", ""]
    if entity:
        lines.append(f"For: {entity}")
    lines += [f"Status: {thread.status.value}", f"Made: {made_at:%Y-%m-%d %H:%M}", ""]
    if references:
        lines += ["## References", ""]
        lines += [
            f"- {r.kind}: {r.value}" + (f" ({r.label})" if r.label else "") for r in references
        ]
        lines.append("")
    if deadlines:
        lines += ["## Deadlines", ""]
        lines += [f"- {d.due:%Y-%m-%d} {d.title} ({d.status.value})" for d in deadlines]
        lines.append("")
    if thread.checklist:
        lines += ["## Steps", ""]
        lines += [f"- [{'x' if c.done else ' '}] {c.text}" for c in thread.checklist]
        lines.append("")

    buf = io.BytesIO()
    total = 0
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        lines += ["## Letters", ""]
        for n, item in enumerate(items, 1):
            summary = (item.cover_sheet or {}).get("summary") or ""
            lines.append(f"{n}. {item.received_at:%Y-%m-%d} {item.title}")
            if summary:
                lines.append(f"   {summary}")
            for d in (d for d in docs if d.item_id == item.id):
                try:
                    data = store.read(d.storage_path)
                except (FileNotFoundError, ValueError):
                    lines.append(f"   (original missing from the archive: {d.filename})")
                    continue
                total += len(data)
                if total > MAX_BYTES:
                    raise DossierTooLarge("the originals are too large for one download")
                arc = f"letters/{n:02d}-{_safe(d.filename)}"
                z.writestr(arc, data)
                lines.append(f"   {arc}")
        lines.append("")
        for n, d in enumerate(drafts, 1):
            z.writestr(
                f"replies/{n:02d}-{_safe(d.subject or 'reply')}.txt",
                f"To: {d.recipient}\nSubject: {d.subject}\n\n{d.body}\n",
            )
        if drafts:
            lines += ["## Replies (approved)", ""]
            lines += [f"- {d.subject}" for d in drafts]
            lines.append("")
        z.writestr("overview.md", "\n".join(lines))
    return f"{_safe(thread.title)}.zip", buf.getvalue()
