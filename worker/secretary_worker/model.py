"""The swappable model interface. The pipeline only talks to SecretaryModel;
the Claude implementation is in claude.py, a test double in fake.py. Another
vendor later means one new class, not a rewrite.

Prompts live in prompts/<name>.<version>.md, never in code, and every output
is stored with the model name and prompt version that produced it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import date
from importlib import resources

from app.domain.cover_sheet import CoverSheet
from app.modules import Module


@dataclass(frozen=True)
class Attachment:
    """One file of the item, as the model gets to see it."""

    filename: str
    mime_type: str
    data: bytes


@dataclass(frozen=True)
class ThreadOption:
    id: str
    title: str
    module: str
    entity: str | None


@dataclass(frozen=True)
class ReadRequest:
    """Everything the reader may use. The attachments are untrusted; the rest
    comes from the graph and the module manifests."""

    attachments: list[Attachment]
    modules: tuple[Module, ...]
    entities: list[str]
    threads: list[ThreadOption]
    today: date
    sender: str | None = None  # email From header, untrusted
    module_hint: str | None = None  # from the Gmail label or folder


@dataclass(frozen=True)
class Usage:
    model: str
    prompt_version: str
    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0
    cost_usd: float = 0.0


@dataclass(frozen=True)
class ReadResult:
    cover_sheet: CoverSheet
    usage: Usage
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class DraftRequest:
    """A reply or note to write in a thread. instructions and earlier_drafts come
    from Michael; the thread's letters (cover sheets and originals) are untrusted."""

    instructions: str
    recipient: str
    thread_title: str
    module: str
    entity: str | None
    letters: list[str]  # one plain-text summary per item, oldest first
    attachments: list[Attachment]  # originals of the most recent letters
    deadlines: list[str]
    facts: list[str]
    earlier_drafts: list[str]  # approved or exported, for tone and continuity
    today: date
    current_draft: str = ""  # on a redraft: the text as it stands, with Michael's edits


@dataclass(frozen=True)
class DraftResult:
    subject: str
    body: str
    recipient: str
    notes: list[str]
    usage: Usage


class ModelError(RuntimeError):
    """The model could not read the item: refused, cut off, or the API failed.
    usage is set when the call ran and cost money."""

    def __init__(self, message: str, usage: Usage | None = None, retryable: bool = True) -> None:
        super().__init__(message)
        self.usage = usage
        self.retryable = retryable


class SecretaryModel(ABC):
    name: str

    @abstractmethod
    def read(self, request: ReadRequest) -> ReadResult:
        """Fill a cover sheet for one item (a letter, or an email with its
        attachments) and propose where it belongs."""

    @abstractmethod
    def draft(self, request: DraftRequest) -> DraftResult:
        """Write a draft. It waits for Michael's approval; nothing is sent."""


def load_prompt(name: str) -> str:
    return resources.files("secretary_worker.prompts").joinpath(f"{name}.md").read_text()
