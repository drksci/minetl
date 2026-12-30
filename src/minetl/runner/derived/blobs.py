"""`blob` and `blob_origin` in `run`, from the stored snapshots and listings.

A file is offered by a listing: a table whose kind says that its rows are files (`Kind.lists_files`), the listing of a
source kept by reference, and the units of each collection over either. `blob_origin` is partitioned by the source that
lists, so that a fetch of files rewrites the addresses of that source alone. `blob` is one partition, the contents of
every collection's stored files. A source whose terms rule out passing it on has neither.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import batched
from typing import Any, cast

import pyarrow as pa

from minetl.connectors import registry
from minetl.contracts import Storage, input_hash, jcs, sha256_hex
from minetl.contracts.paths import ALL
from minetl.engine.app import Step
from minetl.landing.connector import LISTING, storage_of
from minetl.landing.ports import UnitRecord
from minetl.producers.blob import BLOB, BLOB_ORIGIN, blob_rows, origin_rows
from minetl.runner.catalogue import is_on_demand
from minetl.runner.derived.reader import Reader

_URL, _MARKER = "url", "marker"
_LISTING_VERSION = "version"  # the column of a listing by reference that says when a file changed
_OFFERS = pa.schema([(_URL, pa.string()), (_MARKER, pa.string())])
_BATCH = 100_000  # offers turned into Arrow at a time


@dataclass(frozen=True)
class _Source:
    source_id: str
    kind: str
    collects: str | None  # the source that lists a collection's files
    storage: str


def _passed_on(reader: Reader) -> list[_Source]:
    """The sources of a built kind whose terms (D177) and ours let them be passed on."""
    out: list[_Source] = []
    for source_id, entry in sorted(reader.catalogue.entries.items()):
        kind = str(entry.get("kind"))
        if kind not in registry.registered() or entry.get("redistribute") is False or is_on_demand(entry):
            continue
        if source_id in reader.catalogue.withdrawn:
            continue
        options = cast("Mapping[str, Any]", entry.get("options") or {})
        collects = str(options["from"]) if registry.is_collection(kind) and "from" in options else None
        mode = storage_of(kind, cast("str | None", entry.get("storage")))
        out.append(_Source(source_id, kind, collects, str(mode)))
    return out


def _digest(rows: Sequence[Sequence[object]]) -> str:
    return sha256_hex(jcs([list(r) for r in rows]))


async def blob_steps(reader: Reader) -> Sequence[Step]:
    collections = [s for s in _passed_on(reader) if s.collects]
    held = {s.source_id: (s, units) for s in collections if (units := list(await reader.held(s.source_id)))}
    if not held:
        return []
    inputs = {
        f"held:{source}": _digest(sorted([u.sha256, u.media_type, u.byte_count] for u in units))
        for source, (_, units) in held.items()
    }

    licences = {source: reader.catalogue.source(source).licence for source in held}

    async def load() -> list[tuple[UnitRecord, str, str]]:
        return [(u, s.storage, licences[source]) for source, (s, units) in held.items() for u in units]

    def compute(read: list[tuple[UnitRecord, str, str]]) -> dict[str, pa.Table]:
        return {"blob": blob_rows(read)}

    params = {source: [s.storage, licences[source]] for source, (s, _) in held.items()}
    return [Step(producer=BLOB, partition=ALL, input_hash=input_hash(inputs, params), load=load, compute=compute)]


def _listed(source: _Source) -> dict[str, tuple[str, ...]]:
    """Resource -> the columns that say which files it offers."""
    cls = registry.registered()[source.kind]
    out: dict[str, tuple[str, ...]] = {r: cls.offered_columns for r in cls.lists_files}
    if source.storage == Storage.REFERENCE and not registry.traits(source.kind).is_listing:
        out[LISTING] = (_URL, _LISTING_VERSION)
    return out


def _offers(source: _Source, resource: str, table: pa.Table) -> pa.Table:
    if resource == LISTING:
        return table.rename_columns([_URL, _MARKER])
    return registry.registered()[source.kind].offered(table)


async def origin_steps(reader: Reader) -> Sequence[Step]:
    sources = _passed_on(reader)
    steps: list[Step] = []
    for source in sources:
        if source.collects:
            continue
        tables = {r: (await reader.tables(source.source_id, r), c) for r, c in _listed(source).items()}
        collections = [s for s in sources if s.collects == source.source_id]
        held = {s.source_id: list(await reader.held(s.source_id)) for s in collections}
        if not any(paths for paths, _ in tables.values()) and not any(held.values()):
            continue
        steps.append(await _origin_step(reader, source, tables, held))
    return steps


async def _origin_step(
    reader: Reader,
    source: _Source,
    tables: Mapping[str, tuple[Sequence[str], tuple[str, ...]]],
    held: Mapping[str, Sequence[UnitRecord]],
) -> Step:
    inputs = {p: await reader.content(p) for paths, _ in tables.values() for p in paths}
    inputs |= {f"held:{s}": _digest([[u.unit_id, u.sha256] for u in units]) for s, units in held.items()}
    plan = reader.catalogue.source(source.source_id)
    params = {
        "licence": plan.licence,
        "entries": [reader.catalogue.source(s).entry.entry_sha256 for s in (source.source_id, *held)],
    }

    async def load() -> tuple[list[pa.Table], dict[str, str]]:
        offers = [
            _offers(source, resource, await reader.table(path, columns))
            for resource, (paths, columns) in tables.items()
            for path in paths
        ]
        fetched: dict[str, str] = {}
        for collection, units in held.items():
            now = {u.unit_id: u.sha256 for u in units}  # the later of two fetches of one file stands
            for batch in batched(await reader.offered(collection), _BATCH):
                pairs = [(url, o.marker) for o in batch for url in o.urls]
                columns = [pa.array([u for u, _ in pairs], pa.string()), pa.array([m for _, m in pairs], pa.string())]
                offers.append(pa.table(columns, schema=_OFFERS))
                # to the first address alone: an alternate is not fetched
                fetched |= {o.urls[0]: now[o.unit_id] for o in batch if o.unit_id in now}
        return offers, fetched

    def compute(read: tuple[list[pa.Table], dict[str, str]]) -> dict[str, pa.Table]:
        offers, fetched = read
        return {"blob_origin": origin_rows(offers, fetched, source=source.source_id, licence=plan.licence)}

    hashed = input_hash(inputs, params)
    return Step(
        producer=BLOB_ORIGIN, partition=source.source_id, input_hash=hashed, load=load, compute=compute,
        source=source.source_id, licence=plan.licence,
    )  # fmt: skip
