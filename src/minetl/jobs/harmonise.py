"""The harmonise job: every configured source through its mapping, then the registry (HARMONISE.md, D163).

Reads `source/<id>/` of each source under a local root and writes, as one atomic set:

    harmonised/<source_id>/statements.parquet   every value a source states about a site, with provenance and confidence
    harmonised/<source_id>/features.parquet     every feature row (workings, places), as the mapping reads it
    harmonised/<source_id>/links.parquet        every link a feature states or a rule finds, resolved
    harmonised/<source_id>/coverage.json        what each table and column became, and what was left unplaced
    registry/sites.parquet                      one record per site, the outranking value per attribute
    registry/site_members.parquet               which records are one site, and the basis of every join
    registry/conflicts.parquet                  every attribute on which statements disagree, all values kept
    ids/aliases.parquet                         other names of a site; retired ids and what replaced them

Nothing here names a source: which sources run is the caller's list, what a source's rows mean is its mapping, and how
its records find one another is its catalogue entry (`priority`, `identity.match`) and its mapping's keys.

One memoised CocoIndex component, `/harmonise`, owns the whole set: the checks run inside it, so a failing check
declares nothing and CocoIndex keeps the last good files together (PP0 test 1). The heavy per-source step is cached on
disk by its input digests, so a changed source does not re-harmonise the others.

The retrieval time of a source's values is not in the data files (S1.2a); it is read from the run record of the run that
fetched exactly these bytes.
"""

from __future__ import annotations

import gc
import hashlib
import json
import time
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import cocoindex as coco
import pyarrow as pa
import yaml
from cocoindex.connectors import localfs

from minetl.checks.harmonise import HarmoniseInputs, run_harmonise_checks
from minetl.core.arrow import distinct_strings, parquet_bytes, parquet_metadata, read_parquet
from minetl.core.errors import ChangedShapeError, QuarantinedError
from minetl.core.ids import Kind, Urn
from minetl.core.status import Finding, Level, Outcome
from minetl.registry.sites import MatchRule, RegisterSource, Registry, build_registry
from minetl.sources.catalogue import SourceEntry, load_entry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.extract import content_sha256
from minetl.sources.features import SiteGrid, SitePoint, TargetIndex, join_index, resolve_links, table_spec
from minetl.sources.harmonise import Result, harmonise, site_namespaces, site_tables
from minetl.sources.statements import STATEMENT_ROW_GROUP, STATEMENT_SCHEMA

HARMONISE_VERSION = 2  # bump on any behaviour change here or in the interpreter: it is part of every memo key
JOB = Urn(kind=Kind.JOB, id="ingest")


@dataclass
class Services:
    out_dir: Path
    catalog_dir: Path
    run_id: str
    findings: list[Finding] = field(default_factory=lambda: [])
    report: dict[str, Any] = field(default_factory=lambda: {})
    error: str | None = None  # CocoIndex counts a component's failure; it does not raise it
    ran: bool = False
    log: Callable[[str], None] = lambda _: None


SERVICES = coco.ContextKey[Services]("minetl_harmonise_services")
# One target per output folder, never the whole root: extraction declares `source/` in the same root, and CocoIndex
# refuses two targets whose directories overlap (a file reached through both is managed twice).
OUTPUT_FOLDERS = ("harmonised", "registry", "ids")
OUT_DIRS = {f: coco.ContextKey[Path](f"minetl_harmonise_out_{f}") for f in OUTPUT_FOLDERS}
Targets = dict[str, localfs.DirTarget]


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _digest(*parts: str) -> str:
    return hashlib.sha256("\x1f".join(parts).encode()).hexdigest()


class gc_paused:
    """Building millions of small rows is several times slower with the cycle collector running."""

    def __enter__(self) -> None:
        self._was = gc.isenabled()
        gc.disable()

    def __exit__(self, *exc: object) -> None:
        if self._was:
            gc.enable()


# ---------------------------------------------------------------------------------------------------------------
# inputs


def _load_yaml(path: Path) -> dict[str, Any]:
    return cast("dict[str, Any]", yaml.safe_load(path.read_text()))


def mapping_path(catalog_dir: Path, entry: SourceEntry) -> Path:
    """The source's mapping: the entry's `mapping`, else the file named for the source."""
    stem = entry.mapping or entry.source_id
    return catalog_dir / "mappings" / (stem if stem.endswith(".yaml") else f"{stem}.yaml")


