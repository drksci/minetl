"""`run`: three kinds of stage, each reading only what is already published in the store.

1. tables: a source's latest snapshot decoded into its table resources (`decode`).
2. base: each mapped source's tables expressed as statements (`statement`).
3. derived: every registering source's statements joined into sites (`site`), with the previous `site` and
   `site_alias` rows as its memory. It reads every published `statement` partition, whichever sources the run
   names, so a run over a few never gives a partial list. The previous rows are an input like any other, so sites or
   aliases changed by another hand are a changed input and the step runs. While the statements stay the same, the
   previous rows are the ones the published sites were built from, not those sites themselves, so an unchanged run
   calls nothing (`_previous`).
   After the sites come the producers declared in `runner.derived.REGISTRY`, in its order. One that builds nothing
   stops only those that read it; one that builds some partitions leaves them to read those.

Each stage is an `Engine` of its own, so one stage's staging files are never another's to remove. A stage's input
hashes are read from the published files' metadata, never from a local record.
"""

from __future__ import annotations

import asyncio
import contextlib
import io
import json
import os
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import (
    facet_partition,
    facet_path,
    facet_prefix,
    input_hash,
    table_resource,
    tables_prefix,
)
from minetl.contracts.metadata import (
    META_BASE,
    META_COLUMNS,
    META_CONTENT,
    META_FETCHED,
    META_INPUT,
    META_PREVIOUS,
    META_PRODUCER,
    META_SNAPSHOT,
    META_SOURCES,
    META_TABLES,
    META_VERSION,
)
from minetl.contracts.paths import ALL
from minetl.contracts.records import RunRow
from minetl.contracts.states import BuildStage, OutputKind, Part
from minetl.core.errors import ChangedShapeError
from minetl.engine.app import Counts, Engine, Step
from minetl.engine.stamp import unstamp
from minetl.landing.collection import collection_of
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.ports import DamagedStoreError, Raw, Snapshot, UnitRecord
from minetl.landing.quarantine import quarantined_count
from minetl.producers.decode import DECODE, decode_tables, identified
from minetl.producers.site import SITE, register_source, site_rows
from minetl.producers.spec import Output
from minetl.producers.statement import STATEMENT, statement_rows
from minetl.runner import derived
from minetl.runner import report_files as _report_files  # noqa: F401  # pyright: ignore[reportUnusedImport]  registers the kind
from minetl.runner.catalogue import Catalogue, SourcePlan, is_on_demand
from minetl.runner.compact import Compacted, compact, published_path
from minetl.runner.derived.reader import Offer, Reader, Registered
from minetl.runner.holds import columns
from minetl.runner.runlog import history, store_root
from minetl.store.files import Files
from minetl.store.tables import as_read, part_paths

STAGES = tuple(BuildStage)
# What `site` holds for each statement it joins: 4.20 GB at 2,484,972 statements (measured on the real store)
BYTES_A_STATEMENT = 1700


class SiteMemoryError(MemoryError):
    """The statements are more than this machine can join into sites; error class `resource`."""


def _memory_limit() -> int:
    """Half of this machine's memory."""
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2


@dataclass
class StageReport:
    name: str
    steps: int
    counts: Counts
    files: list[Compacted]


