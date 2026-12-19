"""Inbox decisions: accept, reject or retry an item.

Accepting is the only way a cover sheet becomes graph facts (a thread, its
deadlines, references, the sender as a contact). The values come from Michael's
request, pre-filled in the UI from the cover sheet and possibly corrected, never
straight from the document.
"""

from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field, model_validator

from app.dao.base import NotFound, UnitOfWork
from app.domain.cover_sheet import DeadlineKind, ReferenceKind
from app.domain.models import (
    Contact,
    Deadline,
    Item,
    ItemStatus,
    Reference,
    Thread,
    ThreadStatus,
)
from app.modules import GENERAL


class InboxError(ValueError):
    pass


class AcceptedDeadline(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    due: date
    kind: DeadlineKind = DeadlineKind.OTHER
    document_id: str | None = None


class AcceptedReference(BaseModel):
    kind: ReferenceKind
    value: str = Field(min_length=1, max_length=100)
    label: str = ""
    document_id: str | None = None


class AcceptRequest(BaseModel):
    thread_id: str | None = None
    new_thread_title: str | None = Field(default=None, max_length=200)
    module: str = GENERAL  # for a new thread
    entity_id: str | None = None  # for a new thread
    deadlines: list[AcceptedDeadline] = Field(default_factory=list)
    references: list[AcceptedReference] = Field(default_factory=list)
    sender_name: str | None = None
    sender_organisation: str | None = None
    doc_type: str | None = Field(default=None, max_length=80)
    doc_date: date | None = None

    @model_validator(mode="after")
    def _one_thread(self) -> AcceptRequest:
        if bool(self.thread_id) == bool(self.new_thread_title and self.new_thread_title.strip()):
            raise ValueError("give either thread_id or new_thread_title")
        return self


def accept(uow: UnitOfWork, item_id: str, req: AcceptRequest, module_ids: set[str]) -> Item:
    item = uow.items.get(item_id)
    if item.status not in (ItemStatus.PROPOSED, ItemStatus.FAILED, ItemStatus.NEW):
        raise InboxError(f"item is {item.status.value}")
    docs = {d.id: d for d in uow.documents.list(item_id=item.id)}

    if req.thread_id:
        thread = uow.threads.get(req.thread_id)  # NotFound -> 404
        if thread.status is ThreadStatus.CLOSED:
            thread = uow.threads.update(thread.model_copy(update={"status": ThreadStatus.OPEN}))
    else:
        if req.module not in module_ids:
            raise InboxError(f"unknown module {req.module}")
        if req.entity_id:
            uow.entities.get(req.entity_id)
        thread = uow.threads.create(
            Thread(
                title=(req.new_thread_title or "").strip(),
                module=req.module,
                entity_id=req.entity_id,
            )
        )

    for d in req.deadlines:
        if d.document_id and d.document_id not in docs:
            raise InboxError("deadline points at a document of another item")
        uow.deadlines.create(
            Deadline(
                title=d.title,
                due=d.due,
                thread_id=thread.id,
                source_document_id=d.document_id or _first(docs),
            )
        )

    for r in req.references:
        if r.document_id and r.document_id not in docs:
            raise InboxError("reference points at a document of another item")
        value = " ".join(r.value.split())
        ref = uow.references.find(r.kind.value, value) or uow.references.create(
            Reference(kind=r.kind.value, value=value, label=r.label)
        )
        for doc_id in [r.document_id] if r.document_id else list(docs):
            uow.references.link_document(ref.id, doc_id)

    if req.sender_organisation or req.sender_name:
        contact = _find_or_create_contact(uow, req.sender_name or "", req.sender_organisation or "")
        uow.threads.add_contact(thread.id, contact.id)

    sender = req.sender_organisation or req.sender_name
    for doc in docs.values():
        uow.documents.update(
            doc.model_copy(
                update={
                    "doc_type": req.doc_type or doc.doc_type,
                    "doc_date": req.doc_date or doc.doc_date,
                    "sender": sender or doc.sender,
                }
            )
        )

    return uow.items.update(
        item.model_copy(
            update={"status": ItemStatus.ACCEPTED, "thread_id": thread.id, "error": None}
        )
    )


def reject(uow: UnitOfWork, item_id: str) -> Item:
    item = uow.items.get(item_id)
    if item.status is ItemStatus.ACCEPTED:
        raise InboxError("item is already filed")
    return uow.items.update(item.model_copy(update={"status": ItemStatus.REJECTED}))


def retry(uow: UnitOfWork, item_id: str) -> Item:
    """Send a failed or rejected item back to the reader."""
    item = uow.items.get(item_id)
    if item.status not in (ItemStatus.FAILED, ItemStatus.REJECTED, ItemStatus.PROPOSED):
        raise InboxError(f"item is {item.status.value}")
    return uow.items.update(
        item.model_copy(update={"status": ItemStatus.NEW, "attempts": 0, "error": None})
    )


def _first(docs: dict) -> str | None:
    return next(iter(docs), None)


def _find_or_create_contact(uow: UnitOfWork, name: str, organisation: str) -> Contact:
    organisation = organisation.strip()[:120]
    name = name.strip()[:120] or organisation
    for c in uow.contacts.list(organisation=organisation):
        if c.name == name:
            return c
    return uow.contacts.create(Contact(name=name, organisation=organisation))


__all__ = ["AcceptRequest", "InboxError", "NotFound", "accept", "reject", "retry"]
