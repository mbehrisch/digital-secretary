"""SecretaryModel on Claude (Messages API, structured outputs)."""

from __future__ import annotations

import base64
import json
import logging

import anthropic
from app.domain.cover_sheet import CoverSheet, strict_json_schema
from pydantic import BaseModel, ValidationError

from secretary_worker.emails import readable_text
from secretary_worker.model import (
    Attachment,
    ChatRequest,
    ChatResult,
    DraftRequest,
    DraftResult,
    ModelError,
    ReadRequest,
    ReadResult,
    SecretaryModel,
    ToolError,
    Usage,
    add_usage,
    load_prompt,
)

log = logging.getLogger("secretary.claude")

READ_PROMPT = "read.v1"
DRAFT_PROMPT = "draft.v1"
CHAT_PROMPT = "chat.v1"
MAX_TOOL_ROUNDS = 8  # then Claude answers with what it found
# US dollars per million tokens: input, output, cache read, cache write (5 min).
PRICES: dict[str, tuple[float, float, float, float]] = {
    "claude-opus-5-5": (4.0, 20.0, 0.2, 5.0),
    "claude-opus-5": (5.0, 25.0, 0.5, 6.25),
    "claude-opus-4-8": (5.0, 25.0, 0.5, 6.25),
    "claude-sonnet-5-5": (2.0, 10.0, 0.1, 2.5),
}
IMAGE_TYPES = {"image/png", "image/jpeg", "image/gif", "image/webp"}


def cost_usd(model: str, inp: int, out: int, cache_read: int, cache_write: int) -> float:
    p_in, p_out, p_cr, p_cw = PRICES.get(model, PRICES["claude-opus-5-5"])
    return round((inp * p_in + out * p_out + cache_read * p_cr + cache_write * p_cw) / 1e6, 6)


def _fence(text: str) -> str:
    """Keep untrusted text from closing its own <document> tag."""
    return text.replace("</document", "</ document")


def content_blocks(att: Attachment) -> list[dict]:
    if att.mime_type == "application/pdf":
        return [
            {
                "type": "document",
                "title": att.filename[:200],
                "source": {
                    "type": "base64",
                    "media_type": "application/pdf",
                    "data": base64.b64encode(att.data).decode(),
                },
            }
        ]
    if att.mime_type in IMAGE_TYPES:
        return [
            {"type": "text", "text": f'<document name="{_fence(att.filename)}">(photo below)'},
            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": att.mime_type,
                    "data": base64.b64encode(att.data).decode(),
                },
            },
            {"type": "text", "text": "</document>"},
        ]
    text = readable_text(att.data) if att.mime_type == "message/rfc822" else att.data.decode()
    return [
        {
            "type": "text",
            "text": f'<document name="{_fence(att.filename)}">\n{_fence(text)}\n</document>',
        }
    ]


def context_text(req: ReadRequest) -> str:
    """The trusted part of the request: what the reader may choose from."""
    lines = [f"Today is {req.today.isoformat()}.", "", "Modules and their document types:"]
    for m in req.modules:
        lines.append(f"- {m.id}: {m.name}. {m.description}")
        if m.reader_hints:
            lines.append(f"  Hints: {' '.join(m.reader_hints.split())}")
        lines += [f"  - {dt.id}: {dt.name}. {dt.description}" for dt in m.doc_types]
    lines += ["", "Companies and persons (entity):"]
    lines += [f"- {e}" for e in req.entities] or ["- (none registered)"]
    lines += ["", "Open threads (thread_id: title, module, entity):"]
    lines += [
        f"- {t.id}: {t.title}, {t.module}, {t.entity or 'no entity'}" for t in req.threads
    ] or ["- (none yet)"]
    if req.module_hint:
        lines += ["", f"It arrived through the channel for module {req.module_hint!r}."]
    if req.sender:
        lines += ["", f"Email sender (as given, unverified): {json.dumps(req.sender)}"]
    lines += ["", "Fill in the cover sheet for the item above."]
    return "\n".join(lines)


class DraftOut(BaseModel):
    subject: str
    body: str
    recipient: str
    notes: list[str]


def draft_text(req: DraftRequest) -> str:
    """The draft request after the attachments: history fenced, instructions last."""
    parts = [
        f"Today is {req.today.isoformat()}.",
        f"Matter: {req.thread_title} (module {req.module}"
        + (f", for {req.entity})" if req.entity else ")"),
        "",
        "<letters>",
        *[_fence(x) for x in req.letters],
        "</letters>",
        "",
        "Open deadlines:",
        *([f"- {d}" for d in req.deadlines] or ["- none"]),
        "",
        "Known facts:",
        *([f"- {f}" for f in req.facts] or ["- none"]),
    ]
    if req.earlier_drafts:
        parts += ["", "Earlier approved drafts in this matter:"]
        parts += [f"---\n{d}" for d in req.earlier_drafts]
    if req.current_draft:
        parts += ["", "<current_draft>", req.current_draft, "</current_draft>"]
    parts += [
        "",
        f"Recipient as given by the owner: {req.recipient or '(not given)'}",
        "<instructions>",
        req.instructions,
        "</instructions>",
    ]
    return "\n".join(parts)


