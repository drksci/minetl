"""The layer's steps over the stored tables of the mapped sources, and the files they write (design section 10).

After map come the steps across sources, `resolve_things`: match, the stated pairs and the pairs of each area, the
join, a bucket a source, the choice of each area and `check`. Each is a step of `engine/graph.py`, memoised on a key
that names the hashes of what it reads and the versions of the steps that made them, and each is awaited before the step
that reads it is mounted. What a step does runs in a process of its own (`areas.in_child`) and writes its files
whole, beside their place first; a step that fails leaves the last ones, and the run row names it.

An area is a country's two letters. Applied `change` rows (`catalog/unify/changes.parquet`) are laid over the
vocabulary and the mappings.

Map is a step for each stored table, run by the engine: its CocoIndex component is memoised on the step's input hash,
which names everything that the table's rows depend on, and `map_table` is given no more than that. So a second run
maps nothing, and a changed code row maps the tables that name its file.

`statement/<source>` is then written whole from the tables' staged rows. A table that fails keeps the rows the file has
of it; a table that left the mapping has none. The files are laid out as a store's, under `unify/` in the work folder:
they can be made again, and the store's `facets/statement` is still the rebuild's own facet (task 3.7).
"""

# (pyarrow ships partial types)
# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false, reportMissingTypeStubs=false

from __future__ import annotations

import asyncio
import io
import json
import shutil
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import asdict, astuple, dataclass, field
from functools import partial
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
from minetl.contracts.paths import ALL, facet_partition, facet_path, facet_prefix, table_resource, tables_prefix
from minetl.contracts.statement import Evidence
from minetl.contracts.states import Named, OutputKind, RunStatus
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
from minetl.unify import slices
from minetl.unify.areas import (
    StepError,
    assemble,
    bucket,
    check,
    choose_slice,
    count_slices,
    in_child,
    own_peak,
    swap,
    targets_of,
)
from minetl.unify.changes import Change, lay
from minetl.unify.changes import read as read_changes
from minetl.unify.link import NAME_NOISE
from minetl.unify.map import box_of, map_table
from minetl.unify.mapping import FILE, FIXED_TERM, MappingError, SourceMapping, TableMapping, load_mapping, parsed_query
from minetl.unify.matching import (
    Flag,
    Joined,
    Matched,
    conditions_of,
    extract,
    file_sha,
    flags_of,
    join_pairs,
    near_pairs,
    stated_pairs,
)
from minetl.unify.model import Enum, Kind, Ontology, Property, Term, load, named
from minetl.unify.names import LinkMethod
from minetl.unify.select import time_limited
from minetl.unify.settings import Settings
from minetl.unify.trial import Inputs, Table, completed, mapped
from minetl.unify.vocabulary import DEFINITIONS

Log = Callable[[str], None]
STATEMENT = Output(UnifyTable.STATEMENT, id=("id",), unhashed=("as_at",))
# its version is that of the mapping code: raise it when `map_table` or what it calls gives other rows
MAP = ProducerSpec(id="map", version=1, outputs=(STATEMENT,))
LAYER = "unify"  # the layer's folder in the work folder
STATE = "steps"  # beside the files, the engines' staging and state: a folder a source
CHANGES = "unify/changes.parquet"  # the `change` rows that are kept in the catalogue
STAGING = "staging"  # beside the files: what the steps after map hand on
THINGS_STATE = "state-things"  # CocoIndex's state of the steps after map
RUNS = "runs.jsonl"  # the run rows of the layer, one a line
MEMORY_LIMIT = "1GB"  # of DuckDB, for each step: 1.28 million statements then peaked at 2.3 GB (plan, row 2.8a)
THREADS = 2
SECONDS = 900  # after which a step's queries are interrupted: the largest table measured took 89 s
SLICE_THINGS = slices.SLICE_THINGS  # the things of an area chosen at once
_APP = "minetl_things"


