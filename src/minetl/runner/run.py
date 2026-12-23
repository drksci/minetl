"""`run`: three stages, each reading only what is already published in the store.

1. tables: a source's latest snapshot decoded into its table resources (`decode`).
2. base: each mapped source's tables expressed as statements (`statement`).
3. derived: every registering source's statements joined into sites (`site`), with the previous `site` and
   `site_alias` rows as its memory. The previous rows keep ids stable; they are recorded in the output's metadata
   for provenance and are not part of the input hash, so an unchanged run calls nothing. Ids or aliases changed
   by hand are an ordinary forced run (delete the stage's work folder and the published `site` files' reuse fails).

Each stage is an `Engine` of its own, so one stage's staging files are never another's to remove. A stage's input
hashes are read from the published files' metadata, never from a local record.
"""

from __future__ import annotations

import asyncio
import io
import json
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from minetl.contracts import facet_path, input_hash, table_resource, tables_prefix
from minetl.core.objects import ObjectStore
from minetl.engine.app import META_CONTENT, META_INPUT, META_PRODUCER, META_VERSION, Counts, Engine, Step
from minetl.engine.stamp import unstamp
from minetl.landing.connector import adapter_of
from minetl.landing.ports import Raw, Snapshot, UnitRecord
from minetl.producers.decode import DECODE, TABLES_KEY, decode_tables
from minetl.producers.site import SITE, register_source, site_rows
from minetl.producers.spec import Output
from minetl.producers.statement import STATEMENT, statement_rows
from minetl.runner.catalogue import Catalogue, SourcePlan
from minetl.runner.compact import Compacted, compact, published_path
from minetl.store.files import Files

META_FETCHED = "minetl.fetched_at"
META_SNAPSHOT = "minetl.snapshot"
META_PREVIOUS = "minetl.previous"  # content hashes of the earlier rows a producer read as memory
ALL = "all"
STAGES = ("tables", "base", "derived")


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
            for (producer, partition), why in s.counts.failed.items():
                return f"{producer} {partition}: {type(why).__name__}: {why}"
        return None

    @property
    def failed(self) -> dict[str, Exception]:
        """Partition -> why, for every step that failed."""
        return {partition: why for s in self.stages for (_, partition), why in s.counts.failed.items()}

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


async def _table(store: Files, path: str) -> pa.Table:
    local = store.local_path(path)
    return pq.read_table(local) if local else pq.read_table(io.BytesIO(await store.read(path)))


class StorePublished:
    """Reuse by lookup on published data: a file written by the same producer, version and input hash is the answer."""

    def __init__(self, store: Files) -> None:
        self._store = store

    async def lookup(self, step: Step, output: Output) -> bytes | None:
        path = published_path(output, step.partition)
        if not await self._store.exists(path):
            return None
        meta = await _meta(self._store, path)
        same = (
            meta.get(META_PRODUCER) == step.producer.id
            and meta.get(META_VERSION) == str(step.producer.version)
            and meta.get(META_INPUT) == step.input_hash
        )
        return await self._store.read(path) if same else None


class NoNetwork:
    """What a step that must not fetch is given in place of a client or a staging store."""

    def __getattr__(self, name: str) -> Any:
        raise RuntimeError(f"a producer tried to use the network ({name})")


async def _decode_step(plan: SourcePlan, snapshot: Snapshot, raw: Raw, staging: ObjectStore | None) -> Step:
    source = plan.entry.source_id
    units = snapshot.stored
    limit = snapshot.params.get("limit")
    none: Any = NoNetwork()
    # A layer read from pinned copies (D83) reads them again to decode; `staging` is local files, not the publisher.
    adapter = adapter_of(plan.entry.spec, none, staging or none, limit=int(limit) if limit else None)

    async def load() -> list[tuple[UnitRecord, bytes | Path]]:
        return [(u, await raw.body(source, u)) for u in units]

    def compute(bodies: list[tuple[UnitRecord, bytes | Path]]) -> Mapping[str, pa.Table]:
        return decode_tables(adapter.parse(bodies))

    return Step(
        producer=DECODE,
        partition=source,
        input_hash=input_hash(
            {u.unit_id: u.sha256 for u in units},
            {"entry": plan.entry.entry_sha256, "params": dict(snapshot.params)},
        ),
        load=load,
        compute=compute,
        source=source,
        licence=plan.licence,
        metadata={META_FETCHED: snapshot.fetched_at, META_SNAPSHOT: snapshot.snapshot_id},
    )


