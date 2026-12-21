"""`minetl-ingest` (S1.5): extract -> harmonise -> checks -> gate -> publish, one edition per run.

The Job is generic. What it runs comes from `catalog/minetl/publish.yaml` (`sources`, `harmonise`) and the catalogue
entries' `kind`; the connectors and harmonisers it dispatches to are two registries below, so a new source is a
catalogue entry plus a line in the config, and a new connector or harmoniser is one function added to a registry.
It reuses, and does not reimplement: `sources.extract.run_extract` and `connectors.access.run_access` (extraction),
`jobs.harmonise.run_harmonise`, `jobs.release.release_edition` (gate, manifest, cards, publish), `publish.edition`
(conditional commits, held branches, tags), and `services.ops` (lease, state sync) over `huggingface_hub`'s buckets.

Steps, each logged as one line without row data:

1. take the lease; restore the working root from `minetl-ops/home/` (CocoIndex state, source layer, run records)
2. extract each configured source (a failure degrades the run and keeps that source's last good data)
3. harmonise (its checks run inside it; a failing check keeps the last good files)
4. read the tables the earlier steps left, by convention (`tables_of`), and decide whether to hold
5. release: gate, manifest, cards, one conditional commit a repository, pointer last; nothing if nothing changed
6. save the working root, write the run record, release the lease
"""

from __future__ import annotations

import hashlib
import io
import json
import platform
import socket
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import nullcontext
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.parquet as pq
import yaml

from minetl.connectors import mdbtools
from minetl.connectors.access import AccessRunRecord, run_access
from minetl.connectors.staged import StagedFile, stage
from minetl.core.errors import ChangedShapeError, MinetlError, StoreConflictError, TransientError
from minetl.core.http import HttpClient
from minetl.core.ids import Kind, Urn, source_id_to_path
from minetl.core.objects import ObjectStore
from minetl.core.paths import staged_path
from minetl.core.status import Outcome, RunRecord, SourceState, SourceStatus
from minetl.jobs.facet_stage import FacetPlan, plan_facets
from minetl.jobs.harmonise import catalogue_digest, run_harmonise
from minetl.jobs.release import ReleaseOutcome, ReleaseRequest, TableInput, release_edition
from minetl.policy.gate import RedistributeGate
from minetl.publish.blobs import HubResults
from minetl.publish.config import PublishConfig
from minetl.publish.edition import EditionPublisher
from minetl.publish.ops import lease, restore_home, save_home
from minetl.publish.ports import Repository
from minetl.publish.results import materialise
from minetl.sources.catalogue import SourceEntry, load_entry, load_source_infos

JOB = Urn(kind=Kind.JOB, id="ingest")
SCHEMA_VERSION = "1"
SERVICE_FILE = "data.parquet"  # the one table of a source that has one
STATEMENTS_FILE = "statements.parquet"


@dataclass
class IngestContext:
    """Everything outside the Job, passed in once (ports and adapters; tests pass fakes)."""

    home: Path
    catalog: Path
    config: PublishConfig
    ops: ObjectStore
    repos: Mapping[str, Repository]
    http: HttpClient
    code_version: str
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    # Where pinned copies captured before minetl existed are read from, once, to be staged (`fetch.yaml`).
    evidence: ObjectStore | None = None
    evidence_root: str = "staged/"
    full_reprocess: bool = False
    # Rows per table for a local check. A sampled run touches neither the ops bucket nor the Hub, skips what cannot be
    # sampled (a downloaded file), and says so in its record; it can never produce an edition.
    limit: int | None = None
    # Posts to the datasets repository's status thread: (previous (thread, outcome), outcome, line) -> (thread, posted).
    announce: Callable[[tuple[int, str] | None, str, str], tuple[int, bool]] | None = None
    # The blob store, where on-demand request outputs wait for the next edition (`results` in publish.yaml).
    blobs: HubResults | None = None
    publish: bool = True  # False: a dry run, which touches neither the ops bucket nor the Hub
    owner: str = field(default_factory=lambda: f"{socket.gethostname()}-{int(time.time())}")


# ---------------------------------------------------------------------------------------------------------------
# registries: one function per connector kind and per harmoniser


Extractor = Callable[[IngestContext, list[SourceEntry]], list[SourceStatus]]
Harmoniser = Callable[[IngestContext, Sequence[str]], tuple[Outcome, str | None]]


