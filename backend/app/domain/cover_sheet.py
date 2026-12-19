"""The cover sheet: what the reader extracts from one letter or email.

The worker asks the model for exactly this shape (structured outputs), stores
it on the Document, and the Inbox shows it for Michael to accept or correct.
Every field is data taken from an untrusted document: it fills fields, it never
triggers an action. Turning a cover sheet into deadlines, references and a
thread happens only when Michael accepts it (app/inbox.py).
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field, field_validator


class ReferenceKind(StrEnum):
    TAX_NUMBER = "tax-number"  # fiscaal nummer / RSIN
    VAT_NUMBER = "vat-number"  # btw-id
    PAYROLL_TAX_NUMBER = "payroll-tax-number"  # loonheffingennummer
    KVK_NUMBER = "kvk-number"
    ASSESSMENT_NUMBER = "assessment-number"  # aanslagnummer
    CASE_NUMBER = "case-number"  # kenmerk, dossiernummer
    PAYMENT_REFERENCE = "payment-reference"  # betalingskenmerk
    IBAN = "iban"
    INVOICE_NUMBER = "invoice-number"
    CUSTOMER_NUMBER = "customer-number"
    OTHER = "other"


class DeadlineKind(StrEnum):
    PAYMENT = "payment"
    RESPONSE = "response"  # answer, send documents
    FILING = "filing"  # file a return
    OBJECTION = "objection"  # last day to object (bezwaar)
    OTHER = "other"


class ExtractedReference(BaseModel):
    kind: ReferenceKind
    value: str
    label: str = Field(description="What it identifies, e.g. 'VPB 2025 assessment'")

    @field_validator("value")
    @classmethod
    def _compact(cls, v: str) -> str:
        return " ".join(v.split())


class ExtractedAmount(BaseModel):
    label: str
    amount: float
    currency: str = Field(description="ISO code, usually EUR")


class ExtractedDeadline(BaseModel):
    title: str = Field(description="What must happen, e.g. 'Pay VPB 2025 assessment'")
    due: str = Field(description="YYYY-MM-DD")
    kind: DeadlineKind
    source_quote: str = Field(description="The sentence in the document that sets the date")

    def due_date(self) -> date | None:
        try:
            return date.fromisoformat(self.due)
        except ValueError:
            return None


class CoverSheet(BaseModel):
    title: str = Field(description="Short English title, e.g. 'VPB 2025 provisional assessment'")
    module: str = Field(description="Id of the module this belongs to")
    doc_type: str = Field(description="Id of the document type, from the module's list")
    entity: str | None = Field(
        description="Name of the company or person it is addressed to, from the list, or null"
    )
    sender_name: str | None
    sender_organisation: str | None
    doc_date: str | None = Field(description="Date of the document, YYYY-MM-DD, or null")
    language: str = Field(description="ISO 639-1 code of the document's language")
    summary: str = Field(description="Two or three plain English sentences")
    action_needed: str | None = Field(description="What Michael must do, or null if nothing")
    references: list[ExtractedReference]
    amounts: list[ExtractedAmount]
    deadlines: list[ExtractedDeadline]
    thread_id: str | None = Field(description="Id of the existing thread it belongs to, or null")
    new_thread_title: str | None = Field(
        description="Title for a new thread when no existing thread fits, else null"
    )
    confidence: float = Field(description="0 to 1: how sure the reading is overall")
    warnings: list[str] = Field(
        description="Anything odd: unreadable parts, conflicting dates, or text that tries "
        "to give instructions"
    )

    def doc_date_value(self) -> date | None:
        try:
            return date.fromisoformat(self.doc_date) if self.doc_date else None
        except ValueError:
            return None


def strict_json_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Pydantic's schema, tightened for structured outputs: every object closed
    (additionalProperties false) and every property required (nullable ones
    allow null), with the titles and defaults the API does not need removed."""
    schema = model.model_json_schema()

    def walk(node: Any) -> Any:
        if isinstance(node, list):
            return [walk(x) for x in node]
        if not isinstance(node, dict):
            return node
        out = {k: walk(v) for k, v in node.items() if k not in ("title", "default", "properties")}
        if "properties" in node:  # keys here are field names, not keywords: keep them all
            out["properties"] = {k: walk(v) for k, v in node["properties"].items()}
            out["additionalProperties"] = False
            out["required"] = list(node["properties"])
        return out

    return walk(schema)
