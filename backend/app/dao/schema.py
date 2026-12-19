"""Graph shape shared by all DAO implementations: node labels and which domain
fields are stored as relationships rather than properties."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import (
    ChatMessage,
    Contact,
    Deadline,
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


@dataclass(frozen=True)
class Rel:
    type: str
    target: str  # label of the other node
    outgoing: bool = True  # True: (this)-[type]->(target); False: (target)-[type]->(this)


LABELS: dict[type[Node], str] = {
    Entity: "Entity",
    Thread: "Thread",
    Item: "Item",
    Document: "Document",
    Reference: "Reference",
    Deadline: "Deadline",
    Contact: "Contact",
    Draft: "Draft",
    Fact: "Fact",
    User: "User",
    ModelRun: "ModelRun",
    ChatMessage: "ChatMessage",
}

# field name -> relationship. The field holds the id of the node at the other end.
REL_FIELDS: dict[type[Node], dict[str, Rel]] = {
    Thread: {"entity_id": Rel("FOR", "Entity")},
    Item: {"thread_id": Rel("IN_THREAD", "Thread")},
    Document: {"item_id": Rel("PART_OF", "Item")},
    Deadline: {
        "thread_id": Rel("DUE_IN", "Thread"),
        "source_document_id": Rel("SETS", "Document", outgoing=False),
    },
    Draft: {"thread_id": Rel("HAS_DRAFT", "Thread", outgoing=False)},
    ChatMessage: {"thread_id": Rel("SAID_IN", "Thread")},
    Fact: {
        "thread_id": Rel("IN_THREAD", "Thread"),
        "source_document_id": Rel("LEARNED_FROM", "Document"),
    },
    ModelRun: {
        "item_id": Rel("FOR_ITEM", "Item"),
        "thread_id": Rel("FOR_THREAD", "Thread"),
    },
}

# Many-to-many links managed through dedicated DAO methods.
LINK_WITH = Rel("WITH", "Contact")  # (Thread)-[:WITH]->(Contact)
LINK_IDENTIFIES = Rel("IDENTIFIES", "Document")  # (Reference)-[:IDENTIFIES]->(Document)

# Fields stored as JSON strings because the store has no map properties.
JSON_FIELDS: dict[type[Node], set[str]] = {
    Item: {"cover_sheet"},
    Thread: {"checklist"},
    User: {"passkeys"},
}
