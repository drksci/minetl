"""Adapters (SPEC-INGEST 4.2): `discover(product, http) -> list[Table]` and
`fetch(product, table, http, store) -> Fetched`. No renaming, cleaning or reprojecting."""
from __future__ import annotations

import importlib
from dataclasses import dataclass, field
from typing import Iterable


@dataclass
class Table:
    id: str                       # safe in a path; the publisher's own name is `name`
    name: str
    rows: int | None              # the publisher's count (None for a file)
    fields: list[dict] = field(default_factory=list)   # [{"name", "type"}] as declared
    geometry: str | None = None
    modified: str | None = None   # the publisher's date where the service gives one
    key: str | None = None        # the publisher's unique key, rows are stored in this order
    kind: str = "data"            # data | group (a group layer holds no rows)
    extra: dict = field(default_factory=dict)   # adapter-private: raw metadata, crs, ...


@dataclass
class Fetched:
    rows: Iterable[dict] | None = None             # canonical rows, in key order (services)
    original: tuple[bytes, str] | None = None      # (bytes, extension) (packages)
    meta: tuple[bytes, str] | None = None          # what the service said about the table
    step: int = 1                                  # access ladder step that delivered it
    attempts: list = field(default_factory=list)
    crs: str | None = None
    gaps: int = 0                                  # rows whose geometry the server would not return (counted while iterating)
    note: str | None = None


def get(name: str):
    return importlib.import_module(f"{__name__}.{name}")
