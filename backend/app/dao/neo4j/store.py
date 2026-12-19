"""Neo4j implementation of the DAO interfaces."""

from __future__ import annotations

import json
from datetime import date, datetime
from enum import Enum
from typing import Any, Generic, TypeVar

from neo4j import Driver, GraphDatabase, ManagedTransaction, Transaction

from app.dao import base
from app.dao.base import NotFound
from app.dao.neo4j import queries as q
from app.dao.schema import JSON_FIELDS, LABELS, LINK_IDENTIFIES, LINK_WITH, REL_FIELDS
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


def _to_props(obj: Node) -> dict[str, Any]:
    model = type(obj)
    rels = REL_FIELDS.get(model, {})
    props: dict[str, Any] = {}
    as_json = obj.model_dump(mode="json")
    for key, value in obj.model_dump().items():
        if key in rels:
            continue
        if key in JSON_FIELDS.get(model, set()):
            value = json.dumps(as_json[key], sort_keys=True)
        elif isinstance(value, Enum):
            value = value.value
        if value is not None:
            props[key] = value
    return props


def _native(value: Any) -> Any:
    return value.to_native() if hasattr(value, "to_native") else value


def _from_record(model: type[T], record: dict[str, Any]) -> T:
    data = {k: _native(v) for k, v in record.items()}
    for key in JSON_FIELDS.get(model, set()):
        if isinstance(data.get(key), str):
            data[key] = json.loads(data[key])
    return model.model_validate(data)


class _Neo4jDAO(Generic[T]):
    model: type[T]

    def __init__(self, tx: Transaction | ManagedTransaction) -> None:
        self._tx = tx

    def _one(self, query: str, **params: Any) -> Any:
        rec = self._tx.run(query, **params).single()
        return None if rec is None else rec[0]

    def _rows(self, query: str, **params: Any) -> list[T]:
        return [_from_record(self.model, r["n"]) for r in self._tx.run(query, **params)]

    def _write_rels(self, obj: T) -> None:
        for field, rel in REL_FIELDS.get(self.model, {}).items():
            self._tx.run(q.clear_rel(self.model, rel), id=obj.id).consume()
            target = getattr(obj, field)
            if target is not None:
                c = self._one(q.set_rel(self.model, rel), id=obj.id, target=target)
                if not c:
                    raise NotFound(f"{field}={target}")

    def create(self, obj: T) -> T:
        if self._one(q.exists_any(), id=obj.id):
            raise ValueError(f"id {obj.id} exists")
        self._tx.run(q.create(self.model), props=_to_props(obj)).consume()
        self._write_rels(obj)
        return self.get(obj.id)

    def get(self, id: str) -> T:
        rec = self._one(q.get(self.model), id=id)
        if rec is None:
            raise NotFound(id)
        return _from_record(self.model, rec)

    def update(self, obj: T) -> T:
        stored = obj.model_copy(update={"updated_at": now()})
        if not self._one(q.replace_props(self.model), id=obj.id, props=_to_props(stored)):
            raise NotFound(obj.id)
        self._write_rels(stored)
        return self.get(obj.id)

    def delete(self, id: str) -> None:
        if not self._one(q.delete(self.model), id=id):
            raise NotFound(id)

    def list(self, **filters: object) -> list[T]:
        clean = {k: (v.value if isinstance(v, Enum) else v) for k, v in filters.items()}
        query, params = q.list_(self.model, clean)
        return self._rows(query, **params)


class EntityDAO(_Neo4jDAO[Entity], base.EntityDAO):
    model = Entity


class ThreadDAO(_Neo4jDAO[Thread], base.ThreadDAO):
    model = Thread

    def add_contact(self, thread_id: str, contact_id: str) -> None:
        self.get(thread_id)
        if not self._one(q.link("Thread", LINK_WITH), a=thread_id, b=contact_id):
            raise NotFound(contact_id)

    def contacts(self, thread_id: str) -> list[Contact]:
        rows = self._tx.run(q.linked("Thread", LINK_WITH, Contact), a=thread_id)
        return [_from_record(Contact, r["n"]) for r in rows]


class ItemDAO(_Neo4jDAO[Item], base.ItemDAO):
    model = Item


