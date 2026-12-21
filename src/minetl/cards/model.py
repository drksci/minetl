"""Card data: one JSON per thing, written by the Job, read by the Worker and rendered into the Hub README.

The three fields `urn`, `summary` and `facts` are the contract the Worker's `parseCard` reads today
(apps/minetl/src/lib/card.ts, provisional); every other field is additive and ignored by that reader until
S1.6 picks it up. Nothing here depends on the clock: dates come from the manifest, so identical inputs give
identical bytes (D156).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from minetl.core.editions import EditionManifest
from minetl.core.sourceinfo import SourceInfo

Status = Literal["planned", "in_progress", "live", "failed"]
SITE_URL = "https://drksci.com/dossier/minetl"
COLLECTION_URL = "https://huggingface.co/collections/drksci/minetl"


class Fact(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    value: str


class Link(BaseModel):
    model_config = ConfigDict(frozen=True)

    label: str
    url: str


class DatasetInfo(BaseModel):
    """A dataset repository as the cards describe it."""

    model_config = ConfigDict(frozen=True)

    name: str  # the `dataset` URN id: registry, sources
    repo: str  # drksci/minetl
    title: str
    about: str
    kind: Literal["raw", "materialised"]


class TableInfo(BaseModel):
    """Optional human-facing description of a table; columns come from the manifest."""

    model_config = ConfigDict(frozen=True)

    about: str = ""
    column_descriptions: dict[str, str] = Field(default_factory=dict)


class CardInputs(BaseModel):
    """Everything the cards are computed from. The manifest is the new edition's, without commits."""

    model_config = ConfigDict(frozen=True)

    manifest: EditionManifest
    history: tuple[EditionManifest, ...] = ()  # earlier editions on main, newest first, not including `manifest`
    datasets: tuple[DatasetInfo, ...]
    sources: tuple[SourceInfo, ...]  # every source the catalogue lists, live or not
    source_status: dict[str, Status] = Field(default_factory=dict)  # overrides: in_progress, failed
    tables: dict[str, TableInfo] = Field(default_factory=dict)  # keyed by table URN text
    notes: dict[str, str] = Field(default_factory=dict)  # edition id -> catalog/minetl/notes/<edition>.md


class TableSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    urn: str
    config: str
    rows: int | None
    files: int
    columns: int
    schema_version: str


class ColumnSummary(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    type: str
    description: str = ""


class ChangeEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    edition: str
    data_version: str
    date: str
    held: bool
    lines: tuple[str, ...]
    notes: str | None = None


class LicenceLine(BaseModel):
    model_config = ConfigDict(frozen=True)

    source: str
    publisher: str
    licence: str
    evidence: str
    attribution: str


class CardData(BaseModel):
    """`cards/<urn>.json`."""

    model_config = ConfigDict(frozen=True)

    urn: str
    kind: str  # dataset, table, source, edition
    title: str
    summary: str | None = None
    facts: tuple[Fact, ...] = ()
    edition: str | None = None
    data_version: str | None = None
    built_at: str | None = None
    status: Status | None = None
    tables: tuple[TableSummary, ...] = ()
    columns: tuple[ColumnSummary, ...] = ()
    changelog: tuple[ChangeEntry, ...] = ()
    licences: tuple[LicenceLine, ...] = ()
    lineage: str | None = None  # Mermaid
    links: tuple[Link, ...] = ()
