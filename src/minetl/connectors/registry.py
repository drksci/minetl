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
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
from pydantic import ValidationError

from minetl.connectors.kind import Kind, Traits
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import (
    Connector,
    ConnectorContext,
    ConnectorSpec,
    Options,
    Page,
    PageCache,
    Probe,
    spool_into,
)
from minetl.core.errors import ChangedShapeError, OptionsError

_KINDS: dict[str, type[Any]] = {}
_loaded = False


def connector[K: type[Kind]](kind: str) -> Callable[[K], K]:
    def register(cls: K) -> K:
        if kind in _KINDS:
            raise ValueError(f"connector kind {kind!r} is registered twice")
        if problem := _not_a_kind(cls):
            raise TypeError(f"connector kind {kind!r}: {getattr(cls, '__name__', cls)!s} {problem}")
        _KINDS[kind] = cls
        return cls

    return register


def _not_a_kind(cls: object) -> str:
    """What a class lacks to be registered; empty when nothing."""
    if not (isinstance(cls, type) and issubclass(cls, Kind)):
        return "is not a Kind"
    if open_members := sorted(cls.__abstractmethods__):
        return f"leaves {', '.join(open_members)} open"
    if not (cls.__doc__ or "").split("\n")[0].strip():
        return "has no first docstring line"
    if not issubclass(getattr(cls, "Options", object), Options):
        return "declares no Options"
    if not cls.traits.storage:
        return "states no storage modes (traits.storage)"
    return ""


def check_storage(kind: str, storage: Storage | None) -> None:
    """Refuse a mode the kind does not support; a kind that is not built supports whatever its entry says."""
    _load()
    cls = _KINDS.get(kind)
    supported = traits(kind).storage
    if cls is not None and storage is not None and storage not in supported:
        raise ValueError(
            f"kind {kind!r} does not support storage {storage.value!r}, only {[m.value for m in supported]}"
        )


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
        self.kind = cast("Kind", inner).kind
        per_page = max(1, int(getattr(self.kind.options, "page_size", 1) or 1))
        self.kind.max_pages = -(-limit // per_page) + to_end  # the loop stops fetching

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
        seen: dict[tuple[str, str], int] = {}
        for page in self._inner.pages():
            of = (page.table, page.part)
            seen[of] = seen.get(of, 0) + 1
            if seen[of] <= cast("int", self.kind.max_pages):  # a kind that reads to the end gives more
                yield page

    def decode(self, pages: Iterable[Page]) -> Mapping[str, pa.Table]:
        return self.cut(self._inner.decode(pages))

    def cut(self, tables: Mapping[str, pa.Table]) -> Mapping[str, pa.Table]:
        return {name: table.slice(0, self._limit) for name, table in tables.items()}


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
    try:
        check_storage(spec.kind, spec.storage)
    except ValueError as exc:
        raise OptionsError(f"{spec.source_id}: {exc}") from None
    connector = cast("Connector", cls(spec, options, context))
    return cast("Connector", Sampled(connector, limit)) if limit else connector
