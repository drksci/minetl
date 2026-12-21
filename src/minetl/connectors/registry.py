"""The connector registry: kinds are protocols, found by name (PLATFORM 3.2).

A module in this package defines a class with an `Options` model and registers it with `@connector("<kind>")`; nothing
else imports it. `build` finds the kind of a catalogue entry, validates the entry's `options:` against the kind's own
model, and constructs the connector. A kind that is not registered, or options it does not accept, is a
`ChangedShapeError` naming the source.
"""

from __future__ import annotations

import importlib
import pkgutil
from collections.abc import Callable
from typing import Any, cast

from pydantic import ValidationError

from minetl.connectors.ports import Connector, ConnectorContext, ConnectorSpec
from minetl.core.errors import ChangedShapeError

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


def build(spec: ConnectorSpec, context: ConnectorContext) -> Connector:
    _load()
    cls = _KINDS.get(spec.kind)
    if cls is None:
        raise ChangedShapeError(f"{spec.source_id}: connector kind {spec.kind!r} is not built yet")
    try:
        options = cls.Options.model_validate(dict(spec.options))
    except ValidationError as exc:
        first = exc.errors()[0]
        raise ChangedShapeError(f"{spec.source_id}: options {first['loc']}: {first['msg']}") from None
    return cast("Connector", cls(spec, options, context))