def _registry(ctx: IngestContext, entries: list[SourceEntry]) -> list[SourceStatus]:
    """Sources a connector of the registry reads (arcgis, file formats of `connectors/file.py`)."""
    from minetl.connectors.arcgis import ArcgisOptions
    from minetl.connectors.arcgis_staged import acquire
    from minetl.sources.extract import run_extract

    # A source with pinned copies has them staged first, checked by hash (the access ladder's last rung, D83).
    for entry in entries:
        staged = ArcgisOptions.model_validate(entry.options).staged if entry.kind == "arcgis" else None
        if staged is not None and ctx.evidence is not None:
            acquire(staged.product, staged.pins, ctx.evidence, ctx.ops, origin_root=ctx.evidence_root)
    # A run of some sources never touches the others' files: `run_extract` keeps one CocoIndex state per source.
    record = run_extract(
        out_dir=ctx.home,
        catalog_dir=ctx.catalog,
        source_ids=[e.source_id for e in entries],
        http=ctx.http,
        staging=ctx.ops,
        now=ctx.now,
        limit=ctx.limit,
        full_reprocess=ctx.full_reprocess,
    )
    return list(record.statuses)


def pinned_sha256(options: Mapping[str, Any]) -> str:
    """The sha256 a `file` source's `options.pin` names."""
    pin = options.get("pin")
    if not isinstance(pin, dict) or "sha256" not in pin:
        raise ChangedShapeError("the source's options name no `pin.sha256`")
    return str(cast("dict[str, Any]", pin)["sha256"])


def obtain_staged(ctx: IngestContext, product: str, sha256: str) -> StagedFile:
    """The pinned input on local disk: a local copy, else `minetl-ops/staged/`. The hash is checked either way, so a
    wrong object can never stand in for the pin. (An owner places a new pin with `hf buckets cp`, D83 rung 4.)"""
    local = ctx.home / "work" / "pinned" / product / f"{sha256}.zip"
    path = staged_path(product, "file", sha256, ".zip")
    if not local.is_file():
        data = ctx.ops.get(path)
        if data is None:
            raise ChangedShapeError(f"the pinned copy {sha256} of {product} is not in {path}")
        local.parent.mkdir(parents=True, exist_ok=True)
        local.write_bytes(data)
    return stage(ctx.home, product, local, expect_sha256=sha256)


def _file(ctx: IngestContext, entries: list[SourceEntry]) -> list[SourceStatus]:
    """`file` sources: one decoder per `options.format` (`FILE_FORMATS`); the pinned copy is the ladder rung used."""
    statuses: list[SourceStatus] = []
    other = [
        e for e in entries if str(_raw(ctx.catalog, e.source_id).get("options", {}).get("format")) not in FILE_FORMATS
    ]
    if other:
        statuses += _registry(ctx, other)
    for entry in (e for e in entries if e not in other):
        if ctx.limit:
            statuses.append(
                SourceStatus(
                    source_id=entry.source_id,
                    connector_kind=entry.kind,
                    state=SourceState.SKIPPED,
                    detail="a downloaded file cannot be sampled",
                    attempted_at=ctx.now(),
                )
            )
            continue
        options = cast("dict[str, Any]", _raw(ctx.catalog, entry.source_id).get("options") or {})
        statuses += FILE_FORMATS[str(options["format"])](ctx, entry, options)
    return statuses


def _mdb(ctx: IngestContext, entry: SourceEntry, options: Mapping[str, Any]) -> list[SourceStatus]:
    started = ctx.now()

    def failed(exc: MinetlError) -> list[SourceStatus]:
        code = "transient" if isinstance(exc, TransientError) else "changed_shape"
        return [
            SourceStatus(
                source_id=entry.source_id,
                connector_kind=entry.kind,
                state=SourceState.FAILED,
                reason_code=code,
                detail=str(exc)[:300],
                attempted_at=started,
            )
        ]

    try:
        staged = obtain_staged(ctx, entry.source_id, pinned_sha256(options))
        rec: AccessRunRecord = run_access(ctx.home, entry.source_id, staged)
    except MinetlError as exc:
        return failed(exc)
    ok = rec.outcome is Outcome.OK
    return [
        SourceStatus(
            source_id=entry.source_id,
            connector_kind=entry.kind,
            state=(SourceState.OK if rec.exported_this_run else SourceState.UNCHANGED) if ok else SourceState.FAILED,
            reason_code=None if ok else "changed_shape",
            detail="" if ok else "an Access table did not export with the row count mdb-count states",
            attempted_at=started,
            rows=rec.total_rows,
            bytes=rec.input_bytes,
            seconds=rec.seconds,
            content_sha256=rec.input_sha256,
            changed=bool(rec.exported_this_run),
        )
    ]