@dataclass
class RunReport:
    stages: list[StageReport] = field(default_factory=lambda: [])
    table_rows: int = 0  # rows of the sources' tables, whether decoded now or already published
    lost: list[str] = field(default_factory=lambda: [])  # files of collections not decoded: their bodies are damaged

    @property
    def calls(self) -> int:
        return sum(s.counts.total_calls for s in self.stages)

    @property
    def written(self) -> int:
        return sum(1 for s in self.stages for f in s.files if f.is_written)

    @property
    def failure(self) -> Exception | None:
        """The first failure of the run: the engine's own, or a step's."""
        for s in self.stages:
            if s.counts.error:
                return s.counts.error
            if s.counts.failed:
                return next(iter(s.counts.failed.values()))
        return None

    @property
    def error(self) -> str | None:
        for s in self.stages:
            if s.counts.error:
                return f"{type(s.counts.error).__name__}: {s.counts.error}"
            for (producer, partition, _), why in s.counts.failed.items():
                return f"{producer} {partition}: {type(why).__name__}: {why}"
        return None

    @property
    def failed(self) -> dict[str, Exception]:
        """What failed -> why: the source for its decode and statements, else the producer, partition and part."""
        by_source = (DECODE.id, STATEMENT.id)
        return {
            partition if producer in by_source else f"{producer} {partition}" + (f" part {part}" if part else ""): why
            for s in self.stages
            for (producer, partition, part), why in s.counts.failed.items()
        }

    def lines(self) -> list[str]:
        out: list[str] = []
        for s in self.stages:
            rows = sum(f.row_count for f in s.files)
            written = sum(1 for f in s.files if f.is_written)
            out.append(
                f"{s.name}: steps={s.steps} calls={s.counts.total_calls} reused={sum(s.counts.reused.values())} "
                f"files={len(s.files)} written={written} rows={rows}"
                + (f" error={type(s.counts.error).__name__}" if s.counts.error else "")
            )
        return out


async def _footer(store: Files, path: str) -> tuple[dict[str, str], int]:
    """A published file's key-value metadata and row count. Local stores read the footer only."""
    local = store.local_path(path)
    footer = pq.read_metadata(local or io.BytesIO(await store.read(path)))
    return {k.decode(): v.decode() for k, v in (footer.metadata or {}).items() if k != b"ARROW:schema"}, footer.num_rows


async def _meta(store: Files, path: str) -> dict[str, str]:
    return (await _footer(store, path))[0]


async def _table(store: Files, path: str, columns: Sequence[str] | None = None) -> pa.Table:
    local = store.local_path(path)
    return pq.read_table(
        local or io.BytesIO(await store.read(path)), columns=None if columns is None else list(columns)
    )


class StorePublished:
    """Reuse by lookup on published data: a file written by the same producer, version and input hash is the answer."""

    def __init__(self, store: Files) -> None:
        self._store = store

    async def lookup(self, step: Step, output: Output) -> bytes | None:
        path = published_path(output, step.partition, step.part)
        if not await self._store.exists(path):
            return None
        meta = await _meta(self._store, path)
        same = (
            meta.get(META_PRODUCER) == step.producer.id
            and meta.get(META_VERSION) == str(step.producer.version)
            and meta.get(META_INPUT) == step.input_hash
        )
        return await self._store.read(path) if same else None


class StoreReader:
    """`derived.reader.Reader` over the store. Nothing of a source that is withdrawn is read."""

    def __init__(self, store: Files, catalogue: Catalogue, raw: Raw | None = None) -> None:
        self.catalogue = catalogue
        self._store = store
        self._raw = raw

    async def facet(self, name: str) -> Mapping[str, Sequence[str]]:
        out: dict[str, list[str]] = {}
        for path in sorted(await self._store.list(facet_prefix(name))):
            if path.endswith(".parquet") and facet_partition(path) not in self.catalogue.withdrawn:
                out.setdefault(facet_partition(path), []).append(path)
        return out

    async def tables(self, source: str, table: str) -> Sequence[str]:
        return [] if source in self.catalogue.withdrawn else await part_paths(self._store, source, table)

    async def content(self, path: str) -> str:
        return (await _meta(self._store, path))[META_CONTENT]

    async def table(self, path: str, columns: Sequence[str] | None = None) -> pa.Table:
        return await _table(self._store, path, columns)

    async def held(self, source: str) -> Sequence[UnitRecord]:
        if self._raw is None:
            raise ValueError("this reader was given no `Raw` to read snapshots from")
        return [u for snapshot in await self._raw.chain(source) for u in snapshot.stored]

    async def offered(self, source: str) -> Iterable[Offer]:
        none: Any = NoNetwork()
        collection = collection_of(self.catalogue.source(source).entry.spec, none, none, self._store)
        if collection is None:
            return ()
        return (Offer(unit_id, urls, marker) for unit_id, urls, marker in await collection.offered())

    async def history(self) -> Sequence[RunRow]:
        return history(store_root(self._store))


