"""Topic modules, read from modules/<id>/manifest.yaml.

A manifest gives the module's document types (what the reader can recognise),
reader hints (domain words and habits, added to what Claude reads with),
thread templates (a checklist for a kind of matter) and calendar rules
(deadlines that come back every month, quarter or year, switched on per
entity). A letter that fits no installed module goes to "general", which is
built in, so removing a module never breaks intake.

Manifests are configuration written by Michael, not document content: they
are trusted, but they only describe; they cannot run anything.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

GENERAL = "general"


class DocType(BaseModel):
    id: str  # "<module>.<name>", e.g. "taxes.assessment"
    name: str
    description: str = ""


class Due(BaseModel):
    """When an occurrence is due: N months after the period ends, on a given day
    of that month or its last day. Weekends are not shifted: earlier is safe."""

    months_after_end: int = Field(ge=0, le=24)
    day: int | Literal["last"] = "last"

    @field_validator("day")
    @classmethod
    def _day(cls, v: int | str) -> int | str:
        if isinstance(v, int) and not 1 <= v <= 28:
            raise ValueError("day: 1 to 28, or 'last'")
        return v


class CalendarRule(BaseModel):
    id: str  # "<module>.<name>", e.g. "taxes.vat-return"
    name: str
    title: str  # with {period} and {entity}, e.g. "VAT return {period}"
    repeat: Literal["monthly", "quarterly", "yearly"]
    due: Due
    for_kinds: list[Literal["company", "person"]] = Field(default_factory=lambda: ["company"])
    description: str = ""


class ThreadTemplate(BaseModel):
    id: str  # "<module>.<name>"
    name: str
    title: str = ""  # suggested thread title, with {entity} and {year}
    checklist: list[str] = Field(default_factory=list)
    doc_types: list[str] = Field(default_factory=list)  # letters that usually start one


class Module(BaseModel):
    id: str
    name: str
    description: str = ""
    reader_hints: str = ""
    doc_types: list[DocType] = Field(default_factory=list)
    calendar_rules: list[CalendarRule] = Field(default_factory=list)
    thread_templates: list[ThreadTemplate] = Field(default_factory=list)

    @model_validator(mode="after")
    def _prefixed(self) -> Module:
        for group in (self.doc_types, self.calendar_rules, self.thread_templates):
            ids = [x.id for x in group]
            for i in ids:
                if not i.startswith(self.id + "."):
                    raise ValueError(f"{i!r} must start with {self.id}.")
            if len(ids) != len(set(ids)):
                raise ValueError(f"duplicate ids in {ids}")
        known = {d.id for d in self.doc_types}
        for t in self.thread_templates:
            if unknown := set(t.doc_types) - known:
                raise ValueError(f"template {t.id}: unknown doc types {sorted(unknown)}")
        return self

    @field_validator("id")
    @classmethod
    def _plain_id(cls, v: str) -> str:
        if not v.replace("-", "").isalnum() or v != v.lower():
            raise ValueError("module id: lowercase letters, digits and dashes")
        return v


BUILT_IN = Module(
    id=GENERAL,
    name="General",
    description="Anything that fits no installed module: company admin, bank, insurance, "
    "personal letters.",
    doc_types=[
        DocType(id="general.letter", name="Letter", description="Any other letter"),
        DocType(id="general.invoice", name="Invoice", description="A bill to pay"),
        DocType(id="general.notice", name="Notice", description="Information, no action"),
        DocType(id="general.contract", name="Contract", description="Agreement or terms"),
    ],
)


def default_dir() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:  # repo checkout: <repo>/modules; image: /app/modules
        if (parent / "modules").is_dir():
            return parent / "modules"
    return Path("/app/modules")


@lru_cache
def load_modules(directory: Path | None = None) -> tuple[Module, ...]:
    directory = directory or default_dir()
    found: list[Module] = [BUILT_IN]
    for manifest in sorted(directory.glob("*/manifest.yaml")):
        data = yaml.safe_load(manifest.read_text()) or {}
        try:
            module = Module.model_validate(data)
        except ValueError as e:
            raise ValueError(f"{manifest}: {e}") from e
        if module.id != manifest.parent.name:
            raise ValueError(f"{manifest}: id {module.id!r} must match the folder name")
        found.append(module)
    return tuple(found)


def doc_type_ids(modules: tuple[Module, ...]) -> list[str]:
    return [dt.id for m in modules for dt in m.doc_types]


def calendar_rules(modules: tuple[Module, ...]) -> dict[str, CalendarRule]:
    return {r.id: r for m in modules for r in m.calendar_rules}


def thread_template(modules: tuple[Module, ...], template_id: str | None) -> ThreadTemplate | None:
    return next((t for m in modules for t in m.thread_templates if t.id == template_id), None)
