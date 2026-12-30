"""The layer's map over the stored tables of the mapped sources (design section 10); the steps after it are in
`things.py`.

Map is a step for each stored table, run by the engine: its CocoIndex component is memoised on the step's input hash,
which names everything that the table's rows depend on, and `map_table` is given no more than that. So a second run
maps nothing, and a changed code row maps the tables that name its file.

`statement/<source>` is then a step of `engine/graph.py`, written whole from the tables' staged rows. A table that
fails keeps the rows the file has of it; a table that left the mapping has none. The files are laid out as a store's,
under `unify/` in the work folder: they can be made again, and the store's `facets/statement` is still the rebuild's own
facet (task 3.7).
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
from minetl.contracts.paths import facet_partition, facet_path, facet_prefix, table_resource, tables_prefix
from minetl.contracts.statement import Evidence
from minetl.contracts.states import OutputKind
from minetl.contracts.types import ChangeOperation, ChangeState, UnifyTable
from minetl.core.arrow import write_parquet
from minetl.core.errors import MinetlError
from minetl.engine import graph
from minetl.engine.app import (
    ROW_GROUP,
    Counts,
    Engine,
    Step,
)
from minetl.engine.stamp import content_hash
from minetl.producers.spec import Output, ProducerSpec
from minetl.runner.catalogue import Catalogue
from minetl.store.files import Files, FsFiles
from minetl.store.tables import part_paths
from minetl.unify.areas import (
    StepError,
    own_peak,
)
from minetl.unify.changes import Change, lay
from minetl.unify.changes import read as read_changes
from minetl.unify.held import literal
from minetl.unify.map import box_of, map_table
from minetl.unify.mapping import FILE, FIXED_TERM, MappingError, SourceMapping, TableMapping, parsed_query
from minetl.unify.model import Enum, Kind, Ontology, Property, Term, load, named
from minetl.unify.readers import READERS
from minetl.unify.select import time_limited
from minetl.unify.trial import Inputs, Table, completed, live, mapped, persons
from minetl.unify.vocabulary import DEFINITIONS

Log = Callable[[str], None]
STATEMENT = Output(UnifyTable.STATEMENT, id=("id",), unhashed=("as_at",))
# its version is that of the mapping code: raise it when `map_table` or what it calls gives other rows
MAP = ProducerSpec(id="map", version=3, outputs=(STATEMENT,))
LAYER = "unify"  # the layer's folder in the work folder
STATE = "steps"  # beside the files, the engines' staging and state: a folder a source
CHANGES = "unify/changes.parquet"  # the `change` rows that are kept in the catalogue
FILE_STATE = "statement"  # in a source's folder: CocoIndex's state of its `statement` file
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
    peak_memory_bytes: int = 0  # of the run's process by the end of the maps
    failed: dict[str, str] = field(default_factory=lambda: {})  # `source` or `source/table` -> why
    kept: set[str] = field(default_factory=lambda: set[str]())  # of the failed, those whose last rows are still there


def mapped_sources(catalog: Path) -> list[str]:
    """The sources that have a mapping folder."""
    return sorted(p.parent.name for p in (catalog / "mappings").glob(f"*/{FILE}"))


def layer_sources(catalog: Path, rows: Sequence[Change]) -> list[str]:
    """The sources of the layer: those with a mapping folder, and those that an applied `change` row maps."""
    mapped = {r.subject.partition(":")[0] for r in live(rows) if r.operation is ChangeOperation.MAP}
    return sorted(mapped | set(mapped_sources(catalog)))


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
            names.update(p for r in row.readers for p in READERS[r.read].states)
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
    origins = {at: origin for at, origin in mapping.origins.items() if at[0] == table}
    given = SourceMapping(source, {table: said}, queries, codes, origins)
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
        "origins": sorted([column, str(origin)] for (of, column), origin in mapping.origins.items() if of == table),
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


def why(error: BaseException) -> str:
    """In words that quote no data: a message of ours, else the error's class."""
    if isinstance(error, (MappingError, UnmappableError, StepError)):
        return str(error)
    if isinstance(error, duckdb.InterruptException):
        return f"interrupted after {SECONDS} s"
    return type(error).__name__