FILE_FORMATS: dict[str, Callable[[IngestContext, SourceEntry, Mapping[str, Any]], list[SourceStatus]]] = {"mdb": _mdb}


def _raw(catalog: Path, source_id: str) -> dict[str, Any]:
    for path in sorted((catalog / "sources").glob("*.yaml")):
        data = cast("object", yaml.safe_load(path.read_text()))
        entry = cast("dict[str, Any]", data).get(source_id) if isinstance(data, dict) else None
        if isinstance(entry, dict):
            return cast("dict[str, Any]", entry)
    raise ChangedShapeError(f"no catalogue entry for {source_id}")


EXTRACTORS: dict[str, Extractor] = {"arcgis": _registry, "wfs": _registry, "file": _file}


def _minocc(ctx: IngestContext, source_ids: Sequence[str]) -> tuple[Outcome, str | None]:
    result = run_harmonise(out_dir=ctx.home, catalog_dir=ctx.catalog, now=ctx.now, full_reprocess=ctx.full_reprocess)
    return result.outcome, result.error or next((f.message for f in result.findings if f.level.value == "fail"), None)


# By the name a source's mapping declares (`harmoniser:` at the top of its mapping file); the function
# receives the ids of every configured source that declares it. A new harmoniser is one function added here.
def _features(ctx: IngestContext, source_ids: Sequence[str]) -> tuple[Outcome, str | None]:
    from minetl.jobs.features import run_features

    run_features(ctx.home, ctx.catalog, list(source_ids))
    return Outcome.OK, None


# In running order: the features link to the registry the register harmoniser builds.
HARMONISERS: dict[str, Harmoniser] = {"minocc": _minocc, "features": _features}


def harmoniser_of(catalog: Path, source_id: str) -> str | None:
    """The harmoniser a source's mapping declares (the entry's `mapping`, else a file named for the source)."""
    mapping = str(_raw(catalog, source_id).get("mapping") or source_id)
    path = catalog / "mappings" / (mapping if mapping.endswith(".yaml") else f"{mapping}.yaml")
    if not path.is_file():
        return None
    data = cast("object", yaml.safe_load(path.read_text()))
    name = cast("dict[str, Any]", data).get("harmoniser") if isinstance(data, dict) else None
    return str(name) if name else None


# ---------------------------------------------------------------------------------------------------------------
# the tables a run leaves


def _slug(name: str) -> str:
    return name.replace("_", "-")


def tables_of(
    home: Path, config: PublishConfig, infos: Mapping[str, Any], plan: FacetPlan | None = None
) -> list[TableInput]:
    """Every Parquet file the steps left, addressed by the layout convention and nothing else:

    `source/<id>/data.parquet`            -> `sources/<path>/source`            (one table)
    `source/<id>/<table>.parquet`         -> `sources/<path>/source/<table>`    (a database's tables)
    `harmonised/<id>/statements.parquet`  -> `sources/<path>/harmonised`
    `registry/<name>.parquet`, `ids/<name>.parquet` -> `registry/<name>`, built from every configured source
    `derived/<group>/<facet>/<table>.parquet` -> `derived/<group>/<facet>`, for each planned facet that wrote one
    """
    out: list[TableInput] = []
    ids = tuple(config.sources)

    def add(table: str, folder: str, file: Path, sources: tuple[str, ...]) -> None:
        urn = Urn.parse(f"urn:minetl:table:{table}")
        part = sum(1 for t in out if t.table == urn)
        out.append(
            TableInput(
                table=urn,
                path=f"{folder}/part-{part:05d}.parquet",
                data=file.read_bytes(),
                schema_version=SCHEMA_VERSION,
                source_ids=sources,
            )
        )

    for sid in ids:
        base = f"sources/{source_id_to_path(sid)}"
        files = sorted((home / "source" / sid).glob("*.parquet"))
        for f in files:
            if f.name == SERVICE_FILE:
                add(f"{base}/source", f"source/{sid}", f, (sid,))
            else:
                slug = _slug(f.stem)
                add(f"{base}/source/{slug}", f"source/{sid}/{slug}", f, (sid,))
        for f in sorted((home / "harmonised" / sid).glob("*.parquet")):
            if f.name == STATEMENTS_FILE:
                add(f"{base}/harmonised", f"harmonised/{sid}", f, (sid,))
            else:
                slug = _slug(f.stem)
                add(f"{base}/harmonised/{slug}", f"harmonised/{sid}/{slug}", f, (sid,))
    for folder in ("registry", "ids"):
        for f in sorted((home / folder).glob("*.parquet")):
            add(f"registry/{_slug(f.stem)}", f"registry/{_slug(f.stem)}", f, ids)
    if infos:
        sources = [infos[s] for s in sorted(ids) if s in infos]
        buf = io.BytesIO()
        pq.write_table(  # pyright: ignore[reportUnknownMemberType]
            pa.table(
                {
                    "source_id": [i.source_id for i in sources],
                    "title": [i.title for i in sources],
                    "publisher": [i.publisher for i in sources],
                    "licence": [i.licence for i in sources],
                    "licence_url": [i.licence_url for i in sources],
                    "attribution": [i.attribution for i in sources],
                }
            ),
            buf,
        )
        urn = Urn.parse("urn:minetl:table:registry/sources")
        out.append(
            TableInput(
                table=urn,
                path="registry/sources/part-00000.parquet",
                data=buf.getvalue(),
                schema_version=SCHEMA_VERSION,
                source_ids=ids,
            )
        )
    for fid, spec in (plan.specs if plan else {}).items():
        file = home / spec.output_path
        if file.is_file():
            name = f"{_slug(spec.group)}/{_slug(spec.id)}"
            add(f"derived/{name}", f"facets/{name}", file, plan.sources_of(fid, ids))  # pyright: ignore[reportOptionalMemberAccess]
    return out


