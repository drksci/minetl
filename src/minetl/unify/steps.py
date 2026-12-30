"""The layer's steps over the stored tables of the mapped sources, and the files they write (design section 10).

Map is a step for each stored table, run by the engine: its CocoIndex component is memoised on the step's input hash,
which names everything that the table's rows depend on, and `map_table` is given no more than that. So a second run
maps nothing, and a changed code row maps the tables that name its file.

`statement/<source>` is then written whole from the tables' staged rows. A table that fails keeps the rows the file has
of it; a table that left the mapping has none. The files are laid out as a store's, under `unify/` in the work folder:
they can be made again, and the store's `facets/statement` is still the rebuild's own facet (task 3.7).

Task 2.8b's steps (pairs, join, bucket, choose, the kinds' tables, `check`) read `statement_path` of each source; they
belong after `map_sources`.
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import astuple, dataclass, field
from pathlib import Path
from typing import Any, cast

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts.columns import SOURCE_ROW_HASH
from minetl.contracts.keys import input_hash
from minetl.contracts.metadata import (
    META_CONTENT,
    META_CRS,
    META_FETCHED,
    META_INPUT,
    META_KIND,
    META_PRODUCER,
    META_STEPS,
    META_VERSION,
)
from minetl.contracts.paths import facet_partition, facet_path, facet_prefix
from minetl.contracts.statement import STATEMENT_SCHEMA, Evidence
from minetl.contracts.states import OutputKind
from minetl.contracts.types import UnifyTable
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import MinetlError
from minetl.engine.app import ROW_GROUP, Counts, Engine, Step
from minetl.engine.stamp import content_hash, stamp
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files, FsFiles
from minetl.store.tables import part_paths
from minetl.unify.map import box_of, map_table
from minetl.unify.mapping import FILE, FIXED_TERM, MappingError, SourceMapping, TableMapping, load_mapping, parsed_query
from minetl.unify.model import Enum, Kind, Ontology, Property, Term, load, named
from minetl.unify.select import time_limited
from minetl.unify.vocabulary import DEFINITIONS

Log = Callable[[str], None]
STATEMENT = Output(UnifyTable.STATEMENT, id=("id",), unhashed=("as_at",))
# its version is that of the mapping code: raise it when `map_table` or what it calls gives other rows
MAP = ProducerSpec(id="map", version=1, outputs=(STATEMENT,))
LAYER = "unify"  # the layer's folder in the work folder
STATE = "steps"  # beside the files, the engines' staging and state: a folder a source
MEMORY_LIMIT = "1GB"  # of DuckDB, for each step: 1.28 million statements then peaked at 2.3 GB (plan, row 2.8a)
THREADS = 2
SECONDS = 900  # after which a step's queries are interrupted: the largest table measured took 89 s


class UnmappableError(MinetlError):
    """A stored table cannot be mapped as it is; the message names no value of it."""


@dataclass
class Mapped:
    """What a run did, in counts and names."""

    tables: int = 0  # whose map ran
    written: dict[str, int] = field(default_factory=lambda: {})  # source -> rows of the file this run wrote
    failed: dict[str, str] = field(default_factory=lambda: {})  # `source` or `source/table` -> why


def mapped_sources(catalog: Path) -> list[str]:
    """The sources that have a mapping folder."""
    return sorted(p.parent.name for p in (catalog / "mappings").glob(f"*/{FILE}"))


def layer_files(work: Path) -> Files:
    """Where the layer's tables are."""
    return FsFiles(f"file://{(work / LAYER).resolve()}")


def statement_path(source: str) -> str:
    return facet_path(UnifyTable.STATEMENT, source, 0)


def duckdb_config(spill: Path) -> dict[str, Any]:
    return {"memory_limit": MEMORY_LIMIT, "threads": THREADS, "temp_directory": str(spill)}