class DocumentDAO(_Neo4jDAO[Document], base.DocumentDAO):
    model = Document

    def find_by_sha256(self, sha256: str) -> Document | None:
        found = self.list(sha256=sha256)
        return found[0] if found else None

    def for_thread(self, thread_id: str) -> list[Document]:
        return self._rows(q.documents_for_thread(Document), thread_id=thread_id)


class ReferenceDAO(_Neo4jDAO[Reference], base.ReferenceDAO):
    model = Reference

    def find(self, kind: str, value: str) -> Reference | None:
        found = self.list(kind=kind, value=value)
        return found[0] if found else None

    def link_document(self, reference_id: str, document_id: str) -> None:
        self.get(reference_id)
        if not self._one(q.link("Reference", LINK_IDENTIFIES), a=reference_id, b=document_id):
            raise NotFound(document_id)

    def documents(self, reference_id: str) -> list[Document]:
        rows = self._tx.run(q.linked("Reference", LINK_IDENTIFIES, Document), a=reference_id)
        return [_from_record(Document, r["n"]) for r in rows]

    def for_thread(self, thread_id: str) -> list[Reference]:
        return self._rows(q.references_for_thread(Reference), thread_id=thread_id)


class DeadlineDAO(_Neo4jDAO[Deadline], base.DeadlineDAO):
    model = Deadline

    def due_between(
        self, start: date, end: date, status: DeadlineStatus | None = DeadlineStatus.OPEN
    ) -> list[Deadline]:
        params: dict[str, Any] = {"start": start, "end": end}
        if status is not None:
            params["status"] = status.value
        return self._rows(q.deadlines_between(Deadline, status is not None), **params)


class ContactDAO(_Neo4jDAO[Contact], base.ContactDAO):
    model = Contact


class DraftDAO(_Neo4jDAO[Draft], base.DraftDAO):
    model = Draft


class ChatDAO(_Neo4jDAO[ChatMessage], base.ChatDAO):
    model = ChatMessage


class UserDAO(_Neo4jDAO[User], base.UserDAO):
    model = User


class FactDAO(_Neo4jDAO[Fact], base.FactDAO):
    model = Fact


class ModelRunDAO(_Neo4jDAO[ModelRun], base.ModelRunDAO):
    model = ModelRun

    def usage_between(self, start: datetime, end: datetime) -> base.Usage:
        rec = self._tx.run(q.model_usage_between(), start=start, end=end).single()
        return base.Usage(
            runs=rec["runs"],
            input_tokens=rec["input_tokens"],
            output_tokens=rec["output_tokens"],
            cost_usd=round(rec["cost_usd"], 6),
        )


class Neo4jDatabase:
    def __init__(self, uri: str, user: str, password: str, database: str = "neo4j") -> None:
        self.driver: Driver = GraphDatabase.driver(
            uri, auth=(user, password), notifications_min_severity="OFF"
        )
        self.database = database

    def ensure_schema(self) -> None:
        with self.driver.session(database=self.database) as s:
            for stmt in q.constraints():
                s.run(stmt).consume()

    def uow(self) -> Neo4jUnitOfWork:
        return Neo4jUnitOfWork(self)

    def close(self) -> None:
        self.driver.close()


class Neo4jUnitOfWork(base.UnitOfWork):
    def __init__(self, db: Neo4jDatabase) -> None:
        self._session = db.driver.session(database=db.database)
        self._tx = self._session.begin_transaction()
        self.entities = EntityDAO(self._tx)
        self.threads = ThreadDAO(self._tx)
        self.items = ItemDAO(self._tx)
        self.documents = DocumentDAO(self._tx)
        self.references = ReferenceDAO(self._tx)
        self.deadlines = DeadlineDAO(self._tx)
        self.contacts = ContactDAO(self._tx)
        self.drafts = DraftDAO(self._tx)
        self.facts = FactDAO(self._tx)
        self.users = UserDAO(self._tx)
        self.model_runs = ModelRunDAO(self._tx)
        self.chat = ChatDAO(self._tx)

    def commit(self) -> None:
        self._tx.commit()

    def rollback(self) -> None:
        if not self._tx.closed():
            self._tx.rollback()

    def __exit__(self, *exc: object) -> None:
        try:
            self.rollback()
        finally:
            self._session.close()


__all__ = ["Neo4jDatabase", "Neo4jUnitOfWork", "LABELS"]