def hold_reason(tables: Sequence[TableInput], current_rows: Mapping[str, int], max_drop: float) -> str | None:
    """A table that loses more than `max_drop` of its rows holds the edition (D97, D117)."""
    for t in tables:
        before = current_rows.get(str(t.table))
        after = pq.ParquetFile(io.BytesIO(t.data)).metadata.num_rows
        if before and after < before * (1 - max_drop):
            return f"{t.table}: {before:,} rows to {after:,} (more than {max_drop:.0%} fewer)"
    return None


# ---------------------------------------------------------------------------------------------------------------
# the run


def code_digest(root: Path) -> str:
    """The code bundle's identity: every file of `src/minetl`, the catalogue's publish config, `pyproject.toml` and
    `uv.lock`, by relative path and content, so two checkouts of the same code agree (the tarball's bytes do not)."""
    h = hashlib.sha256()
    files = [*sorted((root / "src" / "minetl").rglob("*.py")), root / "pyproject.toml", root / "uv.lock"]
    for f in files:
        if f.is_file():
            h.update(f"{f.relative_to(root)}\0".encode() + f.read_bytes())
    return f"sha256:{h.hexdigest()[:16]}"


def libraries() -> dict[str, str]:
    import cocoindex
    import pyarrow as pa

    return {
        "python": platform.python_version(),
        "pyarrow": pa.__version__,
        "cocoindex": getattr(cocoindex, "__version__", "unknown"),
        "mdbtools": _mdbtools_version(),
    }


def _mdbtools_version() -> str:
    try:
        return mdbtools.version()
    except MinetlError:
        return "not installed"


@dataclass(frozen=True)
class IngestResult:
    outcome: Outcome
    edition: str | None
    published: bool
    record: RunRecord
    release: ReleaseOutcome | None
    notes: tuple[str, ...]


def _outcome(statuses: Sequence[SourceStatus], harmonise_failed: bool, facet_failed: bool = False) -> Outcome:
    bad = [s for s in statuses if s.state in (SourceState.FAILED, SourceState.QUARANTINED)]
    if harmonise_failed or (bad and len(bad) * 2 > len(statuses)):
        return Outcome.FAILED
    return Outcome.DEGRADED if bad or facet_failed else Outcome.OK


def _facets(ctx: IngestContext, plan: FacetPlan, notes: list[str], log: Callable[[str], None]) -> bool:
    """Every planned facet over every site, on the shared runner; True when any did not end well."""
    from minetl.core.status import FacetState
    from minetl.facets.runner import Scope, run_facets

    record = run_facets(
        root=ctx.home,
        catalog_dir=ctx.catalog,
        facet_ids=set(plan.facet_ids),
        scope=Scope(),
        ai=None,
        now=ctx.now,
        full_reprocess=ctx.full_reprocess,
    )
    failed = False
    for s in record.statuses:
        log(f"facet {s.facet}: {s.state.value} rows={s.rows} seconds={s.seconds} {s.reason}".rstrip())
        if s.state in (FacetState.FAILED, FacetState.PENDING, FacetState.SKIPPED):
            failed = True
            notes.append(f"facet {s.facet} {s.state.value}: {s.reason}")
    return failed


