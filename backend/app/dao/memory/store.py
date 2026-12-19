"""In-memory DAO implementation. Used in unit tests and local development; it is
also the reference behaviour the Neo4j implementation is checked against."""

from __future__ import annotations

import copy
from datetime import date, datetime
from typing import Generic, TypeVar

from app.dao import base
from app.dao.base import NotFound
from app.dao.schema import REL_FIELDS
from app.domain.models import (
    ChatMessage,
    Contact,
    Deadline,
    DeadlineStatus,
    Document,
    Draft,
    Entity,
    Fact,
    Item,
    ModelRun,
    Node,
    Reference,
    Thread,
    User,
    now,
)

T = TypeVar("T", bound=Node)


class _Data:
    def __init__(self) -> None:
        self.nodes: dict[type[Node], dict[str, Node]] = {}
        self.links: set[tuple[str, str, str]] = set()  # (rel, from_id, to_id)


class _MemoryDAO(Generic[T]):
    model: type[T]

    def __init__(self, data: _Data) -> None:
        self._d = data

    @property
    def _table(self) -> dict[str, T]:
        return self._d.nodes.setdefault(self.model, {})  # type: ignore[return-value]

    def _all_ids(self) -> set[str]:
        return {i for t in self._d.nodes.values() for i in t}

    def _check_refs(self, obj: T) -> None:
        for field in REL_FIELDS.get(self.model, {}):
            target = getattr(obj, field)
            if target is not None and target not in self._all_ids():
                raise NotFound(f"{field}={target}")

    def create(self, obj: T) -> T:
        if obj.id in self._all_ids():
            raise ValueError(f"id {obj.id} exists")
        self._check_refs(obj)
        self._table[obj.id] = obj.model_copy(deep=True)
        return obj.model_copy(deep=True)

    def get(self, id: str) -> T:
        try:
            return self._table[id].model_copy(deep=True)
        except KeyError:
            raise NotFound(id) from None

    def update(self, obj: T) -> T:
        if obj.id not in self._table:
            raise NotFound(obj.id)
        self._check_refs(obj)
        stored = obj.model_copy(deep=True, update={"updated_at": now()})
        self._table[obj.id] = stored
        return stored.model_copy(deep=True)

    def delete(self, id: str) -> None:
        if id not in self._table:
            raise NotFound(id)
        del self._table[id]
        # like DETACH DELETE: relationships to this node disappear
        for model, table in self._d.nodes.items():
            for field in REL_FIELDS.get(model, {}):
                for other in table.values():
                    if getattr(other, field) == id:
                        setattr(other, field, None)
        self._d.links = {lk for lk in self._d.links if id not in lk[1:]}

    def list(self, **filters: object) -> list[T]:
        rows = [
            o for o in self._table.values() if all(getattr(o, k) == v for k, v in filters.items())
        ]
        rows.sort(key=lambda o: o.created_at)
        return [o.model_copy(deep=True) for o in rows]

    def _linked(self, rel: str, from_id: str, model: type[Node]) -> list:
        table = self._d.nodes.get(model, {})
        rows = [table[t] for r, f, t in self._d.links if r == rel and f == from_id and t in table]
        rows.sort(key=lambda o: o.created_at)
        return [o.model_copy(deep=True) for o in rows]

    def _link(self, rel: str, from_id: str, to_id: str, to_model: type[Node]) -> None:
        if from_id not in self._table:
            raise NotFound(from_id)
        if to_id not in self._d.nodes.get(to_model, {}):
            raise NotFound(to_id)
        self._d.links.add((rel, from_id, to_id))


class EntityDAO(_MemoryDAO[Entity], base.EntityDAO):
    model = Entity


class ThreadDAO(_MemoryDAO[Thread], base.ThreadDAO):
    model = Thread

    def add_contact(self, thread_id: str, contact_id: str) -> None:
        self._link("WITH", thread_id, contact_id, Contact)

    def contacts(self, thread_id: str) -> list[Contact]:
        return self._linked("WITH", thread_id, Contact)


class ItemDAO(_MemoryDAO[Item], base.ItemDAO):
    model = Item


