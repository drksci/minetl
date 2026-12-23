"""The connector registry: kinds are protocols, found by name (PLATFORM 3.2).

A module in this package defines a class with an `Options` model and registers it with `@connector("<kind>")`; nothing
else imports it. `build` finds the kind of a catalogue entry, validates the entry's `options:` against the kind's own
model, and constructs the connector. A kind that is not registered, or options it does not accept, is a
`ChangedShapeError` naming the source.
"""

from __future__ import annotations

import importlib
import pkgutil
import re
from collections.abc import Callable, Mapping
from typing import Any, cast

from pydantic import ValidationError

from minetl.connectors.kind import Answer, Kind, Traits
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec, Options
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
    if not getattr(cls, "is_whole", True):
        return "a collection: many files, landed a batch at a time"
    return None


def is_collection(kind: str) -> bool:
    """Whether a source of this kind is many files, fetched a batch at a time (`kind.Collection`)."""
    _load()
    return not getattr(_KINDS.get(kind), "is_whole", True)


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


def kind_of_address(address: str) -> tuple[str, int] | None:
    """(the kind an address's path and query say it is, where in them the pattern that says so ends)."""
    _load()
    found = [
        (match.end(), match.end() - match.start(), kind)
        for kind in _KINDS
        if (pattern := traits(kind).address)
        for match in re.finditer(pattern, address)
    ]
    return (max(found)[2], max(found)[0]) if found else None


def kind_of_answer(answer: Answer) -> str | None:
    """The kind an answer is, by what each kind says of its own."""
    _load()
    said = (kind for kind in sorted(_KINDS) if (is_one := traits(kind).answers) is not None and is_one(answer))
    return next(said, None)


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
    kind = cast("Kind", cls(spec, options, context))
    if limit:
        kind.limit_rows(limit)
    return kind
