"""The `example_document` connector kind: a register served whole, as one JSON list of records."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, cast

import pyarrow as pa

from minetl.connectors.drive import json_answer
from minetl.connectors.kind import Ask, Body, Get, Kind, Traits, Unit
from minetl.connectors.mirrored import Storage
from minetl.connectors.ports import DATA, JSON, Options, Probe
from minetl.connectors.registry import connector
from minetl.core.canon import sha256_hex
from minetl.core.errors import ChangedShapeError


@connector("example_document")
class ExampleDocument(Kind):
    """The records of a register that is one JSON document."""

    traits = Traits(storage=(Storage.KEEP, Storage.NEVER))
    Options = Options  # no options of its own: any key under `options:` is refused

    def _ask(self) -> Ask:
        return Ask(self.spec.url, hold=True)  # asked once in a run: the marker and the unit share the answer

    def units(self, get: Get) -> Iterable[Unit]:
        yield Unit(DATA, "document", self._ask(), JSON)

    def mark(self, get: Get) -> Mapping[str, Probe]:
        return {DATA: Probe(fingerprint=sha256_hex(get(self._ask()).body), strong=True)}

    def parse(self, bodies: Iterable[Body]) -> Mapping[str, pa.Table]:
        (body,) = bodies
        records = json_answer(body.read(), "the register is cut short")
        if not isinstance(records, list):
            raise ChangedShapeError("the register is not a list")
        rows = cast("list[dict[str, Any]]", records)
        names = dict.fromkeys(name for row in rows for name in row)  # of every record: the first may lack a field
        return {DATA: pa.table({name: [row.get(name) for row in rows] for name in names})}