async def _decoded_rows(store: Files, step: Step) -> int | None:
    """The rows of a source's tables when everything this decode writes is already published, else None. A source
    that is unchanged is then not read again, also by a run that has lost the engine's state."""
    wrote = (step.producer.id, str(step.producer.version), step.input_hash)
    found: dict[str, tuple[dict[str, str], int]] = {}
    for path in await store.list(tables_prefix(step.partition)):
        if path.endswith(".parquet"):
            meta, rows = await _footer(store, path)
            if (meta.get(META_PRODUCER), meta.get(META_VERSION), meta.get(META_INPUT)) == wrote:
                found[path] = (meta, rows)
    if not found:
        return None
    names = next(iter(found.values()))[0].get(TABLES_KEY.decode(), "").split(",")
    paths = [published_path(Output(n, kind="table"), step.partition) for n in names if n]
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
        return {table_resource(p): await _table(store, p) for p in paths}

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
            {"crs": plan.entry.crs, "retrieved_at": retrieved.isoformat(), "licence": plan.licence},
        ),
        load=load,
        compute=compute,
        source=source,
        licence=plan.licence,
    )


async def _site_step(plans: Sequence[SourcePlan], store: Files) -> Step | None:
    statement = STATEMENT.output("statement")
    paths = {p.entry.source_id: published_path(statement, p.entry.source_id) for p in plans if p.mapping_file}
    paths = {s: p for s, p in paths.items() if await store.exists(p)}
    if not paths:
        return None
    by_source = {p.entry.source_id: p for p in plans}
    register = [register_source(by_source[s].entry, by_source[s].mapping) for s in paths]
    licences = {s: by_source[s].licence or "" for s in paths if by_source[s].licence}
    previous = {name: facet_path(name, SITE.output(name).version, ALL, 0) for name in ("site", "site_alias")}
    previous = {n: p for n, p in previous.items() if await store.exists(p)}
    hashes = {s: (await _meta(store, p))[META_CONTENT] for s, p in paths.items()}
    before = {n: (await _meta(store, p))[META_CONTENT] for n, p in previous.items()}

    async def load() -> tuple[list[pa.Table], dict[str, pa.Table]]:
        statements = [unstamp(await _table(store, p), statement, keep=("origin",)) for p in paths.values()]
        return statements, {n: unstamp(await _table(store, p), SITE.output(n)) for n, p in previous.items()}

    def compute(inputs: tuple[list[pa.Table], dict[str, pa.Table]]) -> Mapping[str, pa.Table]:
        statements, earlier = inputs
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
        input_hash=input_hash(
            hashes,
            {"register": [repr(r) for r in register], "licences": licences},
        ),
        load=load,
        compute=compute,
        metadata={META_PREVIOUS: json.dumps(before, sort_keys=True)},
    )


async def run(
    store: Files,
    raw: Raw,
    work: Path,
    catalog_dir: Path,
    sources: Sequence[str],
    *,
    stages: Sequence[str] = STAGES,
    pins: bool = False,
    staging: ObjectStore | None = None,
    log: Callable[[str], None] = lambda _: None,
) -> RunReport:
    """Bring the store up to date for `sources` from what is already landed. Runs nothing whose inputs are unchanged.
    `stages` limits the run (the source fill runs `tables` only); a failed step stops what depends on that source.
    A sample (`land --units`) is decoded only with `pins`, so a pin never stands in for a whole fetch."""
    catalogue = Catalogue(catalog_dir)
    plans = [catalogue.source(s) for s in sources]
    published = StorePublished(store)
    report = RunReport()

    async def stage(name: str, steps: Sequence[Step]) -> bool:
        engine = Engine(work / name, name)
        counts = await asyncio.to_thread(engine.update, steps, published)
        good = [s for s in steps if (s.producer.id, s.partition) not in counts.failed]
        files = [] if counts.error else await compact(engine.files, good, store)
        report.stages.append(StageReport(name, len(steps), counts, files))
        log(report.lines()[-1])
        return counts.error is None

    decode: list[Step] = []
    for plan in plans:
        snapshot = await raw.snapshot(plan.entry.source_id, complete=not pins)
        if snapshot is not None:
            step = await _decode_step(plan, snapshot, raw, staging)
            rows = await _decoded_rows(store, step)
            if rows is None:
                decode.append(step)
            else:
                report.table_rows += rows
    decoded = await stage("tables", decode)
    report.table_rows += sum(f.row_count for f in report.stages[-1].files)
    if not decoded or "base" not in stages:
        return report
    base = [s for s in [await _statement_step(p, catalogue, store) for p in plans] if s is not None]
    if not await stage("base", base) or "derived" not in stages or report.failed:
        return report
    site = await _site_step(plans, store)
    await stage("derived", [site] if site is not None else [])
    return report