class DocumentDAO(_MemoryDAO[Document], base.DocumentDAO):
    model = Document

    def find_by_sha256(self, sha256: str) -> Document | None:
        found = self.list(sha256=sha256)
        return found[0] if found else None

    def for_thread(self, thread_id: str) -> list[Document]:
        items = {i.id for i in self._d.nodes.get(Item, {}).values() if i.thread_id == thread_id}
        return [d for d in self.list() if d.item_id in items]


class ReferenceDAO(_MemoryDAO[Reference], base.ReferenceDAO):
    model = Reference

    def find(self, kind: str, value: str) -> Reference | None:
        found = self.list(kind=kind, value=value)
        return found[0] if found else None

    def link_document(self, reference_id: str, document_id: str) -> None:
        self._link("IDENTIFIES", reference_id, document_id, Document)

    def documents(self, reference_id: str) -> list[Document]:
        return self._linked("IDENTIFIES", reference_id, Document)

    def for_thread(self, thread_id: str) -> list[Reference]:
        items = {i.id for i in self._d.nodes.get(Item, {}).values() if i.thread_id == thread_id}
        docs = {d.id for d in self._d.nodes.get(Document, {}).values() if d.item_id in items}
        ids = {f for r, f, t in self._d.links if r == "IDENTIFIES" and t in docs}
        return [ref for ref in self.list() if ref.id in ids]


class DeadlineDAO(_MemoryDAO[Deadline], base.DeadlineDAO):
    model = Deadline

    def due_between(
        self, start: date, end: date, status: DeadlineStatus | None = DeadlineStatus.OPEN
    ) -> list[Deadline]:
        rows = [
            d
            for d in self.list()
            if start <= d.due <= end and (status is None or d.status == status)
        ]
        return sorted(rows, key=lambda d: (d.due, d.created_at))


class ContactDAO(_MemoryDAO[Contact], base.ContactDAO):
    model = Contact


class DraftDAO(_MemoryDAO[Draft], base.DraftDAO):
    model = Draft


class ChatDAO(_MemoryDAO[ChatMessage], base.ChatDAO):
    model = ChatMessage


class UserDAO(_MemoryDAO[User], base.UserDAO):
    model = User


class FactDAO(_MemoryDAO[Fact], base.FactDAO):
    model = Fact


class ModelRunDAO(_MemoryDAO[ModelRun], base.ModelRunDAO):
    model = ModelRun

    def usage_between(self, start: datetime, end: datetime) -> base.Usage:
        rows = [r for r in self.list() if start <= r.created_at < end]
        return base.Usage(
            runs=len(rows),
            input_tokens=sum(r.input_tokens for r in rows),
            output_tokens=sum(r.output_tokens for r in rows),
            cost_usd=round(sum(r.cost_usd for r in rows), 6),
        )


class MemoryDatabase:
    """Holds committed data. uow() gives a transaction over a private copy."""

    def __init__(self) -> None:
        self.data = _Data()

    def uow(self) -> MemoryUnitOfWork:
        return MemoryUnitOfWork(self)


_DAO_NAMES = (
    "entities",
    "threads",
    "items",
    "documents",
    "references",
    "deadlines",
    "contacts",
    "drafts",
    "facts",
    "users",
    "model_runs",
    "chat",
)


class _Closed:
    def __getattr__(self, name: str):
        raise RuntimeError("unit of work already committed")


class MemoryUnitOfWork(base.UnitOfWork):
    def __init__(self, db: MemoryDatabase) -> None:
        self._db = db
        self._work = copy.deepcopy(db.data)
        self.entities = EntityDAO(self._work)
        self.threads = ThreadDAO(self._work)
        self.items = ItemDAO(self._work)
        self.documents = DocumentDAO(self._work)
        self.references = ReferenceDAO(self._work)
        self.deadlines = DeadlineDAO(self._work)
        self.contacts = ContactDAO(self._work)
        self.drafts = DraftDAO(self._work)
        self.facts = FactDAO(self._work)
        self.users = UserDAO(self._work)
        self.model_runs = ModelRunDAO(self._work)
        self.chat = ChatDAO(self._work)

    def commit(self) -> None:
        self._db.data = copy.deepcopy(self._work)
        for name in _DAO_NAMES:  # like a committed Neo4j transaction: closed
            setattr(self, name, _Closed())

    def rollback(self) -> None:
        pass  # uncommitted work is simply dropped with this object
