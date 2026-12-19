"""SecretaryModel on Claude (Messages API, structured outputs)."""

from __future__ import annotations

import base64
import json
import logging

import anthropic
from app.domain.cover_sheet import CoverSheet, strict_json_schema
from pydantic import ValidationError

from secretary_worker.emails import readable_text
from secretary_worker.model import (
    Attachment,
    ModelError,
    ReadRequest,
    ReadResult,
    SecretaryModel,
    Usage,
    load_prompt,
)

log = logging.getLogger("secretary.claude")

READ_PROMPT = "read.v1"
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
        self._system = load_prompt(READ_PROMPT)
        self._schema = strict_json_schema(CoverSheet)

    def read(self, request: ReadRequest) -> ReadResult:
        content: list[dict] = []
        for att in request.attachments:
            content += content_blocks(att)
        content.append({"type": "text", "text": context_text(request)})
        try:
            response = self.client.beta.messages.create(
                model=self.name,
                max_tokens=16000,
                system=self._system,
                messages=[{"role": "user", "content": content}],
                thinking={"type": "adaptive"},
                output_config={
                    "effort": self.effort,
                    "format": {"type": "json_schema", "schema": self._schema},
                },
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
            )
        except anthropic.BadRequestError as e:
            raise ModelError(f"request refused by the API: {e.message}", retryable=False) from e
        except (anthropic.APIConnectionError, anthropic.APIStatusError) as e:
            raise ModelError(f"API unavailable: {e}") from e

        u = response.usage
        served_by = response.model or self.name
        cache_read = u.cache_read_input_tokens or 0
        cache_write = u.cache_creation_input_tokens or 0
        usage = Usage(
            model=served_by,
            prompt_version=READ_PROMPT,
            input_tokens=u.input_tokens,
            output_tokens=u.output_tokens,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            cost_usd=cost_usd(served_by, u.input_tokens, u.output_tokens, cache_read, cache_write),
        )
        if response.stop_reason == "refusal":
            raise ModelError("the model declined to read this item", usage, retryable=False)
        if response.stop_reason == "max_tokens":
            raise ModelError("the cover sheet was cut off", usage)
        text = next((b.text for b in response.content if b.type == "text"), None)
        if text is None:
            raise ModelError("no cover sheet in the answer", usage)
        try:
            sheet = CoverSheet.model_validate_json(text)
        except ValidationError as e:
            raise ModelError(f"cover sheet did not match the schema: {e}", usage) from e
        notes = [] if served_by == self.name else [f"read by fallback model {served_by}"]
        return ReadResult(cover_sheet=sheet, usage=usage, notes=notes)
