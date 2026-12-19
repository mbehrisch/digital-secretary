"""Domain objects. These go in and out of the DAO layer; nothing above the DAO
knows about Neo4j, Cypher or any other storage detail."""

from __future__ import annotations

from datetime import UTC, date, datetime
from enum import StrEnum
from uuid import uuid4

from pydantic import BaseModel, Field


def new_id() -> str:
    return uuid4().hex


def now() -> datetime:
    return datetime.now(UTC)


class Node(BaseModel):
    id: str = Field(default_factory=new_id)
    created_at: datetime = Field(default_factory=now)
    updated_at: datetime = Field(default_factory=now)


class Entity(Node):
    """A company or person the secretary works for, e.g. Triplex Analytics B.V."""

    name: str
    kind: str = "company"  # company | person
    calendar_rules: list[str] = Field(default_factory=list)  # enabled rule ids, "taxes.vat-return"


class ThreadStatus(StrEnum):
    OPEN = "open"
    WAITING = "waiting"  # waiting on someone else
    CLOSED = "closed"


class ChecklistItem(BaseModel):
    text: str
    done: bool = False


class Thread(Node):
    title: str
    module: str  # e.g. "taxes"
    entity_id: str | None = None
    status: ThreadStatus = ThreadStatus.OPEN
    template: str | None = None  # module thread template, e.g. "taxes.objection"
    summary: str = ""
    checklist: list[ChecklistItem] = Field(default_factory=list)


class ItemSource(StrEnum):
    UPLOAD = "upload"
    FOLDER = "folder"
    GMAIL = "gmail"


class ItemStatus(StrEnum):
    NEW = "new"  # just arrived
    PROCESSING = "processing"  # worker is reading it
    PROPOSED = "proposed"  # cover sheet ready, waiting for acceptance in the Inbox
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    FAILED = "failed"


class Item(Node):
    """Anything that landed in an inbox: one upload, one file, one email.

    The worker reads NEW items and leaves them PROPOSED with a cover sheet on
    each document and the proposal fields below filled in. Michael accepts,
    changes or rejects the proposal in the Inbox."""

    source: ItemSource
    title: str
    status: ItemStatus = ItemStatus.NEW
    received_at: datetime = Field(default_factory=now)
    thread_id: str | None = None
    # Where the item came from, to skip it the next time: Gmail message id, or
    # the path in the watched folder. None for uploads (they dedupe by hash).
    external_id: str | None = None
    sender: str | None = None  # email From, as given; untrusted text
    proposed_module: str | None = None
    proposed_thread_id: str | None = None  # an existing thread
    proposed_thread_title: str | None = None  # or a new one with this title
    proposed_entity_id: str | None = None
    # What the reader made of the whole item (letter, or email with its
    # attachments): app/domain/cover_sheet.py, plus model and prompt version.
    cover_sheet: dict = Field(default_factory=dict)
    # What Michael changed when accepting ("doc_type", "deadlines", ...): empty
    # when the reading was right as proposed. None until he decides. The M2 gate
    # and the parallel run count on it.
    corrections: list[str] | None = None
    attempts: int = 0  # reading attempts; the worker gives up after a few
    next_attempt_at: datetime | None = None  # back off after a failed read
    error: str | None = None


class Document(Node):
    filename: str
    storage_path: str  # path in Nextcloud; originals never live in the graph
    sha256: str
    mime_type: str = "application/pdf"
    # Filled from the item's cover sheet when it is accepted, for search.
    doc_type: str | None = None  # module document type, e.g. "taxes.assessment"
    sender: str | None = None
    doc_date: date | None = None
    item_id: str | None = None


class Reference(Node):
    """An identifier that ties documents together: tax number, case number, IBAN…"""

    kind: str  # e.g. "rsin", "case-number", "payment-reference"
    value: str
    label: str = ""


class DeadlineStatus(StrEnum):
    OPEN = "open"
    DONE = "done"
    CANCELLED = "cancelled"


class Deadline(Node):
    title: str
    due: date
    thread_id: str | None = None
    status: DeadlineStatus = DeadlineStatus.OPEN
    source_document_id: str | None = None  # the letter that set it
    rule_key: str | None = None  # set when a calendar rule made it: rule, entity, period


class Contact(Node):
    name: str
    organisation: str = ""
    email: str = ""
    phone: str = ""
    notes: str = ""


class DraftStatus(StrEnum):
    REQUESTED = "requested"  # waiting for the worker to write it
    DRAFT = "draft"
    APPROVED = "approved"
    EXPORTED = "exported"  # handed to Michael to send himself; the app never sends
    DISCARDED = "discarded"


class Draft(Node):
    """A reply or note Claude writes in a thread. It waits for Michael's approval
    and is then exported for him to send himself: the app has no way to send."""

    thread_id: str
    subject: str = ""
    body: str = ""
    recipient: str = ""  # who it is for, as text; never used to send anything
    instructions: str = ""  # what Michael asked for
    status: DraftStatus = DraftStatus.DRAFT
    model: str | None = None
    prompt_version: str | None = None
    approved_by: str | None = None
    approved_at: datetime | None = None
    notes: str = ""  # what Claude says to check before approving
    error: str | None = None  # why the last writing attempt failed


class Fact(Node):
    """Something learned that should be remembered, with where it came from."""

    statement: str
    thread_id: str | None = None
    source_document_id: str | None = None


class ChatRole(StrEnum):
    USER = "user"  # Michael
    ASSISTANT = "assistant"  # Claude


class ChatStatus(StrEnum):
    PENDING = "pending"  # Michael's question, waiting for the worker
    ANSWERED = "answered"
    FAILED = "failed"  # no answer; error says why
    DONE = "done"  # an answer


class ChatMessage(Node):
    """One turn of the chat in a thread. Claude answers with read-only tools on
    the graph: it can look things up, never change or send anything."""

    thread_id: str
    role: ChatRole
    text: str
    status: ChatStatus = ChatStatus.DONE
    model: str | None = None
    error: str | None = None


class ModelRun(Node):
    """One call to the model: what ran, for which item, and what it cost.
    Every Claude output is traceable to the model name and prompt version."""

    purpose: str  # "read", "draft", "chat"
    model: str
    prompt_version: str
    item_id: str | None = None
    thread_id: str | None = None
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0
    ok: bool = True
    error: str | None = None


class Role(StrEnum):
    OWNER = "owner"  # Michael: everything, including approvals and user admin
    MEMBER = "member"  # future: up to two more people


class Passkey(BaseModel):
    credential_id: str  # base64url
    public_key: str  # base64url COSE key
    sign_count: int = 0
    label: str = ""
    created_at: datetime = Field(default_factory=now)
    last_used_at: datetime | None = None


class User(Node):
    email: str
    name: str
    role: Role = Role.MEMBER
    totp_secret: str | None = None  # fallback factor
    totp_last_step: int | None = None  # last TOTP time step used; older codes are spent
    passkeys: list[Passkey] = Field(default_factory=list)
    enrol_token_hash: str | None = None  # one-time link to add a passkey
    enrol_expires_at: datetime | None = None
    session_version: int = 0  # bump to log out everywhere
    calendar_token_hash: str | None = None  # private ICS feed; rotate to revoke
    disabled: bool = False