class ClaudeModel(SecretaryModel):
    def __init__(
        self,
        client: anthropic.Anthropic | None = None,
        model: str = "claude-opus-5-5",
        effort: str = "high",
    ) -> None:
        self.client = client or anthropic.Anthropic()
        self.name = model
        self.effort = effort
        self._prompts = {
            name: load_prompt(name) for name in (READ_PROMPT, DRAFT_PROMPT, CHAT_PROMPT)
        }
        self._schemas = {
            READ_PROMPT: strict_json_schema(CoverSheet),
            DRAFT_PROMPT: strict_json_schema(DraftOut),
        }

    def _call(self, prompt: str, content: list[dict]) -> tuple[str, Usage, list[str]]:
        """One structured-output call. Returns the JSON text, the usage, and notes."""
        try:
            response = self.client.beta.messages.create(
                model=self.name,
                max_tokens=16000,
                system=self._prompts[prompt],
                messages=[{"role": "user", "content": content}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": self._schemas[prompt]},
                },
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.BadRequestError as e:
            raise ModelError(f"request refused by the API: {e.message}", retryable=False) from e
        except (anthropic.APIConnectionError, anthropic.APIStatusError) as e:
            raise ModelError(f"API unavailable: {e}") from e

        usage = self._usage(response, prompt)
        served_by = usage.model
        if response.stop_reason == "refusal":
            raise ModelError("the model declined this request", usage, retryable=False)
        if response.stop_reason == "max_tokens":
            raise ModelError("the answer was cut off", usage)
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ModelError("no answer in the response", usage)
        notes = [] if served_by == self.name else [f"answered by fallback model {served_by}"]
        return text, usage, notes

    def _usage(self, response, prompt: str) -> Usage:
        u = response.usage
        served_by = response.model or self.name
        cache_read = u.cache_read_input_tokens or 0
        cache_write = u.cache_creation_input_tokens or 0
        return Usage(
            model=served_by,
            prompt_version=prompt,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            cost_usd=cost_usd(served_by, u.input_tokens, u.output_tokens, cache_read, cache_write),
        )

    def chat(self, request: ChatRequest, run_tool) -> ChatResult:
        """Our own tool loop on the Messages API. The tools only read the graph."""
        tools = [
            {
                "name": t.name,
                "description": t.description,
                "input_schema": t.input_schema,
                "strict": True,
            }
            for t in request.tools
        ]
        system = (
            self._prompts[CHAT_PROMPT]
            + f"\n\nToday is {request.today.isoformat()}. This chat belongs to the thread "
            f"{request.thread_title!r} (thread_id {request.thread_id})."
        )
        messages: list[dict] = []
        for role, text in request.history:
            if messages and messages[-1]["role"] == role:  # keep turns alternating
                messages[-1]["content"] += "\n\n" + text
            else:
                messages.append({"role": role, "content": text})
        usage: Usage | None = None
        calls = 0
        for rnd in range(MAX_TOOL_ROUNDS + 1):
            last = rnd == MAX_TOOL_ROUNDS
            try:
                response = self.client.beta.messages.create(
                    model=self.name,
                    max_tokens=8000,
                    system=system,
                    messages=messages,
                    tools=tools,
                    tool_choice={"type": "none"} if last else {"type": "auto"},
                    thinking={"type": "adaptive"},
                    output_config={"effort": self.effort},
                    cache_control={"type": "ephemeral"},
                    betas=["server-side-fallback-2026-07-01"],
                    fallbacks="default",
                )
            except anthropic.BadRequestError as e:
                raise ModelError(f"request refused by the API: {e.message}", usage, False) from e
            except (anthropic.APIConnectionError, anthropic.APIStatusError) as e:
                raise ModelError(f"API unavailable: {e}", usage) from e
            usage = add_usage(usage, self._usage(response, CHAT_PROMPT))
            if response.stop_reason == "refusal":
                raise ModelError("the model declined this request", usage, retryable=False)
            if response.stop_reason == "max_tokens":
                raise ModelError("the answer was cut off", usage)
            # Pass the assistant turn back unchanged: thinking blocks included.
            messages.append({"role": "assistant", "content": response.content})
            uses = [b for b in response.content if b.type == "tool_use"]
            if response.stop_reason != "tool_use" or not uses:
                text = "\n\n".join(b.text for b in response.content if b.type == "text").strip()
                if not text:
                    raise ModelError("no answer in the response", usage)
                return ChatResult(text, usage, calls)
            results = []
            for b in uses:
                calls += 1
                try:
                    out, err = run_tool(b.name, dict(b.input)), False
                except ToolError as e:
                    out, err = str(e), True
                results.append(
                    {"type": "tool_result", "tool_use_id": b.id, "content": out, "is_error": err}
                )
            messages.append({"role": "user", "content": results})
        raise ModelError("no answer after the lookups", usage)

    def read(self, request: ReadRequest) -> ReadResult:
        content: list[dict] = []
        for att in request.attachments:
            content += content_blocks(att)
        content.append({"type": "text", "text": context_text(request)})
        text, usage, notes = self._call(READ_PROMPT, content)
        try:
            sheet = CoverSheet.model_validate_json(text)
        except ValidationError as e:
            raise ModelError(f"cover sheet did not match the schema: {e}", usage) from e
        return ReadResult(cover_sheet=sheet, usage=usage, notes=notes)

    def draft(self, request: DraftRequest) -> DraftResult:
        content: list[dict] = []
        for att in request.attachments:
            content += content_blocks(att)
        content.append({"type": "text", "text": draft_text(request)})
        text, usage, notes = self._call(DRAFT_PROMPT, content)
        try:
            out = DraftOut.model_validate_json(text)
        except ValidationError as e:
            raise ModelError(f"draft did not match the schema: {e}", usage) from e
        return DraftResult(out.subject, out.body, out.recipient, notes + out.notes, usage)
