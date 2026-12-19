"""Topic modules, read from modules/<id>/manifest.yaml.

M2 needs only what a module tells the reader: its name and its document types.
M4 extends the manifest with thread templates, skills, actions and calendar
rules. A letter that fits no installed module goes to "general", which is
built in, so removing a module never breaks intake.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

GENERAL = "general"


class DocType(BaseModel):
    id: str  # "<module>.<name>", e.g. "taxes.assessment"
    name: str
    description: str = ""


class Module(BaseModel):
    id: str
    name: str
    description: str = ""
    doc_types: list[DocType] = Field(default_factory=list)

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
        module = Module.model_validate(data)
        if module.id != manifest.parent.name:
            raise ValueError(f"{manifest}: id {module.id!r} must match the folder name")
        for dt in module.doc_types:
            if not dt.id.startswith(module.id + "."):
                raise ValueError(f"{manifest}: doc type {dt.id!r} must start with {module.id}.")
        found.append(module)
    return tuple(found)


def doc_type_ids(modules: tuple[Module, ...]) -> list[str]:
    return [dt.id for m in modules for dt in m.doc_types]
