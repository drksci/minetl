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
import shutil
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
from minetl.contracts.statement import Evidence
from minetl.contracts.states import OutputKind
from minetl.contracts.types import UnifyTable
from minetl.core.arrow import write_parquet
from minetl.core.errors import MinetlError
from minetl.engine.app import ROW_GROUP, Counts, Engine, Step
from minetl.engine.stamp import content_hash
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files, FsFiles
from minetl.store.tables import part_paths
from minetl.unify.map import box_of, map_table
from minetl.unify.mapping import FILE, FIXED_TERM, MappingError, SourceMapping, TableMapping, load_mapping, parsed_query
from minetl.unify.model import Enum, Kind, Ontology, Property, Term, load, named
from minetl.unify.readers import READERS
from minetl.unify.select import time_limited
from minetl.unify.vocabulary import DEFINITIONS

Log = Callable[[str], None]
STATEMENT = Output(UnifyTable.STATEMENT, id=("id",), unhashed=("as_at",))
# its version is that of the mapping code: raise it when `map_table` or what it calls gives other rows
MAP = ProducerSpec(id="map", version=2, outputs=(STATEMENT,))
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
    kept: set[str] = field(default_factory=lambda: set[str]())  # of the failed, those whose last rows are still there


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
            names.update(p for r in row.readers if r in READERS for p in READERS[r].states)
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
    # what only matching reads is kept from the map, so that a change of it maps nothing
    said = mapping.tables[table].model_copy(update=dict.fromkeys(("lang", "distance_m", "copied_m")))
    queries = {b.query: mapping.queries[b.query] for b in said.blocks if b.query}
    codes = {stem: mapping.codes[stem] for b in said.blocks for r in b.columns.values() for stem in r.codes}
    given = SourceMapping(source, {table: said}, queries, codes)
    vocabulary = used_vocabulary(ontology, said, mapping)
    params = {
        "version": MAP.version,  # so that rows kept of an older version are not taken for rows of this one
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


def _whole(
    staged: Sequence[Path],
    before: Path | None,
    carried: Sequence[str],
    spill: Path,
    meta: Mapping[str, str],
    file: Path,
) -> int:
    """Write to `file` the staged rows of the mapped tables, and the rows that `before` has of the `carried` ones, in
    order, a row group at a time. The rows there are; with none, no file is made."""
    selects = [f"SELECT * FROM read_parquet([{', '.join(_text(str(f)) for f in staged)}])"] if staged else []
    if before is not None and carried:
        tables = ", ".join(map(_text, carried))
        selects.append(
            f"SELECT * FROM read_parquet({_text(str(before))})"
            f" WHERE json_extract_string(evidence, {_text(f'$.{Evidence.TABLE}')}) IN ({tables})"
        )
    if not selects:  # no table states anything
        return 0
    with duckdb.connect(config=duckdb_config(spill)) as con, time_limited(con, SECONDS):
        con.execute("SET enable_geoparquet_conversion = false")
        con.execute(
            f"CREATE TEMP TABLE _whole AS SELECT * FROM ({' UNION ALL BY NAME '.join(selects)})"
            ' ORDER BY record_id, "property", id'
        )
        hashes = cast("list[str]", con.sql("SELECT row_hash FROM _whole").to_arrow_table()["row_hash"].to_pylist())
        if hashes:
            batches = cast("pa.RecordBatchReader", con.execute("SELECT * FROM _whole").to_arrow_reader(ROW_GROUP))
            write_parquet(
                file,
                batches.schema,
                batches,
                {**meta, META_CONTENT: content_hash(hashes)},
                row_group_size=ROW_GROUP,
            )
    return len(hashes)


async def _held(out: Files, source: str) -> dict[str, str]:
    """The tables whose rows `statement/<source>` holds, each with the input hash of the step that made them."""
    return json.loads((await _footer(out, statement_path(source))).get(META_STEPS, "{}"))


async def _write(
    out: Files, source: str, steps: Sequence[Step], failed: Sequence[str], folder: Path, spill: Path
) -> int | None:
    """`statement/<source>`, whole: the rows written, or none where the file already holds what it should. A source
    that says nothing has no file (design section 10); 0 says that one was removed."""
    path = statement_path(source)
    before = await _footer(out, path)
    held = await _held(out, source)
    now = {s.piece: s.input_hash for s in steps} | {t: held[t] for t in failed if t in held}
    if before and now == held and before.get(META_VERSION) == str(MAP.version):
        return None
    if failed and not now:
        return None  # nothing of it was ever written, and nothing can be now
    previous = out.local_path(path) if before else None
    meta = {
        META_PRODUCER: MAP.id,
        META_VERSION: str(MAP.version),
        META_KIND: OutputKind.FACET,
        META_INPUT: input_hash(now, {}),
        META_STEPS: json.dumps(now, sort_keys=True),
    }
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "whole.parquet"
    try:
        rows = _whole(
            [f for s in steps for _, f in s.staged_files(folder / "files")],
            None if previous is None else Path(previous),
            [t for t in failed if t in held],
            spill,
            meta,
            file,
        )
        if rows:
            await out.put_file(path, file)
        elif before:
            await out.delete(path)
        else:
            return None
    finally:
        file.unlink(missing_ok=True)
    return rows


async def _forget(out: Files, staged: Path, mapped: set[str]) -> None:
    """Remove what this step made of a source that is withdrawn or has no mapping folder: its `statement` and its
    steps' folder."""
    found = {facet_partition(p) for p in await out.list(facet_prefix(UnifyTable.STATEMENT))}
    if staged.is_dir():
        found |= {p.name for p in staged.iterdir() if p.is_dir()}
    for source in found - mapped:
        if await out.exists(path := statement_path(source)):
            await out.delete(path)
        shutil.rmtree(staged / source, ignore_errors=True)


async def map_sources(
    store: Files, catalog: Path, sources: Sequence[str], work: Path, spill: Path, log: Log = lambda _: None
) -> Mapped:
    """Map the stored tables of `sources`, each of which has a mapping folder, and write `statement/<source>`. `spill`
    is DuckDB's folder; the caller empties it. A source or table that fails is named, and the others go on. What was
    made of a source that is withdrawn or no longer mapped is removed, whichever `sources` are asked for."""
    catalogue = Catalogue(catalog)
    ontology = load(catalog / DEFINITIONS)
    out, done = layer_files(work), Mapped()
    staged = work / LAYER / STATE
    await _forget(out, staged, set(mapped_sources(catalog)) - catalogue.withdrawn)
    for source in sources:
        if source in catalogue.withdrawn:
            continue
        try:
            mapping = load_mapping(catalog, source)
            licence = catalogue.source(source).licence
        except Exception as exc:
            done.failed[source] = _why(exc)
            if await out.exists(statement_path(source)):
                done.kept.add(source)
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
        engine = Engine(staged / source, MAP.id)
        counts = Counts()
        if steps:
            try:
                counts = await _update(engine, steps, log)
            except Exception as exc:  # the engine's own: its source fails, and the others go on
                counts = Counts(error=exc)
        done.tables += counts.calls.get(MAP.id, 0)
        for step in list(steps):
            if error := counts.failed.get(step.key, counts.error):
                done.failed[f"{source}/{step.piece}"] = _why(error)
                failed.append(step.piece)
                steps.remove(step)
        try:
            if (rows := await _write(out, source, steps, failed, engine.work, spill)) is not None:
                done.written[source] = rows
        except Exception as exc:
            done.failed[source] = _why(exc)
            if await out.exists(statement_path(source)):
                done.kept.add(source)
        held = await _held(out, source)
        done.kept.update(f"{source}/{table}" for table in failed if table in held)
    return done


async def _update(engine: Engine, steps: Sequence[Step], log: Log) -> Counts:
    """One table at a time, so that the run holds one table's rows. The engine runs its own loop, in a thread."""
    return await asyncio.to_thread(engine.update, steps, None, log, one_at_a_time=True)