def _results(ctx: IngestContext, notes: list[str], log: Callable[[str], None]) -> None:
    """Request outputs of the declared tables, newest row a site, to the tables' root paths before the facets run."""
    if not ctx.config.results or ctx.blobs is None or ctx.config.blobs is None:
        return
    for table in ctx.config.results.tables:
        got = materialise(ctx.blobs, ctx.config.blobs, root=ctx.home, table=f"urn:minetl:table:{table}")
        log(f"results {table}: requests={got.requests} sites={got.sites} rows={got.rows}")
        if got.requests:
            notes.append(f"results {table}: {got.sites} sites from {got.requests} requests")


def run_ingest(ctx: IngestContext, *, log: Callable[[str], None] = lambda _: None) -> IngestResult:
    started = ctx.now()
    stamp = started.strftime("%Y-%m-%dt%H%M%Sz")
    notes: list[str] = []
    sampled = ctx.limit is not None or not ctx.publish  # reads only: no lease, no saved state, no edition
    with nullcontext() if sampled else lease(ctx.ops, ctx.config.job, owner=ctx.owner, now=ctx.now):
        ctx.home.mkdir(parents=True, exist_ok=True)
        if not sampled:
            fetched = restore_home(ctx.ops, ctx.home)
            log(f"restored the working root: {fetched} files fetched, {_size(ctx.home):,} bytes")

        infos = load_source_infos(ctx.catalog)
        missing = [s for s in ctx.config.sources if s not in infos]
        if missing:
            raise ChangedShapeError(f"publish.yaml names sources the catalogue lacks: {missing}")
        plan = plan_facets(ctx.catalog, EXTRACTORS.keys(), ctx.home) if ctx.config.facets and not sampled else None
        for fid, why in plan.skipped.items() if plan else ():
            log(f"facet {fid}: not planned ({why})")
        wanted_ids = [*ctx.config.sources, *(plan.extra_sources(ctx.config.sources) if plan else ())]
        missing = [s for s in wanted_ids if s not in infos]
        if missing:
            raise ChangedShapeError(f"facets read sources the catalogue lacks: {missing}")
        by_kind: dict[str, list[SourceEntry]] = {}
        for sid in wanted_ids:
            entry = load_entry(ctx.catalog, sid)
            if entry.kind not in EXTRACTORS:
                raise ChangedShapeError(f"{sid}: no extractor for connector kind {entry.kind!r}")
            by_kind.setdefault(entry.kind, []).append(entry)
        statuses: list[SourceStatus] = []
        for kind, entries in by_kind.items():
            statuses += EXTRACTORS[kind](ctx, entries)
        for s in statuses:
            log(
                f"extract {s.source_id}: {s.state.value} rows={s.rows} bytes={s.bytes} seconds={s.seconds}"
                + (f" ({s.reason_code}: {s.detail})" if s.reason_code else "")
            )

        harmonise_failed = False
        groups: dict[str, list[str]] = {}
        for sid in ctx.config.sources:
            name = harmoniser_of(ctx.catalog, sid)
            if name is None:
                raise ChangedShapeError(f"{sid}: its mapping declares no `harmoniser:`")
            if name not in HARMONISERS:
                raise ChangedShapeError(f"{sid}: no harmoniser named {name!r}")
            groups.setdefault(name, []).append(sid)
        usable = {s.source_id for s in statuses if s.state in (SourceState.OK, SourceState.UNCHANGED)}
        for name in (n for n in HARMONISERS if n in groups):
            ids = groups[name]
            if sampled and not set(ids) <= usable:
                log(f"harmonise {name}: skipped (a source it needs was not sampled)")
                continue
            outcome, error = HARMONISERS[name](ctx, ids)
            log(f"harmonise {name}: {outcome.value}" + (f" ({error})" if error else ""))
            if outcome is Outcome.FAILED:
                harmonise_failed = True
                notes.append(f"harmonise {name} failed: {error}")

        facet_failed = False
        if plan and not harmonise_failed:
            _results(ctx, notes, log)
            facet_failed = _facets(ctx, plan, notes, log)
        outcome = _outcome(statuses, harmonise_failed, facet_failed)
        release: ReleaseOutcome | None = None
        if outcome is not Outcome.FAILED and not sampled:
            release, held_reason = _release(ctx, plan, infos, statuses, stamp, log)
            if held_reason:
                outcome = Outcome.HELD
                notes.append(f"held: {held_reason}")
        finished = ctx.now()
        record = RunRecord(
            job=JOB,
            started_at=started,
            finished_at=finished,
            outcome=outcome,
            edition=Urn.parse(f"urn:minetl:edition:{release.edition}") if release and release.published else None,
            sources={
                s.source_id: Outcome.OK if s.state in (SourceState.OK, SourceState.UNCHANGED) else Outcome.FAILED
                for s in statuses
            },
            statuses=tuple(statuses),
            sampled=ctx.limit,
        )
        runs = ctx.home / "runs"
        runs.mkdir(parents=True, exist_ok=True)
        (runs / f"ingest-{stamp}.json").write_text(record.model_dump_json(indent=2) + "\n")
        if not sampled:
            sent = save_home(ctx.ops, ctx.home)
            log(f"saved the working root: {sent} files sent")
            _announce(ctx, outcome, release, notes)
        log(f"saved working root; run {outcome.value}")
    published = bool(release and release.published and not release.published.held)
    return IngestResult(outcome, release.edition if release else None, published, record, release, tuple(notes))


