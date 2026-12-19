"""A model that reads nothing and costs nothing: for tests, and for local
development without an API key (SECRETARY_MODEL=fake). It fills a plausible
cover sheet from the file names and any ISO dates in text files."""

from __future__ import annotations

import re
from datetime import date

from app.domain.cover_sheet import CoverSheet, DeadlineKind, ExtractedDeadline
from app.modules import GENERAL

from secretary_worker.model import (
    ChatResult,
    DraftRequest,
    DraftResult,
    ReadRequest,
    ReadResult,
    SecretaryModel,
    Usage,
)

_DATE = re.compile(r"\b(20\d\d-[01]\d-[0-3]\d)\b")


class FakeModel(SecretaryModel):
    name = "fake"

    def __init__(self, cost_usd: float = 0.0) -> None:
        self.cost_usd = cost_usd
        self.requests: list[ReadRequest] = []

    def read(self, request: ReadRequest) -> ReadResult:
        self.requests.append(request)
        first = request.attachments[0]
        module = next(
            (m for m in request.modules if m.id == request.module_hint),
            next(m for m in request.modules if m.id == GENERAL),
        )
        deadlines = []
        for att in request.attachments:
            if att.mime_type.startswith(("text/", "message/")):
                for d in _DATE.findall(att.data.decode("utf-8", "replace")):
                    if date.fromisoformat(d) >= request.today:
                        deadlines.append(
                            ExtractedDeadline(
                                title=f"Deadline in {att.filename}",
                                due=d,
                                kind=DeadlineKind.OTHER,
                                source_quote=d,
                            )
                        )
        same_module = [t for t in request.threads if t.module == module.id]
        title = first.filename.rsplit(".", 1)[0][:80] or "Untitled"
        sheet = CoverSheet(
            title=title,
            module=module.id,
            doc_type=module.doc_types[0].id if module.doc_types else f"{module.id}.other",
            entity=request.entities[0] if request.entities else None,
            sender_name=None,
            sender_organisation=None,
            doc_date=request.today.isoformat(),
            language="en",
            summary=f"Read by the fake model: {len(request.attachments)} file(s).",
            action_needed=None,
            references=[],
            amounts=[],
            deadlines=deadlines,
            thread_id=same_module[0].id if same_module else None,
            new_thread_title=None if same_module else title,
            confidence=0.5,
            warnings=["Fake model: nothing was actually read."],
        )
        usage = Usage(model=self.name, prompt_version="fake.v1", cost_usd=self.cost_usd)
        return ReadResult(cover_sheet=sheet, usage=usage)

    def draft(self, request: DraftRequest) -> DraftResult:
        self.requests.append(request)
        body = (
            "Geachte heer, mevrouw,\n\n"
            f"[Fake draft for: {request.instructions}]\n\n"
            "Met vriendelijke groet,\n[naam]"
        )
        return DraftResult(
            subject=f"Re: {request.thread_title}",
            body=body,
            recipient=request.recipient,
            notes=["Fake model: nothing was actually written."],
            usage=Usage(model=self.name, prompt_version="fake.v1", cost_usd=self.cost_usd),
        )

    def chat(self, request, run_tool):
        """Looks at the thread once, then says what it saw. Real tools, no model."""
        self.requests.append(request)
        overview = run_tool("thread_overview", {"thread_id": request.thread_id})
        question = request.history[-1][1] if request.history else ""
        return ChatResult(
            text=f"[Fake answer to: {question}] The thread has {overview.count('item_id')} "
            "letter(s). With an API key, Claude answers here.",
            usage=Usage(model=self.name, prompt_version="fake.v1", cost_usd=self.cost_usd),
            tool_calls=1,
        )