async def footer(out: Files, path: str) -> dict[str, str]:
    if not await out.exists(path):
        return {}
    local = out.local_path(path)
    schema = pq.read_schema(local or io.BytesIO(await out.read(path)))
    return {k.decode(): v.decode() for k, v in (schema.metadata or {}).items() if not k.startswith(b"ARROW")}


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
    selects = [f"SELECT * FROM read_parquet([{', '.join(literal(str(f)) for f in staged)}])"] if staged else []
    if before is not None and carried:
        tables = ", ".join(map(literal, carried))
        selects.append(
            f"SELECT * FROM read_parquet({literal(str(before))})"
            f" WHERE json_extract_string(evidence, {literal(f'$.{Evidence.TABLE}')}) IN ({tables})"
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
            batches = cast("pa.RecordBatchReader", con.sql("SELECT * FROM _whole").to_arrow_reader(ROW_GROUP))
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
    return json.loads((await footer(out, statement_path(source))).get(META_STEPS, "{}"))


async def _write(
    out: Files, source: str, steps: Sequence[Step], failed: Sequence[str], folder: Path, state: Path, spill: Path
) -> int | None:
    """`statement/<source>`, whole: the rows written, or none where the file already holds what it should. A source
    that says nothing has no file (design section 10); 0 says that one was removed."""
    path = statement_path(source)
    before = await footer(out, path)
    held = await _held(out, source)
    now = {s.piece: s.input_hash for s in steps} | {t: held[t] for t in failed if t in held}
    if before and now == held and before.get(META_VERSION) == str(MAP.version):
        return None
    if failed and not now:
        return None  # nothing of it was ever written, and nothing can be now
    meta = {
        META_PRODUCER: MAP.id,
        META_VERSION: str(MAP.version),
        META_KIND: OutputKind.FACET,
        META_INPUT: input_hash(now, {}),
        META_STEPS: json.dumps(now, sort_keys=True),
    }
    folder.mkdir(parents=True, exist_ok=True)
    file = folder / "whole.parquet"
    target = Path(out.local_path(path) or "")
    carried = [t for t in failed if t in held]
    staged = [f for s in steps for _, f in s.staged_files(folder / "files")]
    written: list[int] = []

    async def work() -> graph.Made:
        rows = _whole(staged, target if before else None, carried, spill, meta, file)
        return graph.Made(rows, {target: file} if rows else {})

    async def main() -> None:
        written.append(await graph.result((FILE_STATE,), input_hash(now, {}), work))

    def progress() -> int:
        return file.stat().st_mtime_ns if file.exists() else 0

    # `full`: the file is not what it should be, whatever was written last
    try:
        await asyncio.to_thread(graph.run, state, f"minetl_statement_{source}", main, progress, full=True)
    finally:
        file.unlink(missing_ok=True)
    return written[0] if written[0] or before else None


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


def changes_of(catalog: Path) -> tuple[Change, ...]:
    path = catalog / CHANGES
    return read_changes(path) if path.is_file() else ()


def vocabulary_of(catalog: Path, rows: Sequence[Change]) -> tuple[Ontology, list[str]]:
    """The vocabulary with the applied rows over it, and the ids of those that could not be laid."""
    if not rows:
        return load(catalog / DEFINITIONS), []
    found = lay(catalog / DEFINITIONS, rows)
    return found.ontology, [refused.id for refused in found.refused]


async def mapping_of(
    store: Files, catalog: Path, source: str, rows: Sequence[Change], licence: str, work: Path, spill: Path
) -> tuple[SourceMapping, list[str]]:
    """The person's mapping of a source with the applied `map` rows over it, and the ids of those that could not be
    laid."""
    mine = [
        r
        for r in rows
        if r.subject.startswith(f"{source}:") and r.operation in (ChangeOperation.MAP, ChangeOperation.UNDO)
    ]
    if not any(r.operation is ChangeOperation.MAP and r.state is ChangeState.APPLIED for r in mine):
        return persons(catalog, source), []
    tables: list[Table] = []
    for name in sorted({table_resource(p) for p in await store.list(tables_prefix(source))}):
        files = tuple(
            Path(local) for path in await part_paths(store, source, name) if (local := store.local_path(path))
        )
        tables.append(Table(source, name, files, licence))
    inputs = Inputs(catalog / DEFINITIONS, catalog, tuple(tables), map_table, work)
    found, faults = mapped(inputs, mine)
    mapping = found[source]
    for table in tables:
        mapping = completed(mapping, table, duckdb_config(spill))
    return mapping, list(faults)


async def map_sources(
    store: Files, catalog: Path, sources: Sequence[str], work: Path, spill: Path, log: Log = lambda _: None
) -> Mapped:
    """Map the stored tables of `sources`, each of which has a mapping folder, and write `statement/<source>`. `spill`
    is DuckDB's folder; the caller empties it. A source or table that fails is named, and the others go on. What was
    made of a source that is withdrawn or no longer mapped is removed, whichever `sources` are asked for."""
    catalogue = Catalogue(catalog)
    changes = changes_of(catalog)
    ontology, refused = vocabulary_of(catalog, changes)
    out, done = layer_files(work), Mapped()
    done.failed.update({f"change/{i}": "cannot be laid" for i in refused})
    staged = work / LAYER / STATE
    await _forget(out, staged, set(layer_sources(catalog, changes)) - catalogue.withdrawn)
    for source in sources:
        if source in catalogue.withdrawn:
            continue
        try:
            licence = catalogue.source(source).licence
            mapping, faults = await mapping_of(store, catalog, source, changes, licence, work / LAYER, spill)
            done.failed.update({f"change/{i}": "cannot be laid" for i in faults})
        except Exception as exc:
            done.failed[source] = why(exc)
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
                done.failed[f"{source}/{table}"] = why(exc)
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
                done.failed[f"{source}/{step.piece}"] = why(error)
                failed.append(step.piece)
                steps.remove(step)
        try:
            if (
                rows := await _write(out, source, steps, failed, engine.work, staged / source / FILE_STATE, spill)
            ) is not None:
                done.written[source] = rows
        except Exception as exc:
            done.failed[source] = why(exc)
            if await out.exists(statement_path(source)):
                done.kept.add(source)
        held = await _held(out, source)
        done.kept.update(f"{source}/{table}" for table in failed if table in held)
    done.peak_memory_bytes = own_peak()
    return done


async def _update(engine: Engine, steps: Sequence[Step], log: Log) -> Counts:
    """One table at a time, so that the run holds one table's rows. The engine runs its own loop, in a thread."""
    return await asyncio.to_thread(engine.update, steps, None, log, one_at_a_time=True)
