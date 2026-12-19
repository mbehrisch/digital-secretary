"""The swappable model interface. The pipeline only talks to SecretaryModel;
the Claude implementation is in claude.py, a test double in fake.py. Another
vendor later means one new class, not a rewrite.

Prompts live in prompts/<name>.<version>.md, never in code, and every output
is stored with the model name and prompt version that produced it.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Callable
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


def add_usage(a: Usage | None, b: Usage) -> Usage:
    """Usage of several calls in one answer (a tool loop), under the last model."""
    if a is None:
        return b
    return Usage(
        model=b.model,
        prompt_version=b.prompt_version,
        input_tokens=a.input_tokens + b.input_tokens,
        output_tokens=a.output_tokens + b.output_tokens,
        cache_read_tokens=a.cache_read_tokens + b.cache_read_tokens,
        cache_write_tokens=a.cache_write_tokens + b.cache_write_tokens,
        cost_usd=round(a.cost_usd + b.cost_usd, 6),
    )


@dataclass(frozen=True)
class ToolSpec:
    """A tool Claude may call in a chat. Tools only read the graph (DAO methods);
    none changes, sends or deletes anything."""

    name: str
    description: str
    input_schema: dict


@dataclass(frozen=True)
class ChatRequest:
    thread_id: str
    thread_title: str
    history: list[tuple[str, str]]  # (role, text), oldest first, ending with Michael's question
    tools: list[ToolSpec]
    today: date


@dataclass(frozen=True)
class ChatResult:
    text: str
    usage: Usage
    tool_calls: int = 0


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

    def chat(self, request: ChatRequest, run_tool: Callable[[str, dict], str]) -> ChatResult:
        """Answer Michael's question in a thread, looking things up with the tools.
        run_tool(name, input) returns the tool's answer as text, or raises
        ToolError for a call that cannot be answered."""
        raise ModelError(f"{self.name} cannot chat", retryable=False)


class ToolError(Exception):
    """A tool call with bad input or nothing to find: shown to the model as an error."""


def load_prompt(name: str) -> str:
    return resources.files("secretary_worker.prompts").joinpath(f"{name}.md").read_text()
