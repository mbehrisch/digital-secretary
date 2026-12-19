"""DAO interfaces: one per node type. Callers (API, worker, Claude tools, modules)
only ever use these interfaces and domain objects. Swapping Neo4j for another
store means writing a new implementation that passes tests/test_dao_contract.py.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date, datetime
from typing import Generic, TypeVar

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
)

T = TypeVar("T", bound=Node)


class NotFound(LookupError):
    pass


class NodeDAO(ABC, Generic[T]):
    @abstractmethod
    def create(self, obj: T) -> T: ...

    @abstractmethod
    def get(self, id: str) -> T:
        """Raises NotFound."""

    @abstractmethod
    def update(self, obj: T) -> T:
        """Replaces all fields of an existing node. Raises NotFound."""

    @abstractmethod
    def delete(self, id: str) -> None:
        """Removes the node and its relationships. Raises NotFound."""

    @abstractmethod
    def list(self, **filters: object) -> list[T]:
        """Equality filters on fields, e.g. list(status="open", thread_id=x).
        Ordered by created_at, oldest first."""


class EntityDAO(NodeDAO[Entity]):
    pass


class ThreadDAO(NodeDAO[Thread]):
    @abstractmethod
    def add_contact(self, thread_id: str, contact_id: str) -> None: ...

    @abstractmethod
    def contacts(self, thread_id: str) -> list[Contact]: ...


class ItemDAO(NodeDAO[Item]):
    def find_external(self, source: str, external_id: str) -> Item | None:
        """The item imported earlier from this Gmail message or folder path."""
        found = self.list(source=source, external_id=external_id)
        return found[0] if found else None


class DocumentDAO(NodeDAO[Document]):
    @abstractmethod
    def find_by_sha256(self, sha256: str) -> Document | None:
        """Used to skip a file that was already imported."""

    @abstractmethod
    def for_thread(self, thread_id: str) -> list[Document]:
        """Documents whose item is in the thread."""


class ReferenceDAO(NodeDAO[Reference]):
    @abstractmethod
    def find(self, kind: str, value: str) -> Reference | None: ...

    @abstractmethod
    def link_document(self, reference_id: str, document_id: str) -> None: ...

    @abstractmethod
    def documents(self, reference_id: str) -> list[Document]: ...

    @abstractmethod
    def for_thread(self, thread_id: str) -> list[Reference]:
        """References that identify a document of a letter in the thread, oldest first."""


class DeadlineDAO(NodeDAO[Deadline]):
    @abstractmethod
    def due_between(
        self, start: date, end: date, status: DeadlineStatus | None = DeadlineStatus.OPEN
    ) -> list[Deadline]:
        """Inclusive range, ordered by due date. status=None returns all."""


class ContactDAO(NodeDAO[Contact]):
    pass


class DraftDAO(NodeDAO[Draft]):
    pass


class FactDAO(NodeDAO[Fact]):
    pass


class ChatDAO(NodeDAO[ChatMessage]):
    pass


@dataclass(frozen=True)
class Usage:
    runs: int
    input_tokens: int
    output_tokens: int
    cost_usd: float


class ModelRunDAO(NodeDAO[ModelRun]):
    @abstractmethod
    def usage_between(self, start: datetime, end: datetime) -> Usage:
        """Totals over runs created in [start, end). For the cost budget."""


class UserDAO(NodeDAO[User]):
    # A handful of users at most, so lookups scan in Python and every store
    # gets them for free.
    def find_by_email(self, email: str) -> User | None:
        email = email.strip().lower()
        return next((u for u in self.list() if u.email.lower() == email), None)

    def find_by_credential(self, credential_id: str) -> User | None:
        return next(
            (u for u in self.list() if any(p.credential_id == credential_id for p in u.passkeys)),
            None,
        )

    def find_by_enrol_token_hash(self, token_hash: str) -> User | None:
        return next((u for u in self.list() if u.enrol_token_hash == token_hash), None)

    def find_by_calendar_token_hash(self, token_hash: str) -> User | None:
        return next((u for u in self.list() if u.calendar_token_hash == token_hash), None)


class UnitOfWork(ABC):
    """One transaction across all DAOs.

    with uow_factory() as uow:
        thread = uow.threads.create(Thread(...))
        uow.commit()

    Leaving the block without commit() rolls back. After commit() the unit of
    work is closed: read what the response needs before committing.
    """

    entities: EntityDAO
    threads: ThreadDAO
    items: ItemDAO
    documents: DocumentDAO
    references: ReferenceDAO
    deadlines: DeadlineDAO
    contacts: ContactDAO
    drafts: DraftDAO
    facts: FactDAO
    users: UserDAO
    model_runs: ModelRunDAO
    chat: ChatDAO

    @abstractmethod
    def commit(self) -> None: ...

    @abstractmethod
    def rollback(self) -> None: ...

    def __enter__(self) -> UnitOfWork:
        return self

    def __exit__(self, *exc: object) -> None:
        self.rollback()
