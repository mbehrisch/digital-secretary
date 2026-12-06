"""The swappable model interface. The pipeline only talks to this; the Claude
implementation arrives in M2 (claude-opus-5-5 with structured outputs), and a
different vendor later means one new class, not a rewrite."""

from __future__ import annotations

from abc import ABC, abstractmethod

from pydantic import BaseModel


class Classification(BaseModel):
    module: str  # e.g. "taxes"
    doc_type: str  # e.g. "taxes.assessment"
    confidence: float
    reason: str


class ModelResult(BaseModel):
    """Every model output is stored with what produced it."""

    model: str
    prompt_version: str
    input_tokens: int = 0
    output_tokens: int = 0


class SecretaryModel(ABC):
    name: str

    @abstractmethod
    def classify(self, text: str, modules: list[str]) -> tuple[Classification, ModelResult]: ...

    @abstractmethod
    def read_document(self, pdf: bytes, schema: dict) -> tuple[dict, ModelResult]:
        """Fill a module's extraction schema (the cover sheet) from a PDF."""

    @abstractmethod
    def draft(self, instructions: str, context: list[str]) -> tuple[str, ModelResult]:
        """Write a draft. Drafts always wait for approval; nothing is sent."""