def is_harmonised(catalog_dir: Path, source_id: str) -> bool:
    """A source is harmonised when its mapping exists; a reference layer (boundaries, gazetteers) has none."""
    return mapping_path(catalog_dir, load_entry(catalog_dir, source_id)).is_file()


def table_names(entry: SourceEntry, mapping: dict[str, Any], files: Sequence[Path]) -> dict[str, Path]:
    """Each source file by the mapping table it holds: the Access table it was exported from, the file's own name when
    the mapping has a table of that name, else the layer the entry's URL names (one layer of a product's mapping)."""
    tables = cast("dict[str, Any]", mapping.get("tables") or {})
    out: dict[str, Path] = {}
    for path in files:
        access = parquet_metadata(path).get(b"access_table")
        name = access.decode() if access else path.stem if path.stem in tables else entry.mapping_table(path.stem)
        out[name] = path
    return out


def retrieval_time(out_dir: Path, source_id: str, paths: Sequence[Path]) -> datetime:
    """When the bytes now in `source/` were fetched: the earliest run record that holds exactly these bytes.

    The extraction (S1.2a) records the hash of what it wrote on the source's status row; the access connector (S1.2c)
    records the hash of every table file. A rerun that finds nothing changed names the same bytes again and is not
    earlier.
    """
    have = {p.name: file_sha256(p) for p in paths}
    content = content_sha256({p.stem: have[p.name] for p in paths})
    found: list[datetime] = []
    for record in sorted((out_dir / "runs").glob("*.json")):
        data = cast("dict[str, Any]", json.loads(record.read_text()))
        for status in cast("list[dict[str, Any]]", data.get("statuses") or []):
            if status.get("source_id") == source_id and status.get("content_sha256") == content:
                found.append(datetime.fromisoformat(status["attempted_at"]))
        if data.get("source_id") == source_id and data.get("outcome") == "ok":
            tables = {t["file"]: t["sha256"] for t in cast("list[dict[str, Any]]", data.get("tables") or [])}
            if tables == have:
                found.append(datetime.fromisoformat(data["started_at"]))
    if not found:
        raise ChangedShapeError(f"no run record names the bytes of {source_id} in {out_dir / 'source' / source_id}")
    return min(found).astimezone(UTC)


def catalogue_digest(catalog_dir: Path) -> str:
    """The ontology, every crosswalk and every mapping: what a statement's terms and values depend on."""
    files = sorted((catalog_dir / "ontology").glob("*.yaml"))
    files += sorted((catalog_dir / "crosswalks").glob("*.sssom.tsv"))
    files += sorted((catalog_dir / "mappings").glob("*.yaml"))
    return _digest(*(f"{f.relative_to(catalog_dir)}={file_sha256(f)}" for f in files))


def source_catalogue_digest(catalog_dir: Path, mapping_file: Path) -> str:
    """What one source's statements depend on in the catalogue: its mapping, the crosswalks it names, the ontology."""
    text = mapping_file.read_text()
    files = [mapping_file, *sorted((catalog_dir / "ontology").glob("*.yaml"))]
    files += [
        f for f in sorted((catalog_dir / "crosswalks").glob("*.sssom.tsv")) if f.name.removesuffix(".sssom.tsv") in text
    ]
    return _digest(*(f"{f.relative_to(catalog_dir)}={file_sha256(f)}" for f in files))


# ---------------------------------------------------------------------------------------------------------------
# the heavy step, cached on disk


def _coverage_json(result: Result) -> bytes:
    def top(counts: dict[str, Counter[str]]) -> dict[str, Any]:
        return {
            k: {"values": len(c), "rows": sum(c.values()), "most_common": dict(c.most_common(8))}
            for k, c in sorted(counts.items())
        }

    body: dict[str, Any] = {
        "tables": [
            {
                "table": c.table,
                "rows": c.rows,
                "statements": c.statements,
                "deferred_reason": c.deferred_reason,
                "columns": dict(sorted(Counter(c.columns.values()).items())),
                "columns_deferred": sorted(k for k, v in c.columns.items() if v == "deferred"),
                "columns_absent": sorted(k for k, v in c.columns.items() if v == "absent"),
                "columns_unlisted": sorted(k for k, v in c.columns.items() if v == "unlisted"),
            }
            for c in result.coverage
        ],
        "unmapped": top(result.drift),
        "unhandled": top(result.unhandled),
    }
    if result.features is not None:
        body["features"] = {
            "rows": result.features.features.num_rows,
            "unlinked": dict(sorted(result.features.unlinked.items())),
        }
    return (json.dumps(body, indent=1, sort_keys=True) + "\n").encode()