class NoNetwork:
    """What a step that must not fetch is given in place of a client or a staging store."""

    def __getattr__(self, name: str) -> Any:
        raise RuntimeError(f"a producer tried to use the network ({name})")


async def _decode_step(
    plan: SourcePlan,
    snapshot: Snapshot,
    raw: Raw,
    part: int | None = None,
    lost: Collection[str] = (),
) -> Step:
    """`part` is the place of a delta snapshot in its chain, which is the table part it writes; None for a snapshot
    that is the whole listing. The files whose bodies are `lost` are left out."""
    source = plan.entry.source_id
    units = [u for u in snapshot.stored if u.sha256 not in lost]
    limit = snapshot.params.get("limit")
    none: Any = NoNetwork()
    collection = collection_of(plan.entry.spec, none, none) if part is not None else None
    adapter = collection or adapter_of(
        plan.entry.spec,
        none,
        none,
        limit=int(limit) if limit else None,
        row_schema=plan.entry.row_schema,
    )
    params: dict[str, Any] = {"entry": plan.entry.entry_sha256, "params": dict(snapshot.params)}
    if collection is not None:
        params |= {"part": part, "parse": collection.parse_version}
    elif isinstance(adapter, ConnectorAdapter) and adapter.may_say_late:
        with contextlib.suppress(DamagedStoreError):  # for the decode to report
            if said := adapter.said([(u, await raw.body(source, u)) for u in units]):
                params["described"] = said  # the tables were decoded without these words: decoded once more

    async def load() -> list[tuple[UnitRecord, bytes | Path]]:
        return [(u, await raw.body(source, u)) for u in units]

    def compute(bodies: list[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        if collection is None and not any(u.part == Part.ROWS for u in units):
            raise ChangedShapeError(f"{source}: no readable body to decode")
        tables = adapter.parse(bodies)
        return identified(decode_tables(tables), adapter.about(tables, bodies))

    return Step(
        producer=DECODE,
        partition=source,
        input_hash=input_hash({u.unit_id: u.sha256 for u in units}, params),
        load=load,
        compute=compute,
        source=source,
        licence=plan.licence,
        metadata={META_FETCHED: snapshot.fetched_at, META_SNAPSHOT: snapshot.snapshot_id},
        part=part or 0,
    )


async def _table_files(store: Files, source: str) -> Mapping[str, list[str]]:
    """A source's table files by file name, which names the part."""
    out: dict[str, list[str]] = {}
    for path in await store.list(tables_prefix(source)):
        if path.endswith(".parquet"):
            out.setdefault(path.rsplit("/", 1)[1], []).append(path)
    return out


async def _decoded_rows(store: Files, step: Step, files: Mapping[str, Sequence[str]]) -> int | None:
    """The rows of a source's tables when everything this decode writes is already published, else None. A source
    that is unchanged is then not read again, also by a run that has lost the engine's state. Only the footers of the
    step's own part are read."""
    name = published_path(Output("any", kind=OutputKind.TABLE), step.partition, step.part).rsplit("/", 1)[1]
    wrote = (step.producer.id, str(step.producer.version), step.input_hash)
    found: dict[str, tuple[dict[str, str], int]] = {}
    for path in files.get(name, ()):
        meta, rows = await _footer(store, path)
        if (meta.get(META_PRODUCER), meta.get(META_VERSION), meta.get(META_INPUT)) == wrote:
            found[path] = (meta, rows)
    if not found:
        return None
    names = next(iter(found.values()))[0].get(META_TABLES, "").split(",")
    paths = [published_path(Output(n, kind=OutputKind.TABLE), step.partition, step.part) for n in names if n]
    if not paths or any(p not in found for p in paths):
        return None
    return sum(found[p][1] for p in paths)


async def _statement_step(plan: SourcePlan, catalogue: Catalogue, store: Files) -> Step | None:
    source = plan.entry.source_id
    paths = [p for p in await store.list(tables_prefix(source)) if p.endswith(".parquet")]
    if plan.mapping_file is None or not paths:
        return None
    metas = {p: await _meta(store, p) for p in paths}
    retrieved = min(datetime.fromisoformat(m[META_FETCHED]) for m in metas.values())

    async def load() -> dict[str, pa.Table]:
        return {table_resource(p): as_read(await _table(store, p)) for p in paths}

    def compute(tables: dict[str, pa.Table]) -> Mapping[str, pa.Table]:
        return statement_rows(tables, plan.entry, plan.mapping, retrieved_at=retrieved, vocabs=catalogue.vocabs)

    return Step(
        producer=STATEMENT,
        partition=source,
        input_hash=input_hash(
            {
                **{f"table:{table_resource(p)}": m[META_CONTENT] for p, m in metas.items()},
                "mapping": plan.mapping_sha256,
                "catalogue": catalogue.shared_sha256,
            },
            {
                "crs": plan.entry.crs,
                "retrieved_at": retrieved.isoformat(),
                "licence": plan.licence,
                "records": "columns",
            },
        ),
        load=load,
        compute=compute,
        source=source,
        licence=plan.licence,
        metadata={META_COLUMNS: json.dumps(await columns(store, plan), sort_keys=True)},
    )


async def _previous(store: Files, base: str) -> dict[str, str]:
    """The earlier `site` and `site_alias` rows this build remembers, as facet -> content hash.

    When the published sites were built by this producer from these statements (`base`), they are the rows that build
    read: the answer is then the same as before and nothing runs. Otherwise they are the published rows. A run stopped
    between writing `site` and `site_alias` left the older aliases, which are the ones that build read.
    """
    metas: dict[str, dict[str, str]] = {}
    for name in ("site", "site_alias"):
        path = published_path(SITE.output(name), ALL)
        if await store.exists(path):
            metas[name] = await _meta(store, path)
    published = {name: meta[META_CONTENT] for name, meta in metas.items()}

    def is_ours(name: str) -> bool:
        meta = metas.get(name, {})
        wrote = (meta.get(META_PRODUCER), meta.get(META_VERSION), meta.get(META_BASE))
        return wrote == (SITE.id, str(SITE.version), base)

    if is_ours("site"):
        read = cast("dict[str, str]", json.loads(metas["site"][META_PREVIOUS]))
        if is_ours("site_alias") or published.get("site_alias") == read.get("site_alias"):
            return read
    return published


async def _site_step(catalogue: Catalogue, store: Files) -> Step | None:
    """The sites of every stored statement. When all of those are of withdrawn sources there is no site, which is a
    table with no row: the last good one would still hold theirs."""
    statement = STATEMENT.output("statement")
    found = {
        facet_partition(p): p for p in sorted(await store.list(facet_prefix(statement.name))) if p.endswith(".parquet")
    }
    found = {s: p for s, p in found.items() if not is_on_demand(catalogue.raw_entry(s))}
    if not found:
        return None
    paths = {s: p for s, p in found.items() if s not in catalogue.withdrawn}
    footers = {s: await _footer(store, p) for s, p in paths.items()}
    statements_count = sum(rows for _, rows in footers.values())
    need, limit = statements_count * BYTES_A_STATEMENT, _memory_limit()
    if need > limit:  # said before anything is loaded, so the last good facets stay
        raise SiteMemoryError(
            f"joining {statements_count:,} statements into sites needs about {need / 1e6:,.1f} MB of memory "
            f"and this machine allows {limit / 1e6:,.1f} MB (half of what it has)"
        )
    plans = {s: catalogue.source(s) for s in paths}
    register = [register_source(p.entry, p.mapping) for p in plans.values()]
    licences = {s: p.licence for s, p in plans.items()}
    inputs = {s: meta[META_CONTENT] for s, (meta, _) in footers.items()}
    params = {"register": [repr(r) for r in register], "licences": licences}
    base = input_hash(inputs, params)
    before = await _previous(store, base)

    async def load() -> tuple[list[pa.Table], dict[str, pa.Table]]:
        read = [await _table(store, p) for p in paths.values()]
        read = read or [(await _table(store, min(found.values()))).slice(0, 0)]  # for its columns
        statements = [unstamp(table, statement, keep=("origin",)) for table in read]
        earlier: dict[str, pa.Table] = {}
        for name, content in before.items():
            path = published_path(SITE.output(name), ALL)
            if (await _meta(store, path))[META_CONTENT] != content:
                raise ValueError(f"the earlier {name} rows this build read are no longer in the store: put them back")
            earlier[name] = unstamp(await _table(store, path), SITE.output(name))
        return statements, earlier

    def compute(read: tuple[list[pa.Table], dict[str, pa.Table]]) -> Mapping[str, pa.Table]:
        statements, earlier = read
        return site_rows(
            statements,
            register,
            previous_sites=earlier.get("site"),
            previous_aliases=earlier.get("site_alias"),
            licences=licences,
        )

    return Step(
        producer=SITE,
        partition=ALL,
        input_hash=input_hash({**inputs, **{f"previous:{n}": h for n, h in before.items()}}, params),
        load=load,
        compute=compute,
        metadata={
            META_BASE: base,
            META_PREVIOUS: json.dumps(before, sort_keys=True),
            META_SOURCES: json.dumps(inputs, sort_keys=True),
        },
    )


async def run(
    store: Files,
    raw: Raw,
    work: Path,
    catalog_dir: Path,
    sources: Sequence[str],
    *,
    stages: Sequence[str] = STAGES,
    log: Callable[[str], None] = lambda _: None,
) -> RunReport:
    """Bring the store up to date for `sources` from what is already landed. Runs nothing whose inputs are unchanged.
    `stages` limits the run (the source fill runs `tables` only). A failed statement step stops the sites, which are
    always built from every published statement.
    A sample (`land --units`) is never decoded: it does not stand in for a whole fetch."""
    catalogue = Catalogue(catalog_dir)
    plans = [catalogue.source(s) for s in sources]
    published = StorePublished(store)
    report = RunReport()
    whole = set[str]()  # sources decoded from a whole listing with nothing set aside: a table they lack has left

    async def stage(
        name: str, steps: Sequence[Step], folder: Path | None = None, *, one_at_a_time: bool = False
    ) -> Counts:
        counts, files = Counts(), list[Compacted]()
        if steps:  # no engine to start for nothing
            engine = Engine(folder or work / name, name)
            counts = await asyncio.to_thread(engine.update, steps, published, log, one_at_a_time=one_at_a_time)
            good = [s for s in steps if (s.producer.id, s.partition, s.part) not in counts.failed]
            files = [] if counts.error else await compact(engine.files, good, store, whole)
        report.stages.append(StageReport(name, len(steps), counts, files))
        log(report.lines()[-1])
        return counts

    async def site_steps(_: Reader) -> Sequence[Step]:
        step = await _site_step(catalogue, store)
        return [] if step is None else [step]

    async def derive() -> None:
        """The sites, then the declared producers. Whatever reads one that built nothing is left as it is."""
        reader = StoreReader(store, catalogue, raw)
        seen, failed = {STATEMENT.id}, set[str]()
        for entry in (Registered(SITE, (STATEMENT.id,), site_steps), *derived.REGISTRY):
            producer = entry.spec.id
            if unknown := set(entry.after) - seen:
                raise ValueError(f"{producer} is declared before what it reads: {', '.join(sorted(unknown))}")
            seen.add(producer)
            if why := failed.intersection(entry.after):
                failed.add(producer)
                log(f"{producer}: not built, {', '.join(sorted(why))} failed")
                continue
            try:
                steps = await entry.steps(reader)
            except Exception as exc:  # its own failure, as a step's is: the others are still built
                report.stages.append(StageReport(producer, 0, Counts(failed={(producer, ALL, 0): exc}), []))
                log(f"{producer}: {type(exc).__name__}")
                failed.add(producer)
                continue
            if not steps and producer != SITE.id:  # a declared producer with nothing to build has no stage
                for path in [facet_path(o.name, ALL, 0) for o in entry.spec.outputs] if catalogue.withdrawn else ():
                    if await store.exists(path):  # what it was made from may be withdrawn: it cannot stay as it was
                        await store.delete(path)
                continue
            # a folder a producer, all under `derived`, which a run may trim
            counts = await stage(producer, steps, work / BuildStage.DERIVED / producer, one_at_a_time=True)
            # some partitions failing leaves the rest, and their own last good files, for the readers to build from
            if counts.error or (steps and len(counts.failed) == len(steps)):
                failed.add(producer)

    async def decode_delta(plan: SourcePlan, snapshot: Snapshot, part: int, files: Mapping[str, list[str]]) -> bool:
        """Decode one delta of a collection, without the files whose bodies are lost: the others keep their rows.
        A body is found damaged when it is read, so the delta is then tried again. Whether the engine worked."""
        lost: set[str] = set()
        while True:
            step = await _decode_step(plan, snapshot, raw, part, lost)
            if (rows := await _decoded_rows(store, step, files)) is not None:
                report.table_rows += rows
                return True
            known = {u.sha256 for u in snapshot.stored} & await raw.lost(plan.entry.source_id)
            if known > lost:
                lost = known
                continue
            counts = await stage(BuildStage.TABLES, [step])
            known = {u.sha256 for u in snapshot.stored} & await raw.lost(plan.entry.source_id)
            if known > lost and any(isinstance(e, DamagedStoreError) for e in counts.failed.values()):
                report.stages.pop()
                lost = known
                continue
            report.table_rows += sum(f.row_count for f in report.stages[-1].files)
            return counts.error is None

    decode: list[Step] = []  # whole listings, decoded side by side
    deltas: list[tuple[SourcePlan, Snapshot, int, Mapping[str, list[str]]]] = []  # one at a time: each loads a batch
    for plan in plans if BuildStage.TABLES in stages else ():
        chain = await raw.chain(plan.entry.source_id)
        files = await _table_files(store, plan.entry.source_id)
        if chain and chain[-1].is_delta:
            await raw.look_again(plan.entry.source_id)
            seen: set[tuple[str, str, str | None]] = set()
            for part, snapshot in enumerate(chain):  # a file fetched again and unchanged has its rows already
                places = {(u.unit_id, u.sha256, u.pack): u for u in snapshot.units}
                if new := tuple(u for place, u in places.items() if place not in seen):
                    deltas.append((plan, replace(snapshot, units=new), part, files))
                seen |= places.keys()
            continue
        for snapshot in chain:
            if not quarantined_count(snapshot):
                whole.add(plan.entry.source_id)
            step = await _decode_step(plan, snapshot, raw)
            rows = await _decoded_rows(store, step, files)
            if rows is None:
                decode.append(step)
            else:
                report.table_rows += rows
    decoded = True
    if BuildStage.TABLES in stages:
        decoded = (await stage(BuildStage.TABLES, decode)).error is None
        report.table_rows += sum(f.row_count for f in report.stages[-1].files)
        for delta in deltas:
            decoded = await decode_delta(*delta) and decoded
        for source in dict.fromkeys(plan.entry.source_id for plan, *_ in deltas):
            if lost := await raw.lost(source):
                report.lost += sorted(i for i, u in (await raw.units(source)).items() if u.sha256 in lost)
    if not decoded:
        return report
    if BuildStage.BASE in stages:
        base = [s for s in [await _statement_step(p, catalogue, store) for p in plans] if s is not None]
        if (await stage(BuildStage.BASE, base)).error or report.failed:
            return report
    if BuildStage.DERIVED in stages:
        await derive()
    return report