def used_vocabulary(ontology: Ontology, said: TableMapping, mapping: SourceMapping) -> Ontology:
    """Of the vocabulary, only what mapping the table `said` reads: the properties it can state and those their
    `applies` asks about, the codes of their lists, and the types of both. No title, description or alias. What is left
    out here is not seen by `map_table`, so it cannot change a row without changing the step's input."""
    classes: dict[str, Kind] = {}
    lists = {
        r.of.split(".", 1)[0] for b in said.blocks for r in b.columns.values() if r.of and FIXED_TERM.fullmatch(r.of)
    }
    ranges = {ontology.default_range}
    wanted: dict[str, set[str]] = {}
    for block in said.blocks:
        names = wanted.setdefault(block.record.kind, set())
        names.update(block.constant)
        for row in block.columns.values():
            codes = [c for stem in row.codes for c in mapping.codes[stem]]
            names.update(row.is_)
            lists.update(c.vocabulary for c in codes if c.vocabulary)
            if row.names:
                names.update(c.term for c in codes if c.term)
    for kind, names in wanted.items():
        if (holder := ontology.classes.get(kind)) is None:
            continue  # `map_table` says so
        kept: dict[str, Property] = {}
        todo = sorted(names)
        while todo:
            name = todo.pop()
            if name in kept or (found := holder.attributes.get(name)) is None:
                continue
            notes = found.annotations
            kept[name] = Property(
                range=found.range,
                unit=found.unit,
                minimum_value=found.minimum_value,
                maximum_value=found.maximum_value,
                pattern=found.pattern,
                annotations=type(notes)(of=notes.of, applies=notes.applies, past=notes.past, choose=notes.choose),
            )
            ranges.add(found.range or ontology.default_range)
            lists.update([notes.of] if notes.of else [])
            todo += sorted(named(notes.applies)[0]) if notes.applies else []
        classes[kind] = Kind(attributes=kept)
    types: set[str] = set()
    for range_ in ranges:
        while range_ in ontology.types and range_ not in types:
            types.add(range_)
            range_ = ontology.types[range_].typeof
    for range_ in ranges & ontology.classes.keys():
        classes.setdefault(range_, Kind())
    enums = {
        name: Enum(permissible_values={code: Term() for code in ontology.enums[name].permissible_values})
        for name in sorted((lists | ranges) & ontology.enums.keys())
    }
    return Ontology.model_construct(
        id=ontology.id,
        name=ontology.name,
        default_range=ontology.default_range,
        types={name: ontology.types[name] for name in sorted(types)},
        classes=classes,
        enums=enums,
    )


async def _table_step(
    store: Files,
    catalog: Path,
    ontology: Ontology,
    mapping: SourceMapping,
    table: str,
    licence: str,
    spill: Path,
) -> Step:
    """The step that maps one stored table. Its input hash names all that `map_table` is given."""
    source = mapping.source
    files: list[Path] = []
    parts: list[tuple[str, str, str]] = []
    for path in await part_paths(store, source, table):
        if (local := store.local_path(path)) is None:
            raise UnmappableError("the layer is made of a store on this machine")
        schema = pq.read_schema(local)
        meta = {k.decode(): v.decode() for k, v in (schema.metadata or {}).items() if k.startswith(b"minetl.")}
        if SOURCE_ROW_HASH not in schema.names or not {META_CONTENT, META_FETCHED} <= meta.keys():
            raise UnmappableError("decoded by an older version, and it could not be decoded again")
        files.append(Path(local))
        parts.append((meta[META_CONTENT], meta[META_FETCHED], meta.get(META_CRS, "")))
    if not files:
        raise UnmappableError("not stored")
    said = mapping.tables[table]
    queries = {b.query: mapping.queries[b.query] for b in said.blocks if b.query}
    codes = {stem: mapping.codes[stem] for b in said.blocks for r in b.columns.values() for stem in r.codes}
    given = SourceMapping(source, {table: said}, queries, codes)
    vocabulary = used_vocabulary(ontology, said, mapping)
    params = {
        "source": source,
        "table": table,
        "licence": licence,
        "parts": parts,
        "box": box_of(catalog, said),
        "mapping": said.model_dump(mode="json", by_alias=True),
        "columns": [list(b.columns) for b in said.blocks],  # their order is that of a statement's `columns`
        "queries": {name: parsed_query(sql) for name, sql in queries.items()},
        "codes": {stem: [astuple(row) for row in rows] for stem, rows in codes.items()},
        "vocabulary": vocabulary.model_dump(mode="json", by_alias=True, exclude_defaults=True),
    }

    async def load_nothing() -> None:
        return None

    def compute(_: None) -> Mapping[str, pa.Table]:
        rows = map_table(
            files,
            catalog=catalog,
            mapping=given,
            table=table,
            ontology=vocabulary,
            licence=licence,
            config=duckdb_config(spill),
            seconds=SECONDS,
        )
        return {STATEMENT.name: rows}

    return Step(
        producer=MAP,
        partition=source,
        input_hash=input_hash({}, params),
        load=load_nothing,
        compute=compute,
        source=source,
        licence=licence,
        piece=table,
    )


def _why(error: BaseException) -> str:
    """In words that quote no data: a message of ours, else the error's class."""
    if isinstance(error, (MappingError, UnmappableError)):
        return str(error)
    if isinstance(error, duckdb.InterruptException):
        return f"interrupted after {SECONDS} s"
    return type(error).__name__


async def _footer(out: Files, path: str) -> dict[str, str]:
    if not await out.exists(path):
        return {}
    local = out.local_path(path)
    schema = pq.read_schema(local or io.BytesIO(await out.read(path)))
    return {k.decode(): v.decode() for k, v in (schema.metadata or {}).items() if not k.startswith(b"ARROW")}