class LayerStep(Named):
    """The steps of the layer, as the run row names them."""

    MAP = "map"
    MATCH = "match"  # what matching reads of a source's statements
    PAIRS = "pairs"  # the stated pairs, and those of each area
    JOIN = "join"
    BUCKET = "bucket"
    CHOOSE = "choose"
    CHECK = "check"


# the version of the code of each step after map: in its own key and in that of the steps that read what it made
VERSIONS: dict[LayerStep, int] = dict.fromkeys(LayerStep, 1)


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


def _why(error: BaseException) -> str:
    """In words that quote no data: a message of ours, else the error's class."""
    if isinstance(error, (MappingError, UnmappableError, StepError)):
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


def _changes(catalog: Path) -> tuple[Change, ...]:
    path = catalog / CHANGES
    return read_changes(path) if path.is_file() else ()


def _vocabulary(catalog: Path, rows: Sequence[Change]) -> tuple[Ontology, list[str]]:
    """The vocabulary with the applied rows over it, and the ids of those that could not be laid."""
    if not rows:
        return load(catalog / DEFINITIONS), []
    found = lay(catalog / DEFINITIONS, rows)
    return found.ontology, [refused.id for refused in found.refused]


async def _mapping(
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
        return load_mapping(catalog, source), []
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
    changes = _changes(catalog)
    ontology, refused = _vocabulary(catalog, changes)
    out, done = layer_files(work), Mapped()
    done.failed.update({f"change/{i}": "cannot be laid" for i in refused})
    staged = work / LAYER / STATE
    await _forget(out, staged, set(mapped_sources(catalog)) - catalogue.withdrawn)
    for source in sources:
        if source in catalogue.withdrawn:
            continue
        try:
            licence = catalogue.source(source).licence
            mapping, faults = await _mapping(store, catalog, source, changes, licence, work / LAYER, spill)
            done.failed.update({f"change/{i}": "cannot be laid" for i in faults})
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
    done.peak_memory_bytes = own_peak()
    return done


async def _update(engine: Engine, steps: Sequence[Step], log: Log) -> Counts:
    """One table at a time, so that the run holds one table's rows. The engine runs its own loop, in a thread."""
    return await asyncio.to_thread(engine.update, steps, None, log, one_at_a_time=True)


# --- the steps after map ------------------------------------------------------------------------------------------


@dataclass
class StepFigures:
    ran: int = 0  # how often its work was done in this run; 0: nothing it reads has changed
    peak_memory_bytes: int = 0  # of the largest of its processes


@dataclass
class Layered:
    """What the steps after map did."""

    steps: dict[str, StepFigures] = field(default_factory=lambda: {})
    failed: dict[str, str] = field(default_factory=lambda: {})  # `step` or `step/source or area` -> why

    def ran(self, step: LayerStep, peak: int = 0, count: int = 1) -> None:
        figures = self.steps.setdefault(step, StepFigures())
        figures.ran += count
        figures.peak_memory_bytes = max(figures.peak_memory_bytes, peak)


@dataclass
class _Run:
    """What the steps read beside their keys, which say all of it that their work hangs on."""

    catalog: Path
    out: Path  # the layer's folder
    spill: Path
    ontology: Ontology
    flags: dict[str, list[Flag]]
    conditions: dict[str, list[str]]
    confidence: Mapping[LinkMethod, float]
    key_spaces: dict[str, str]
    done: Layered

    @property
    def staging(self) -> Path:
        return self.out / STAGING

    def statements(self, source: str) -> Path:
        return self.out / statement_path(source)

    def facet(self, facet: str, partition: str = ALL) -> Path:
        return self.out / facet_path(facet, partition, 0)

    def config(self, *where: str) -> dict[str, Any]:
        return duckdb_config(self.spill.joinpath(*where))

    async def child(self, step: LayerStep, fn: Callable[..., Any], *args: Any) -> Any:
        result, peak = await asyncio.to_thread(in_child, fn, *args)
        self.done.ran(step, peak, 0)
        return result

    def meta(self, step: LayerStep, key: str) -> dict[str, str]:
        return {
            META_PRODUCER: f"unify_{step}",
            META_VERSION: str(VERSIONS[step]),
            META_INPUT: key,
            META_KIND: OutputKind.FACET,
        }


def _keep(path: Path, result: Any) -> None:
    """What a step made, beside its files, for a run in which it fails."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(f"{path.name}.part")
    part.write_text(json.dumps(result, sort_keys=True))
    part.replace(path)


def _last(path: Path) -> Any:
    return json.loads(path.read_text()) if path.is_file() else None


async def _match(run: _Run, source: str) -> dict[str, dict[str, str]]:
    folder = run.staging / LayerStep.MATCH / source
    new = folder.with_name(f"{source}.new")
    shutil.rmtree(new, ignore_errors=True)
    found = await run.child(
        LayerStep.MATCH,
        extract,
        [run.statements(source)],
        run.flags[source],
        {source: run.conditions[source]},
        new,
        run.config(LayerStep.MATCH),
        SECONDS,
    )
    new.mkdir(parents=True, exist_ok=True)
    swap(new, folder)
    _keep(folder.with_name(f"{source}.json"), found)
    run.done.ran(LayerStep.MATCH)
    return found


async def _stated(run: _Run, records: tuple[str, ...], references: tuple[str, ...]) -> str:
    folder = run.staging / LayerStep.PAIRS
    found = await run.child(
        LayerStep.PAIRS,
        stated_pairs,
        [run.staging / r for r in records],
        [run.staging / r for r in references],
        run.confidence,
        folder / "stated.parquet",
        run.config(LayerStep.PAIRS),
        SECONDS,
    )
    _keep(folder / "stated.json", found)
    run.done.ran(LayerStep.PAIRS)
    return found


async def _pairs(
    run: _Run, area: str, records: tuple[str, ...], names: tuple[str, ...], commodities: tuple[str, ...]
) -> str:
    folder = run.staging / LayerStep.PAIRS / "areas"
    found = await run.child(
        LayerStep.PAIRS,
        near_pairs,
        [run.staging / r for r in records],
        [run.staging / r for r in names],
        [run.staging / r for r in commodities],
        run.catalog,
        run.confidence,
        folder / f"{area}.parquet",
        run.config(LayerStep.PAIRS),
        SECONDS,
    )
    _keep(folder / f"{area}.json", found)
    run.done.ran(LayerStep.PAIRS)
    return found


async def _join(run: _Run, records: dict[str, dict[str, tuple[str, ...]]], pairs: tuple[str, ...]) -> dict[str, Any]:
    folder = run.staging / LayerStep.JOIN
    new = folder.with_name(f"{folder.name}.new")
    shutil.rmtree(new, ignore_errors=True)
    member, link = run.facet(UnifyTable.MEMBER), run.facet(UnifyTable.LINK)
    found: Joined = await run.child(
        LayerStep.JOIN,
        join_pairs,
        {a: {s: [run.staging / f for f in files] for s, files in of.items()} for a, of in records.items()},
        [run.staging / p for p in pairs],
        run.key_spaces,
        member,
        link,
        new,
        run.config(LayerStep.JOIN),
        SECONDS,
    )
    new.mkdir(parents=True, exist_ok=True)
    swap(new, folder)
    result = found._asdict()
    _keep(folder.with_name(f"{folder.name}.json"), result)
    run.done.ran(LayerStep.JOIN)
    return result


async def _bucket(run: _Run, source: str) -> dict[str, list[str]]:
    folder = run.staging / LayerStep.BUCKET / source
    found = await run.child(
        LayerStep.BUCKET,
        bucket,
        run.statements(source),
        run.staging / LayerStep.JOIN / f"{source}.parquet",
        folder,
        run.config(LayerStep.BUCKET),
        SECONDS,
    )
    result = {area: list(hashes) for area, hashes in found.items()}
    _keep(folder.with_name(f"{source}.json"), result)
    run.done.ran(LayerStep.BUCKET)
    return result


def _bucketed(run: _Run, sources: Sequence[str], area: str, name: str) -> list[Path]:
    return [run.staging / LayerStep.BUCKET / s / area / f"{name}.parquet" for s in sources]


async def _choose(run: _Run, area: str, key: str, sources: tuple[str, ...]) -> dict[str, list[Any]]:
    statements = _bucketed(run, sources, area, "statements")
    members = _bucketed(run, sources, area, "members")
    folder = run.staging / "slices" / area
    shutil.rmtree(folder, ignore_errors=True)
    config = run.config(LayerStep.CHOOSE)
    count = await run.child(LayerStep.CHOOSE, count_slices, members, SLICE_THINGS, config)
    kinds: set[str] = set()
    for number in range(count):  # one process at a time: the area's memory is one slice's
        kinds.update(
            await run.child(
                LayerStep.CHOOSE,
                choose_slice,
                statements,
                members,
                run.staging / "targets" / f"{area}.parquet",
                run.ontology,
                run.conditions,
                number,
                SLICE_THINGS,
                folder,
                config,
                SECONDS,
            )
        )
    out = {facet: run.facet(facet, area) for facet in (UnifyTable.CELL, *run.ontology.classes)}
    made = await run.child(
        LayerStep.CHOOSE,
        assemble,
        folder,
        count,
        run.ontology,
        sorted(kinds),
        UnifyTable.CELL,
        out,
        run.meta(LayerStep.CHOOSE, key),
        config,
        SECONDS,
    )
    shutil.rmtree(folder, ignore_errors=True)
    run.done.ran(LayerStep.CHOOSE)
    return {str(facet): list(file) for facet, file in made.items()}


async def _check(run: _Run, key: str, sources: tuple[str, ...], records: dict[str, tuple[str, ...]]) -> list[Any]:
    made = await run.child(
        LayerStep.CHECK,
        check,
        {s: run.statements(s) for s in sources},
        {s: [run.staging / f for f in files] for s, files in records.items()},
        run.facet(UnifyTable.MEMBER),
        run.facet(UnifyTable.LINK),
        run.facet(UnifyTable.CHECK),
        run.meta(LayerStep.CHECK, key),
        run.config(LayerStep.CHECK),
        SECONDS,
    )
    run.done.ran(LayerStep.CHECK)
    return list(made)


def _key(step: LayerStep, reads: Mapping[str, str], made_by: Sequence[LayerStep | int], **params: Any) -> str:
    """A step's key: the hashes of what it reads, its version, and those of the steps that made what it reads."""
    versions = [VERSIONS[s] if isinstance(s, LayerStep) else s for s in made_by]
    return input_hash(reads, {"version": VERSIONS[step], "made_by": versions, **params})


_UNREAD = frozenset({"title", "description", "aliases", "in_subset"})  # of a definition, what changes no value


def _read_of(definition: object) -> object:
    if isinstance(definition, dict):
        return {k: _read_of(v) for k, v in cast("dict[str, object]", definition).items() if k not in _UNREAD}
    if isinstance(definition, list):
        return [_read_of(v) for v in cast("list[object]", definition)]
    return definition


def properties_used(ontology: Ontology, kinds: Sequence[str]) -> dict[str, Any]:
    """Of the vocabulary, what the choice and the tables of `kinds` read: their properties, the lists and types of
    those, and nothing that only describes."""
    held = [(k, ontology.classes[k]) for k in kinds if k in ontology.classes]
    lists = {
        name
        for _, kind in held
        for said in kind.attributes.values()
        for name in (said.range or ontology.default_range, said.annotations.of)
        if name in ontology.enums
    }
    return {
        "classes": {
            name: [[p, _read_of(said.model_dump(mode="json", by_alias=True))] for p, said in kind.attributes.items()]
            for name, kind in held
        },
        "enums": {n: _read_of(ontology.enums[n].model_dump(mode="json", by_alias=True)) for n in sorted(lists)},
        "types": {n: ontology.types[n].typeof for n in sorted(ontology.types)},
    }


def _kinds_in(members: Sequence[Path], config: Mapping[str, Any]) -> list[str]:
    with duckdb.connect(config=dict(config)) as con:
        listed = ", ".join(_text(str(m)) for m in members)
        found = con.execute(f"SELECT DISTINCT split_part(id, ':', 3) FROM read_parquet([{listed}]) ORDER BY 1")
        return [str(kind) for (kind,) in found.fetchall()]


async def _step_of(
    run: _Run, name: str, last: Path, subpath: Sequence[str], key: str, work: Callable[[], Awaitable[Any]]
) -> Any:
    """What the step at `subpath` gives for `key`; where it fails, what it made last, and the failure by `name`."""
    try:
        return await graph.result(subpath, key, work)
    except Exception as exc:
        run.done.failed[name] = _why(exc)
        return _last(last)


async def _things(run: _Run, sources: tuple[str, ...], contents: dict[str, str]) -> None:
    matched: dict[str, dict[str, dict[str, str]]] = {}
    for source in sources:
        folder = run.staging / LayerStep.MATCH
        key = None
        if source in run.flags:
            key = _key(
                LayerStep.MATCH,
                {"statements": contents[source]},
                [MAP.version],
                flags=[list(flag) for flag in run.flags[source]],
                conditions=run.conditions[source],
            )
        name, last = f"{LayerStep.MATCH}/{source}", folder / f"{source}.json"
        found = (
            _last(last) if key is None else await _step_of(run, name, last, (name,), key, partial(_match, run, source))
        )
        if found is not None:
            matched[source] = found

    def files(area: str | None, what: str) -> tuple[dict[str, str], tuple[str, ...]]:
        """The hashes and the paths, from the staging folder, of the match files of an area, or of all."""
        hashes = {
            f"{LayerStep.MATCH}/{source}/{a}/{what}.parquet": of[a][what]
            for source, of in matched.items()
            for a in of
            if area is None or a == area
        }
        return hashes, tuple(hashes)

    areas = sorted({area for of in matched.values() for area in of})
    if not areas:
        return
    confidence = {str(m): v for m, v in run.confidence.items()}
    records, record_files = files(None, Matched.IDENTITY)
    references, reference_files = files(None, Matched.REFERENCES)
    folder = run.staging / LayerStep.PAIRS
    key = _key(LayerStep.PAIRS, records | references, [LayerStep.MATCH], confidence=confidence)
    stated = await _step_of(
        run,
        f"{LayerStep.PAIRS}/stated",
        folder / "stated.json",
        (LayerStep.PAIRS, "stated"),
        key,
        partial(_stated, run, record_files, reference_files),
    )
    pairs = {f"{LayerStep.PAIRS}/stated.parquet": stated}
    noise = file_sha(run.catalog / NAME_NOISE)
    for area in areas:
        read = [files(area, what) for what in (Matched.RECORDS, Matched.NAMES, Matched.COMMODITIES)]
        hashes = {name: sha for of, _ in read for name, sha in of.items()}
        key = _key(LayerStep.PAIRS, hashes, [LayerStep.MATCH], confidence=confidence, noise=noise)
        pairs[f"{LayerStep.PAIRS}/areas/{area}.parquet"] = await _step_of(
            run,
            f"{LayerStep.PAIRS}/{area}",
            folder / "areas" / f"{area}.json",
            (LayerStep.PAIRS, "area", area),
            key,
            partial(_pairs, run, area, *(paths for _, paths in read)),
        )
    if None in pairs.values():
        return  # the join is of all pairs or of none
    by_area = {
        area: {
            source: (f"{LayerStep.MATCH}/{source}/{area}/{Matched.IDENTITY}.parquet",)
            for source, of in matched.items()
            if area in of
        }
        for area in areas
    }
    key = _key(
        LayerStep.JOIN,
        records | pairs,
        [LayerStep.MATCH, LayerStep.PAIRS],
        key_spaces=list(run.key_spaces.items()),
    )
    last = run.staging / f"{LayerStep.JOIN}.json"
    joined = await _step_of(
        run, LayerStep.JOIN, last, (LayerStep.JOIN,), key, partial(_join, run, by_area, tuple(pairs))
    )
    if joined is None:
        return

    bucketed: dict[str, dict[str, list[str]]] = {}
    for source in sources:
        if source not in joined["sources"]:
            continue
        name, last = f"{LayerStep.BUCKET}/{source}", run.staging / LayerStep.BUCKET / f"{source}.json"
        key = _key(
            LayerStep.BUCKET,
            {"statements": contents[source], "members": joined["sources"][source]},
            [MAP.version, LayerStep.JOIN],
        )
        found = await _step_of(run, name, last, (name,), key, partial(_bucket, run, source))
        if found is not None:
            bucketed[source] = found

    chosen = sorted({area for of in bucketed.values() for area in of})
    outputs: dict[str, str] = {}
    for area in chosen:
        name = f"{LayerStep.CHOOSE}/{area}"
        here = tuple(s for s, of in bucketed.items() if area in of)
        try:
            targets = await run.child(
                LayerStep.CHOOSE,
                targets_of,
                _bucketed(run, here, area, "statements"),
                run.facet(UnifyTable.MEMBER),
                run.staging / "targets" / f"{area}.parquet",
                run.config(LayerStep.CHOOSE),
                SECONDS,
            )
            members = _bucketed(run, here, area, "members")
            used = properties_used(run.ontology, _kinds_in(members, run.config(LayerStep.CHOOSE)))
        except Exception as exc:
            run.done.failed[name] = _why(exc)
            continue
        reads = {
            f"{s}/{what}": sha
            for s in here
            for what, sha in zip(("statements", "members"), bucketed[s][area], strict=True)
        }
        key = _key(
            LayerStep.CHOOSE,
            reads | {"targets": targets},
            [MAP.version, LayerStep.BUCKET],
            used=used,
            conditions={s: run.conditions[s] for s in here},
        )
        last = run.staging / LayerStep.CHOOSE / f"{area}.json"
        made = await _step_of(run, name, last, (name,), key, partial(_choose, run, area, key, here))
        if made is None:
            continue
        _keep(last, made)
        outputs.update({f"{facet}/{area}": file[0] for facet, file in made.items()})

    key = _key(
        LayerStep.CHECK,
        records | {f"{s}/statements": contents[s] for s in matched} | outputs | {"link": joined["link"]},
        [LayerStep.JOIN, LayerStep.CHOOSE],
    )
    of_source = {
        source: tuple(f"{LayerStep.MATCH}/{source}/{a}/{Matched.IDENTITY}.parquet" for a in of)
        for source, of in matched.items()
    }
    await _step_of(
        run,
        LayerStep.CHECK,
        run.staging / f"{LayerStep.CHECK}.json",
        (LayerStep.CHECK,),
        key,
        partial(_check, run, key, tuple(matched), of_source),
    )
    if not run.done.failed:
        _clear(run, matched, chosen)


def _clear(run: _Run, matched: Mapping[str, Mapping[str, object]], areas: Sequence[str]) -> None:
    """Remove the files of sources and areas that are no longer."""
    for step in (LayerStep.MATCH, LayerStep.BUCKET):
        for path in (run.staging / step).glob("*"):
            if path.name.split(".")[0] not in matched:
                shutil.rmtree(path) if path.is_dir() else path.unlink()
    pair_areas = {area for of in matched.values() for area in of}
    for folder, held in (
        (run.staging / LayerStep.PAIRS / "areas", pair_areas),
        (run.staging / LayerStep.CHOOSE, areas),
    ):
        for path in folder.glob("*"):
            if path.name.split(".")[0] not in held:
                path.unlink()
    for facet in (UnifyTable.CELL, *run.ontology.classes):
        for path in (run.out / facet_prefix(facet)).glob("*"):
            if path.name not in areas:
                shutil.rmtree(path)


def _remove_all(out: Path, ontology: Ontology) -> None:
    """No source says anything: nothing of the steps after map stands."""
    for facet in (UnifyTable.LINK, UnifyTable.MEMBER, UnifyTable.CELL, UnifyTable.CHECK, *ontology.classes):
        shutil.rmtree(out / facet_prefix(facet), ignore_errors=True)
    shutil.rmtree(out / STAGING, ignore_errors=True)


async def resolve_things(store: Files, catalog: Path, work: Path, spill: Path, log: Log = lambda _: None) -> Layered:
    """The steps after map, over the `statement` file of every source that has one, is mapped and is not withdrawn. A
    source that the run did not map keeps its place."""
    catalogue = Catalogue(catalog)
    rows = _changes(catalog)
    ontology, _ = _vocabulary(catalog, rows)
    out, done = layer_files(work), Layered()
    folder = (work / LAYER).resolve()
    sources: list[str] = []
    contents: dict[str, str] = {}
    flags: dict[str, list[Flag]] = {}
    conditions: dict[str, list[str]] = {}
    for source in mapped_sources(catalog):
        if source in catalogue.withdrawn or not await out.exists(statement_path(source)):
            continue
        sources.append(source)
        contents[source] = (await _footer(out, statement_path(source)))[META_CONTENT]
        conditions[source] = conditions_of(catalogue, source)
        try:
            licence = catalogue.source(source).licence
            mapping, _ = await _mapping(store, catalog, source, rows, licence, folder, spill)
            flags[source] = flags_of(mapping)
        except Exception as exc:  # what matching read of it last stands
            done.failed[f"{LayerStep.MATCH}/{source}"] = _why(exc)
    if not sources:
        _remove_all(folder, ontology)
        return done
    run = _Run(
        catalog=catalog,
        out=folder,
        spill=spill.resolve(),
        ontology=ontology,
        flags=flags,
        conditions=conditions,
        confidence=Settings.load(catalog).confidence,
        key_spaces={space.name: space.source for space in catalogue.key_spaces},
        done=done,
    )
    await asyncio.to_thread(_run_app, run, tuple(sources), contents)
    for step, figures in done.steps.items():
        log(f"{step}: ran {figures.ran}, peak {figures.peak_memory_bytes / 1e9:.2f} GB")
    return done


def _run_app(run: _Run, sources: tuple[str, ...], contents: dict[str, str]) -> None:
    def finished() -> int:
        return max((p.stat().st_mtime_ns for p in run.out.rglob("*.parquet")), default=0)

    graph.run(run.out / THINGS_STATE, _APP, partial(_things, run, sources, contents), finished)


@dataclass(frozen=True)
class LayerRun:
    """The row of one run of the layer."""

    run: str
    started_at: str
    ended_at: str
    status: str  # `states.RunStatus`
    tables_mapped: int
    areas_chosen: int
    steps: Mapping[str, Mapping[str, int]]
    failed: Mapping[str, str]  # a table, source, area or step -> why


def run_row(work: Path, run: str, started_at: str, ended_at: str, maps: Mapped, things: Layered) -> LayerRun:
    """Write the run's row beside the layer's files."""
    steps = {
        str(LayerStep.MAP): {"ran": maps.tables, "peak_memory_bytes": maps.peak_memory_bytes},
        **{str(step): asdict(figures) for step, figures in things.steps.items()},
    }
    failed = maps.failed | things.failed
    status = RunStatus.FAILED if failed else RunStatus.OK
    if not failed and not any(figures["ran"] for figures in steps.values()):
        status = RunStatus.UNCHANGED
    chosen = things.steps.get(LayerStep.CHOOSE, StepFigures()).ran
    row = LayerRun(run, started_at, ended_at, status, maps.tables, chosen, steps, failed)
    path = work / LAYER / RUNS
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a") as f:
        f.write(json.dumps(asdict(row), sort_keys=True) + "\n")
    return row
