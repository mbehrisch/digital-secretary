"""Reading .eml files without trusting them: headers and text for the model,
attachments as separate files."""

from __future__ import annotations

import email
import email.policy
import html
import re
from email.message import EmailMessage

from secretary_worker.model import Attachment

_TAGS = re.compile(r"<[^>]+>")
_SPACE = re.compile(r"\n\s*\n\s*\n+")


def parse(raw: bytes) -> EmailMessage:
    return email.message_from_bytes(raw, policy=email.policy.default)  # type: ignore[return-value]


def _body_text(msg: EmailMessage) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    try:
        text = part.get_content()
    except (LookupError, ValueError):
        text = part.get_payload(decode=True).decode("utf-8", "replace")
    if part.get_content_type() == "text/html":
        text = html.unescape(_TAGS.sub(" ", re.sub(r"(?is)<(script|style).*?</\1>", "", text)))
    return _SPACE.sub("\n\n", text).strip()


def readable_text(raw: bytes) -> str:
    msg = parse(raw)
    head = [f"{h}: {msg.get(h, '')}" for h in ("From", "To", "Date", "Subject")]
    names = [p.get_filename() or "unnamed" for p in msg.iter_attachments()]
    if names:
        head.append("Attachments: " + ", ".join(names))
    return "\n".join(head) + "\n\n" + _body_text(msg)


def attachments(raw: bytes) -> list[Attachment]:
    out = []
    for part in parse(raw).iter_attachments():
        data = part.get_payload(decode=True)
        if data:
            out.append(
                Attachment(
                    filename=part.get_filename() or "attachment",
                    mime_type=part.get_content_type(),
                    data=data,
                )
            )
    return out


def subject(raw: bytes) -> str:
    return str(parse(raw).get("Subject", "") or "").strip()


def sender(raw: bytes) -> str:
    return str(parse(raw).get("From", "") or "").strip()
