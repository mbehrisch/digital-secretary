"""Turning incoming files into Items and Documents. Used by the upload API and by
the worker's folder and Gmail sources, so every route into the Inbox stores
originals and skips duplicates the same way.

Ingesting never reads the content: the worker does that later, for items
in status NEW.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from app.dao.base import UnitOfWork
from app.domain.models import Document, Item, ItemSource, now
from app.files import MAX_BYTES, FileStore, UnsupportedFile, sha256, sniff_mime


@dataclass(frozen=True)
class Part:
    filename: str
    data: bytes


@dataclass
class Ingested:
    item: Item | None  # None when every part was a duplicate
    documents: list[Document] = field(default_factory=list)
    duplicates: list[str] = field(default_factory=list)  # filenames already in the archive
    refused: list[str] = field(default_factory=list)  # "name: reason"


def ingest(
    uow: UnitOfWork,
    files: FileStore,
    source: ItemSource,
    title: str,
    parts: list[Part],
    *,
    external_id: str | None = None,
    sender: str | None = None,
    file_under: str | None = None,
    module_hint: str | None = None,
) -> Ingested:
    """One Item holding a Document per new part. A part whose bytes are already
    archived is skipped; if nothing new is left, no Item is created.
    file_under is a thread Michael picked at upload; the reader keeps it.
    module_hint comes from where it arrived, e.g. the Gmail label secretary/taxes.
    The caller commits. A rollback can leave a stored file with no Document;
    it is content-addressed, so the next try reuses it."""
    result = Ingested(item=None)
    accepted: list[tuple[Part, str, str]] = []
    seen: set[str] = set()
    for part in parts:
        if len(part.data) > MAX_BYTES:
            result.refused.append(f"{part.filename}: larger than {MAX_BYTES // 2**20} MB")
            continue
        if not part.data:
            result.refused.append(f"{part.filename}: empty file")
            continue
        try:
            mime = sniff_mime(part.data, part.filename)
        except UnsupportedFile as e:
            result.refused.append(str(e))
            continue
        digest = sha256(part.data)
        if digest in seen or uow.documents.find_by_sha256(digest):
            result.duplicates.append(part.filename)
            continue
        seen.add(digest)
        accepted.append((part, mime, digest))
    if not accepted:
        return result

    received = now()
    item = uow.items.create(
        Item(
            source=source,
            title=title[:200],
            received_at=received,
            external_id=external_id,
            sender=sender,
            proposed_thread_id=file_under,
            proposed_module=module_hint,
        )
    )
    for part, mime, digest in accepted:
        path = files.put(part.data, part.filename, mime, received)
        result.documents.append(
            uow.documents.create(
                Document(
                    filename=part.filename[:200],
                    storage_path=path,
                    sha256=digest,
                    mime_type=mime,
                    item_id=item.id,
                )
            )
        )
    result.item = item
    return result
