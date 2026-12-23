"""The connector registry: kinds are protocols, found by name (PLATFORM 3.2).

A module in this package defines a class with an `Options` model and registers it with `@connector("<kind>")`; nothing
else imports it. `build` finds the kind of a catalogue entry, validates the entry's `options:` against the kind's own
model, and constructs the connector. A kind that is not registered, or options it does not accept, is a
`ChangedShapeError` naming the source.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
from pydantic import ValidationError

from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec, Page, PageCache, Probe, spool_into
from minetl.core.errors import ChangedShapeError, OptionsError


class PointsAt(StrEnum):
    """What an address of a kind points at, which is how `add` drafts an entry from it."""

    SERVER = "server"  # a server that lists layers, one of which is named
    RECORD = "record"  # a catalogue's record of a dataset; what the entry reads are document records, with no mapping
    FILE = "file"  # one file, downloaded once and read from that copy


@dataclass(frozen=True)
class Traits:
    """What code outside a kind has to know of it, declared by its class as `traits`, so that none of that code names
    a kind. A class that declares none has these defaults."""

    points_at: PointsAt | None = None  # None: `add` drafts nothing for this kind
    # One layer's own address: a pattern over the address without its query, with a group `layer`, and a group
    # `server` when the server is walked from a shorter address than the layer's.
    layer_in_path: str = ""
    layer_in_query: tuple[str, ...] = ()  # or the query parameters that name the layer, in lower case
    # What an entry reads, so that two entries reading one thing are told: the option that lists several layers, the
    # address each has under the entry's, and otherwise the option that says which part of the address is read.
    layers_option: str = ""
    layer_path: str = ""
    part_option: str = "query_params"
    standard_crs: str = ""  # the CRS the protocol itself fixes for what names none
    keeps_validators: bool = False  # the reader's state is kept and handed back: its validators save the body
    reads_study_area: bool = False  # an entry may name a study area, read as the `envelopes` option


_KINDS: dict[str, type[Any]] = {}
_loaded = False


def connector(kind: str) -> Callable[[type[Any]], type[Any]]:
    def register(cls: type[Any]) -> type[Any]:
        if kind in _KINDS:
            raise ValueError(f"connector kind {kind!r} is registered twice")
        _KINDS[kind] = cls
        return cls

    return register


def _load() -> None:
    global _loaded
    if not _loaded:
        package = importlib.import_module("minetl.connectors")
        for module in pkgutil.iter_modules(package.__path__):
            importlib.import_module(f"minetl.connectors.{module.name}")
        _loaded = True


def kinds() -> frozenset[str]:
    _load()
    return frozenset(_KINDS)


def table_kinds() -> frozenset[str]:
    """The kinds whose sources `fill` fetches as whole tables: every registered kind but those left out here for what
    they are, so a new kind that reads tables is filled without being listed anywhere."""
    _load()
    return frozenset(kind for kind, cls in _KINDS.items() if _not_filled(cls) is None)


def registered() -> Mapping[str, type[Any]]:
    """Every registered kind and its connector class."""
    _load()
    return dict(sorted(_KINDS.items()))


def unfilled_reason(cls: type[Any]) -> str | None:
    """Why `fill` fetches nothing for a kind; None for one it fetches, as whole tables or as a collection's files."""
    return "a raster: windows are captured from it, and it has no rows" if hasattr(cls, "export_box") else None


def _not_filled(cls: type[Any]) -> str | None:
    """Why `fill` leaves a kind out; None for a table source."""
    if reason := unfilled_reason(cls):
        return reason
    if hasattr(cls, "decode_files"):
        return "a collection: many files, landed a batch at a time"
    return None


def options_model(kind: str) -> type[Any]:
    """The `Options` model of a kind, for a job that reads an entry's options without building the connector."""
    _load()
    cls = _KINDS.get(kind)
    if cls is None:
        raise ChangedShapeError(f"connector kind {kind!r} is not built yet")
    return cast("type[Any]", cls.Options)


def traits(kind: str) -> Traits:
    """The traits of a kind; the defaults for one that declares none or is not registered."""
    _load()
    return getattr(_KINDS.get(kind), "traits", None) or Traits()


class Sampled:
    """A connector that reads only the first `limit` rows of each table: for a local check of a source, never for data
    that is kept (a run that samples says so in its run record and publishes nothing). Pages are read until a table
    has `limit` rows' worth (`options.page_size` rows a page, else one row a page), then the decoded tables are cut.

    With `to_end` one page more is read, so that a source that fits in a page is read to where its paging ends: a last
    page the reader cannot take is found by a check, not first by the fetch."""

    def __init__(self, inner: Connector, limit: int, *, to_end: bool = False) -> None:
        self._inner = inner
        self._limit = limit
        per_page = max(1, int(getattr(getattr(inner, "_options", None), "page_size", 1) or 1))
        self._want = -(-limit // per_page) + to_end
        if hasattr(inner, "max_pages"):
            inner.max_pages = self._want  # pyright: ignore[reportAttributeAccessIssue]  the connector stops fetching

    @property
    def cache(self) -> PageCache | None:
        return self._inner.cache

    @cache.setter
    def cache(self, value: PageCache | None) -> None:
        self._inner.cache = value

    def spool_into(self, folder: Path) -> bool:
        return spool_into(self._inner, folder)

    @property
    def state(self) -> Mapping[str, Any]:
        return self._inner.state

    def row_key(self, table: str) -> str | None:
        return self._inner.row_key(table)

    def probe(self) -> Probe:
        return self._inner.probe()

    def count(self) -> int | None:
        return None  # the upstream's count is of the whole, and a sample never matches it

    def pages(self) -> Iterator[Page]:
        want = self._want
        seen: dict[str, int] = {}
        for page in self._inner.pages():
            key = f"{page.table}/{page.part}"
            seen[key] = seen.get(key, 0) + 1
            if page.part != "rows" or seen[key] <= want:
                yield page

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        return {name: table.slice(0, self._limit) for name, table in self._inner.decode(pages).items()}


def build(spec: ConnectorSpec, context: ConnectorContext, *, limit: int | None = None) -> Connector:
    _load()
    cls = _KINDS.get(spec.kind)
    if cls is None:
        raise ChangedShapeError(f"{spec.source_id}: connector kind {spec.kind!r} is not built yet")
    try:
        options = cls.Options.model_validate(dict(spec.options))
    except ValidationError as exc:
        first = exc.errors()[0]
        raise OptionsError(f"{spec.source_id}: options {first['loc']}: {first['msg']}") from None
    connector = cast("Connector", cls(spec, options, context))
    return cast("Connector", Sampled(connector, limit)) if limit else connector