def _metadata(source_id: str, mapping_digest: str) -> dict[str, str]:
    return {
        "minetl.source_id": source_id,
        "minetl.layer": "harmonised",
        "minetl.harmonise_version": str(HARMONISE_VERSION),
        "minetl.mapping_sha256": mapping_digest,
    }


@dataclass(frozen=True)
class SourceInput:
    """One source as the job reads it: its files by mapping table, and the digests its cache and memo keys use."""

    source_id: str
    entry: SourceEntry
    mapping_file: Path
    files: dict[str, Path]
    key: str
    retrieved_at: datetime
    mapping_digest: str


@dataclass(frozen=True)
class Built:
    statements: pa.Table
    data: bytes  # the statements, as the file
    coverage: bytes
    features: pa.Table | None
    links: pa.Table | None  # unresolved: `resolve_links` runs once the registry exists
    nearest: dict[str, dict[str, Any]]
    seconds: float  # 0 when the disk cache answered


def harmonise_source(services: Services, source: SourceInput, vocabs: Vocabularies) -> Built:
    """The statements and features of one source, from the disk cache when this exact input was done before."""
    cache = services.out_dir / "_cache" / "harmonise" / source.source_id / source.key
    mapping = _load_yaml(source.mapping_file)
    if (cache / "statements.parquet").is_file():
        data = (cache / "statements.parquet").read_bytes()
        feats = cache / "features.parquet"
        return Built(
            read_parquet(pa.BufferReader(data)).cast(STATEMENT_SCHEMA),
            data,
            (cache / "coverage.json").read_bytes(),
            read_parquet(feats) if feats.is_file() else None,
            read_parquet(cache / "links.parquet") if feats.is_file() else None,
            _nearest_rules(mapping),
            0.0,
        )
    started = time.monotonic()
    with gc_paused():
        tables = {name: read_parquet(path) for name, path in source.files.items()}
        result = harmonise(
            tables,
            mapping,
            source_id=source.source_id,
            retrieved_at=source.retrieved_at,
            vocabs=vocabs,
            crs=source.entry.crs,
        )
        del tables
    data = parquet_bytes(
        result.statements, _metadata(source.source_id, source.mapping_digest), row_group_size=STATEMENT_ROW_GROUP
    )
    coverage = _coverage_json(result)
    stale = cache.parent
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "statements.parquet").write_bytes(data)
    (cache / "coverage.json").write_bytes(coverage)
    features = result.features.features if result.features is not None else None
    links = result.features.links if result.features is not None else None
    if features is not None and links is not None:
        (cache / "features.parquet").write_bytes(parquet_bytes(features, {}))
        (cache / "links.parquet").write_bytes(parquet_bytes(links, {}))
    for old in stale.iterdir():
        if old.name != source.key:
            for f in old.iterdir():
                f.unlink()
            old.rmdir()
    return Built(
        result.statements, data, coverage, features, links, _nearest_rules(mapping), time.monotonic() - started
    )