def _text(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def _whole(staged: Sequence[Path], before: Path | None, carried: Sequence[str], spill: Path) -> pa.Table:
    """The staged rows of the mapped tables, and the rows that `before` has of the `carried` ones, in order."""
    selects = [f"SELECT * FROM read_parquet([{', '.join(_text(str(f)) for f in staged)}])"] if staged else []
    if before is not None and carried:
        tables = ", ".join(map(_text, carried))
        selects.append(
            f"SELECT * FROM read_parquet({_text(str(before))})"
            f" WHERE json_extract_string(evidence, {_text(f'$.{Evidence.TABLE}')}) IN ({tables})"
        )
    if not selects:  # no table states anything
        empty = STATEMENT_SCHEMA.empty_table()
        return stamp(
            empty, STATEMENT, producer=MAP.id, producer_version=MAP.version, input_hash="", source="", licence=""
        )[0]
    with duckdb.connect(config=duckdb_config(spill)) as con, time_limited(con, SECONDS):
        con.execute("SET enable_geoparquet_conversion = false")
        return con.sql(
            f'SELECT * FROM ({" UNION ALL BY NAME ".join(selects)}) ORDER BY record_id, "property", id'
        ).to_arrow_table()


async def _write(
    out: Files, source: str, steps: Sequence[Step], failed: Sequence[str], staging: Path, spill: Path
) -> int | None:
    """`statement/<source>`, whole: the rows written, or none where the file already holds what it should."""
    path = statement_path(source)
    before = await _footer(out, path)
    held: dict[str, str] = json.loads(before.get(META_STEPS, "{}"))
    now = {s.piece: s.input_hash for s in steps} | {t: held[t] for t in failed if t in held}
    if before and now == held and before.get(META_VERSION) == str(MAP.version):
        return None
    if failed and not now:
        return None  # nothing of it was ever written, and nothing can be now
    previous = out.local_path(path) if before else None
    rows = _whole(
        [f for s in steps for _, f in s.staged_files(staging)],
        None if previous is None else Path(previous),
        [t for t in failed if t in held],
        spill,
    )
    meta = {
        META_PRODUCER: MAP.id,
        META_VERSION: str(MAP.version),
        META_KIND: OutputKind.FACET,
        META_INPUT: input_hash(now, {}),
        META_CONTENT: content_hash(cast("list[str]", rows["row_hash"].to_pylist())),
        META_STEPS: json.dumps(now, sort_keys=True),
    }
    await out.write(path, parquet_bytes(rows, meta, row_group_size=ROW_GROUP))
    return rows.num_rows


async def map_sources(
    store: Files, catalog: Path, sources: Sequence[str], work: Path, spill: Path, log: Log = lambda _: None
) -> Mapped:
    """Map the stored tables of `sources`, each of which has a mapping folder, and write `statement/<source>`. `spill`
    is DuckDB's folder; the caller empties it. A source or table that fails is named, and the others go on. The files
    of a source that is withdrawn are removed."""
    catalogue = Catalogue(catalog)
    ontology = load(catalog / DEFINITIONS)
    out, done = layer_files(work), Mapped()
    for source in sources:
        if source in catalogue.withdrawn:
            await _remove(out, source)
            continue
        try:
            mapping = load_mapping(catalog, source)
            licence = catalogue.source(source).licence
        except Exception as exc:
            done.failed[source] = _why(exc)
            continue
        steps: list[Step] = []
        failed: list[str] = []
        for table, said in mapping.tables.items():
            if not said.blocks:
                continue
            try:
                steps.append(await _table_step(store, catalog, ontology, mapping, table, licence, spill))
            except Exception as exc:
                done.failed[f"{source}/{table}"] = _why(exc)
                failed.append(table)
        engine = Engine(work / LAYER / STATE / source, MAP.id)
        counts = Counts()
        if steps:
            counts = await _update(engine, steps, log)
        done.tables += counts.calls.get(MAP.id, 0)
        for step in list(steps):
            if error := counts.failed.get(step.key, counts.error):
                done.failed[f"{source}/{step.piece}"] = _why(error)
                failed.append(step.piece)
                steps.remove(step)
        try:
            if (rows := await _write(out, source, steps, failed, engine.files, spill)) is not None:
                done.written[source] = rows
        except Exception as exc:
            done.failed[source] = _why(exc)
    return done


async def _update(engine: Engine, steps: Sequence[Step], log: Log) -> Counts:
    """One table at a time, so that the run holds one table's rows. The engine runs its own loop, in a thread."""
    return await asyncio.to_thread(engine.update, steps, None, log, one_at_a_time=True)


async def _remove(out: Files, source: str) -> None:
    if await out.exists(path := statement_path(source)):
        await out.delete(path)


async def forget_unmapped(catalog: Path, work: Path) -> None:
    """Remove the files of a source that no longer has a mapping folder: all its tables have left the mapping."""
    out, mapped = layer_files(work), set(mapped_sources(catalog))
    for path in await out.list(facet_prefix(UnifyTable.STATEMENT)):
        if facet_partition(path) not in mapped:
            await out.delete(path)