ANNOUNCED = "state/announced.json"


def _announce(ctx: IngestContext, outcome: Outcome, release: ReleaseOutcome | None, notes: Sequence[str]) -> None:
    """Say so in the status thread when the outcome differs from the last one announced (a repeat is silence)."""
    if ctx.announce is None:
        return
    raw = ctx.ops.get(ANNOUNCED)
    previous = None
    if raw is not None:
        saved = json.loads(raw)
        previous = (int(saved["thread"]), str(saved["outcome"]))
    edition = f" Edition {release.edition}." if release and release.published else ""
    line = f"minetl-ingest {outcome.value}.{edition} " + "; ".join(notes)
    thread, _ = ctx.announce(previous, outcome.value, line.strip())
    ctx.ops.put(ANNOUNCED, json.dumps({"thread": thread, "outcome": outcome.value}).encode(), overwrite=True)


def _release(
    ctx: IngestContext,
    plan: FacetPlan | None,
    infos: Mapping[str, Any],
    statuses: Sequence[SourceStatus],
    stamp: str,
    log: Callable[[str], None],
) -> tuple[ReleaseOutcome, str | None]:
    config = ctx.config
    tables = tables_of(ctx.home, config, infos, plan)
    publisher = EditionPublisher(ctx.repos)
    state = publisher.state()
    current_rows: dict[str, int] = {}
    if state.current:
        for f in state.current.files:
            current_rows[str(f.table)] = current_rows.get(str(f.table), 0) + (f.rows or 0)
    held_reason = hold_reason(tables, current_rows, config.hold_row_drop)
    wanted = {s: infos[s] for s in (*config.sources, *(plan.extra_sources(config.sources) if plan else ()))}
    request = ReleaseRequest(
        tables=tables,
        sources=wanted,
        config=config,
        dataset_cards={d: (c.title, c.about) for d, c in config.cards.items()},
        catalogue_version=f"sha256:{catalogue_digest(ctx.catalog)[:16]}",
        ontology_version=_ontology_version(ctx.catalog),
        code_version=ctx.code_version,
        now=ctx.now(),
        libraries=libraries(),
        run=Urn(kind=Kind.RUN, id=stamp),
        source_status={
            s.source_id: "failed" for s in statuses if s.state in (SourceState.FAILED, SourceState.QUARANTINED)
        },
        held=held_reason is not None,
        held_reason=held_reason,
    )
    try:
        out = release_edition(publisher=publisher, gate=RedistributeGate(wanted), request=request)
    except StoreConflictError as exc:
        raise TransientError(f"the Hub moved during the publish; rerun ({exc})") from exc
    if out.unchanged:
        log(f"nothing changed since {state.current.edition if state.current else 'the start'}: nothing published")
    else:
        assert out.published is not None
        log(
            f"published {out.edition} ({'held' if out.published.held else 'current'}): "
            f"{len(out.published.manifest.files)} files, {out.published.manifest.rows:,} rows, "
            f"{len(out.published.changed)} repositories changed"
        )
    return out, held_reason


def _ontology_version(catalog: Path) -> str:
    h = hashlib.sha256()
    for f in sorted((catalog / "ontology").glob("*.yaml")):
        h.update(f.name.encode() + f.read_bytes())
    return f"sha256:{h.hexdigest()[:16]}"


def _size(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) if root.exists() else 0