def _nearest_rules(mapping: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for name in cast("dict[str, Any]", mapping.get("tables") or {}):
        rule = cast("dict[str, Any]", table_spec(mapping, name).get("row") or {}).get("nearest_site")
        if rule:
            out[name] = cast("dict[str, Any]", rule)
    return out


def register_source(entry: SourceEntry, mapping: dict[str, Any]) -> RegisterSource:
    match = entry.identity.match if entry.identity is not None else None
    return RegisterSource(
        source_id=entry.source_id,
        priority=entry.priority,
        tables=site_tables(mapping),
        namespaces=site_namespaces(mapping, entry.source_id),
        match=MatchRule(match.within_m, match.copied_within_m) if match is not None else None,
    )


# ---------------------------------------------------------------------------------------------------------------
# the component


@dataclass(frozen=True)
class HarmoniseJob:
    """What the memo key says: every input by digest, the identity rules, and the previous registry (aliases)."""

    sources: tuple[SourceInput, ...]
    register: tuple[RegisterSource, ...]
    catalogue: str
    previous: str

    def __coco_memo_key__(self) -> object:
        return (
            "harmonise",
            HARMONISE_VERSION,
            sorted((s.source_id, s.key) for s in self.sources),
            [repr(r) for r in self.register],
            self.catalogue,
            self.previous,
        )


def _read_optional(path: Path) -> pa.Table | None:
    return read_parquet(path) if path.is_file() else None


def _quarantine(services: Services, files: dict[str, bytes], findings: list[Finding]) -> None:
    folder = services.out_dir / "quarantine" / "harmonise" / services.run_id
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in files.items():
        (folder / name.replace("/", "__")).write_bytes(data)
    (folder / "report.json").write_text(
        json.dumps([f.model_dump(mode="json") for f in findings], indent=1, sort_keys=True) + "\n"
    )


def _table_bytes(table: pa.Table, name: str) -> bytes:
    return parquet_bytes(
        table,
        {"minetl.layer": "registry", "minetl.harmonise_version": str(HARMONISE_VERSION), "minetl.for": name},
        row_group_size=STATEMENT_ROW_GROUP,
    )


@coco.fn(memo=True, version=HARMONISE_VERSION)
async def harmonise_all(job: HarmoniseJob, targets: Targets) -> None:
    services = coco.use_context(SERVICES)
    services.ran = True
    try:
        _harmonise_all(services, job, targets)
    except Exception as exc:
        services.error = f"{type(exc).__name__}: {exc}"
        raise


def _harmonise_all(services: Services, job: HarmoniseJob, targets: Targets) -> None:
    out = services.out_dir
    vocabs = Vocabularies(services.catalog_dir)
    started = time.monotonic()
    built: dict[str, Built] = {}
    for source in job.sources:
        built[source.source_id] = b = harmonise_source(services, source, vocabs)
        services.log(
            f"harmonise {source.source_id}: statements={b.statements.num_rows} "
            f"features={0 if b.features is None else b.features.num_rows} seconds={round(b.seconds, 1)}"
        )
    statements = pa.concat_tables([b.statements.replace_schema_metadata(None) for b in built.values()])
    prev_sites = _read_optional(out / "registry" / "sites.parquet")
    prev_aliases = _read_optional(out / "ids" / "aliases.parquet")
    t_reg = time.monotonic()
    with gc_paused():
        registry: Registry = build_registry(
            statements, list(job.register), previous_sites=prev_sites, previous_aliases=prev_aliases
        )
    services.log(f"registry: {registry.sites.num_rows} sites seconds={round(time.monotonic() - t_reg, 1)}")
    links = _resolve(built, registry, job)

    site_status = vocabs.get("site_status")
    drift: dict[str, Counter[str]] = {}
    absent: dict[str, list[str]] = {}
    for source_id, b in built.items():
        coverage = json.loads(b.coverage)
        for stem, counts in cast("dict[str, dict[str, Any]]", coverage["unmapped"]).items():
            drift.setdefault(f"{source_id}:{stem}", Counter())["(values)"] += int(counts["rows"])
        absent[source_id] = [f"{t['table']}.{c}" for t in coverage["tables"] for c in t["columns_absent"]]
    findings = run_harmonise_checks(
        HarmoniseInputs(
            statements=statements,
            sites=registry.sites,
            conflicts=registry.conflicts,
            aliases=registry.aliases,
            members=registry.members,
            status_codes=frozenset(site_status.codes.values()),
            listed=listed_records(statements, job.register),
            retired_unaliased=registry.retired_unaliased,
            drift=drift,
            absent_columns=absent,
            previous_site_ids=distinct_strings(prev_sites, "site_id") if prev_sites is not None else None,
        )
    )
    services.findings.extend(findings)
    services.report.update(
        {
            "registry": registry.summary,
            "statements": {s: b.statements.num_rows for s, b in built.items()},
            "features": {s: b.features.num_rows for s, b in built.items() if b.features is not None},
            "links": {s: dict(sorted(Counter(links[s]["status"].to_pylist()).items())) for s in links},
            "seconds": {
                **{s: round(b.seconds, 2) for s, b in built.items()},
                "total": round(time.monotonic() - started, 2),
            },
        }
    )
    files: dict[str, bytes] = {}
    for source in job.sources:
        b = built[source.source_id]
        files[f"harmonised/{source.source_id}/statements.parquet"] = b.data
        files[f"harmonised/{source.source_id}/coverage.json"] = b.coverage
        if b.features is not None:
            meta = _metadata(source.source_id, source.mapping_digest)
            files[f"harmonised/{source.source_id}/features.parquet"] = parquet_bytes(b.features, meta)
            files[f"harmonised/{source.source_id}/links.parquet"] = parquet_bytes(links[source.source_id], meta)
    files |= {
        "registry/sites.parquet": _table_bytes(registry.sites, "sites"),
        "registry/site_members.parquet": _table_bytes(registry.members, "site_members"),
        "registry/conflicts.parquet": _table_bytes(registry.conflicts, "conflicts"),
        "ids/aliases.parquet": _table_bytes(registry.aliases, "aliases"),
    }
    failed = [f for f in findings if f.level is Level.FAIL]
    if failed:
        _quarantine(services, files, findings)
        raise QuarantinedError("; ".join(f"{f.check.id}: {f.message}" for f in failed))
    for name, data in files.items():
        folder, _, rest = name.partition("/")
        targets[folder].declare_file(filename=Path(rest), content=data, create_parent_dirs=True)


def listed_records(statements: pa.Table, register: Sequence[RegisterSource]) -> frozenset[str]:
    """Every record a source's site tables list, read from the statements independently of the registry."""
    out: set[str] = set()
    cols = statements.select(["source_id", "source_table", "site_namespace", "site_key"]).to_pydict()
    tables = {r.source_id: set(r.tables) for r in register}
    for s, t, ns, k in zip(*cols.values(), strict=True):
        if t in tables.get(s, ()):
            out.add(f"{s}:{ns}:{k}")
    return frozenset(out)


def _resolve(built: dict[str, Built], registry: Registry, job: HarmoniseJob) -> dict[str, pa.Table]:
    """Every feature link looked up: sites in the registry's members, workings in every source's features, and the
    `nearest_site` rule against the registry's positions."""
    index = TargetIndex()
    members = registry.members
    by_ns: dict[str, tuple[list[str], list[str]]] = {}
    for ns, key, sid in zip(
        members["namespace"].to_pylist(), members["key"].to_pylist(), members["site_id"].to_pylist(), strict=True
    ):
        keys, ids = by_ns.setdefault(str(ns), ([], []))
        keys.append(str(key))
        ids.append(str(sid))
    for ns, (keys, ids) in by_ns.items():
        index.add("site", ns, keys, ids)
    for b in built.values():
        if b.features is None:
            continue
        for kind in ("place", "working"):
            rows = b.features.select(["row_kind", "namespace", "native_id"]).to_pylist()
            for namespace in sorted({r["namespace"] for r in rows if r["row_kind"] == kind}):
                index.add(
                    kind,
                    namespace,
                    [r["native_id"] for r in rows if r["row_kind"] == kind and r["namespace"] == namespace],
                )
    for source in job.sources:
        b = built[source.source_id]
        if b.features is not None:
            join_index(_load_yaml(source.mapping_file), b.features, index)
    sites = registry.sites
    grid = SiteGrid(
        [
            SitePoint(str(s), float(lon), float(lat), str(ns))
            for s, lon, lat, ns in zip(
                sites["site_id"].to_pylist(),
                sites["lon"].to_pylist(),
                sites["lat"].to_pylist(),
                sites["site_namespace"].to_pylist(),
                strict=True,
            )
            if lon is not None and lat is not None
        ]
    )
    out: dict[str, pa.Table] = {}
    for source_id, b in built.items():
        if b.features is not None and b.links is not None:
            out[source_id] = resolve_links(b.links, index, features=b.features, nearest=b.nearest, sites=grid)
    return out


@coco.fn
async def harmonise_main(job: HarmoniseJob) -> None:
    targets = {f: await localfs.mount_dir_target(OUT_DIRS[f]) for f in OUTPUT_FOLDERS}
    await coco.mount(coco.component_subpath("harmonise"), harmonise_all, job, targets)


# ---------------------------------------------------------------------------------------------------------------
# the driver


class HarmoniseOutcome:
    def __init__(
        self, outcome: Outcome, findings: list[Finding], report: dict[str, Any], seconds: float, error: str | None
    ) -> None:
        self.outcome = outcome
        self.findings = findings
        self.report = report
        self.seconds = seconds
        self.error = error


def source_inputs(out_dir: Path, catalog_dir: Path, source_ids: Sequence[str]) -> list[SourceInput]:
    out: list[SourceInput] = []
    for source_id in source_ids:
        entry = load_entry(catalog_dir, source_id)
        mfile = mapping_path(catalog_dir, entry)
        if not mfile.is_file():
            raise ChangedShapeError(f"{source_id}: no mapping {mfile.name}")
        mapping = _load_yaml(mfile)
        if mapping.get("format") != 2:
            raise ChangedShapeError(f"{source_id}: {mfile.name} is not a format-2 mapping")
        paths = sorted((out_dir / "source" / source_id).glob("*.parquet"))
        if not paths:
            raise ChangedShapeError(f"missing input: {source_id} has no source tables; extract it first")
        files = table_names(entry, mapping, paths)
        keys = _digest(*(f"{p.name}={file_sha256(p)}" for p in paths))
        retrieved = retrieval_time(out_dir, source_id, paths)
        mdigest = file_sha256(mfile)
        key = _digest(
            keys,
            source_catalogue_digest(catalog_dir, mfile),
            entry.crs or "",
            retrieved.isoformat(),
            str(HARMONISE_VERSION),
        )
        out.append(SourceInput(source_id, entry, mfile, files, key, retrieved, mdigest))
    return out


def run_harmonise(
    *,
    out_dir: Path,
    catalog_dir: Path,
    source_ids: Sequence[str],
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    full_reprocess: bool = False,
    log: Callable[[str], None] = lambda _: None,
) -> HarmoniseOutcome:
    """Harmonise the named sources under `out_dir`, write `runs/harmonise-<run>.json`, return how it ended."""
    started = now()
    stamp = started.strftime("%Y-%m-%dt%H%M%Sz")
    t0 = time.monotonic()
    services = Services(out_dir=out_dir, catalog_dir=catalog_dir, run_id=stamp, log=log)
    sources = source_inputs(out_dir, catalog_dir, source_ids)
    register = tuple(register_source(s.entry, _load_yaml(s.mapping_file)) for s in sources)
    previous = _digest(
        *(
            file_sha256(p) if p.is_file() else "-"
            for p in (out_dir / "registry" / "sites.parquet", out_dir / "ids" / "aliases.parquet")
        )
    )
    job = HarmoniseJob(tuple(sources), register, catalogue_digest(catalog_dir), previous)

    builder = coco.EnvironmentBuilder()
    builder.provide(SERVICES, services)
    for f in OUTPUT_FOLDERS:
        builder.provide(OUT_DIRS[f], out_dir / f)
    state_db = out_dir / "state" / "harmonise"
    state_db.mkdir(parents=True, exist_ok=True)
    env = coco.Environment(
        coco.Settings(db_path=state_db),
        name=str(state_db),
        context_provider=builder._context_provider,  # pyright: ignore[reportPrivateUsage]
    )
    error: str | None = None
    try:
        app = coco.App(coco.AppConfig(name="minetl_harmonise", environment=env), harmonise_main, job)
        try:
            app.update_blocking(full_reprocess=full_reprocess)
        except Exception as exc:
            error = f"{type(exc).__name__}: {exc}"
    finally:
        env.close()
    error = error or services.error
    failed = [f for f in services.findings if f.level is Level.FAIL]
    outcome = Outcome.FAILED if failed or error else Outcome.OK
    seconds = round(time.monotonic() - t0, 2)
    record = {
        "job": str(JOB),
        "kind": "harmonise",
        "started_at": started.isoformat(),
        "outcome": outcome.value,
        "error": error,
        "seconds": seconds,
        "inputs": {s.source_id: s.key for s in sources},
        "findings": [f.model_dump(mode="json") for f in services.findings if f.level is not Level.PASS],
        "report": services.report,
    }
    runs = out_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"harmonise-{stamp}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=str) + "\n")
    return HarmoniseOutcome(outcome, services.findings, services.report, seconds, error)
