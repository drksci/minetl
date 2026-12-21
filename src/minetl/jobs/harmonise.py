"""The harmonise job for the two Queensland MINOCC distributions (S1.4, D163).

Reads `source/au_qld_minocc/` (the service) and `source/au_qld_minocc_db/` (the database's 19 tables) under a local root
and writes, as one atomic set:

    harmonised/<source_id>/statements.parquet   every value a source states, with provenance and confidence
    harmonised/<source_id>/coverage.json        what each table and column became, and what was left unplaced
    registry/sites.parquet                      one record per occurrence number, the outranking value per attribute
    registry/conflicts.parquet                  every attribute on which statements disagree, all values kept
    ids/aliases.parquet                         other names of a site; retired ids and what replaced them

One memoised CocoIndex component, `/harmonise`, owns the whole set: the checks run inside it, so a failing check
declares nothing and CocoIndex keeps the last good files of all five outputs together (PP0 test 1). The heavy
per-source step is cached on disk by its input digests, so a changed service does not re-harmonise the database.

The retrieval time of a source's values is not in the data files (S1.2a); it is read from the run record of the run that
fetched exactly these bytes.
"""

from __future__ import annotations

import gc
import hashlib
import json
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import cocoindex as coco
import pyarrow as pa
import yaml
from cocoindex.connectors import localfs

from minetl.checks.harmonise import HarmoniseInputs, run_harmonise_checks
from minetl.core.arrow import distinct_strings, parquet_bytes, parquet_metadata, read_parquet, where_equal
from minetl.core.errors import ChangedShapeError, QuarantinedError
from minetl.core.ids import Kind, Urn
from minetl.core.status import Finding, Level, Outcome
from minetl.registry.sites import RegisterSource, Registry, build_registry
from minetl.sources.catalogue import load_entry
from minetl.sources.crosswalk import Vocabularies
from minetl.sources.harmonise import (
    SERVICE_TABLE,
    Result,
    TableCoverage,
    harmonise_database,
    harmonise_service,
)
from minetl.sources.statements import STATEMENT_ROW_GROUP, STATEMENT_SCHEMA

HARMONISE_VERSION = 1  # bump on any behaviour change here or in the interpreters: it is part of every memo key
SERVICE = "au_qld_minocc"
DATABASE = "au_qld_minocc_db"
JOB = Urn(kind=Kind.JOB, id="ingest")


@dataclass
class Services:
    out_dir: Path
    catalog_dir: Path
    run_id: str
    findings: list[Finding] = field(default_factory=lambda: [])
    report: dict[str, Any] = field(default_factory=lambda: {})
    timings: dict[str, float] = field(default_factory=lambda: {})
    error: str | None = None  # CocoIndex counts a component's failure; it does not raise it
    ran: bool = False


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


def database_files(out_dir: Path) -> dict[str, Path]:
    """The exported tables of the database by their original Access names."""
    folder = out_dir / "source" / DATABASE
    out: dict[str, Path] = {}
    for path in sorted(folder.glob("*.parquet")):
        meta = parquet_metadata(path)
        name = meta.get(b"access_table")
        if name is None:
            raise ChangedShapeError(f"{path.name} does not say which Access table it holds")
        out[name.decode()] = path
    return out


def input_digest(paths: list[Path]) -> str:
    return _digest(*(f"{p.name}={file_sha256(p)}" for p in paths))


def retrieval_time(out_dir: Path, source_id: str, paths: list[Path]) -> datetime:
    """When the bytes now in `source/` were fetched: the earliest run record that holds exactly these bytes.

    The extraction (S1.2a) records the fetched file's hash on its status row; the access connector (S1.2c) records the
    hash of every table file. A rerun that finds nothing changed names the same bytes again and is not earlier.
    """
    have = {p.name: file_sha256(p) for p in paths}
    found: list[datetime] = []
    for record in sorted((out_dir / "runs").glob("*.json")):
        data = cast("dict[str, Any]", json.loads(record.read_text()))
        if source_id == SERVICE:
            for status in cast("list[dict[str, Any]]", data.get("statuses") or []):
                if status.get("source_id") == source_id and status.get("content_sha256") == have.get("data.parquet"):
                    found.append(datetime.fromisoformat(status["attempted_at"]))
        elif data.get("source_id") == source_id:
            tables = {t["file"]: t["sha256"] for t in cast("list[dict[str, Any]]", data.get("tables") or [])}
            if tables == have and data.get("outcome") == "ok":
                found.append(datetime.fromisoformat(data["started_at"]))
    if not found:
        raise ChangedShapeError(f"no run record names the bytes of {source_id} in {out_dir / 'source' / source_id}")
    return min(found).astimezone(UTC)


def _load_yaml(path: Path) -> dict[str, Any]:
    return cast("dict[str, Any]", yaml.safe_load(path.read_text()))


def catalogue_digest(catalog_dir: Path) -> str:
    """The ontology, the MINOCC crosswalks and the two mappings: what a statement's terms and values depend on."""
    files = sorted((catalog_dir / "ontology").glob("*.yaml"))
    files += sorted((catalog_dir / "crosswalks").glob("au_qld_minocc*.sssom.tsv"))
    files += sorted((catalog_dir / "mappings").glob("au_qld_minocc*.yaml"))
    return _digest(*(f"{f.relative_to(catalog_dir)}={file_sha256(f)}" for f in files))


# ---------------------------------------------------------------------------------------------------------------
# the heavy step, cached on disk


def _coverage_json(result: Result) -> bytes:
    def top(counts: dict[str, Counter[str]]) -> dict[str, Any]:
        return {
            k: {"values": len(c), "rows": sum(c.values()), "most_common": dict(c.most_common(8))}
            for k, c in sorted(counts.items())
        }

    body = {
        "tables": [
            {
                "table": c.table,
                "rows": c.rows,
                "statements": c.statements,
                "deferred_reason": c.deferred_reason,
                "columns": dict(sorted(Counter(c.columns.values()).items())),
                "columns_deferred": sorted(k for k, v in c.columns.items() if v == "deferred"),
                "columns_absent": sorted(k for k, v in c.columns.items() if v == "absent"),
            }
            for c in result.coverage
        ],
        "unmapped": top(result.drift),
        "unhandled": top(result.unhandled),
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
class Built:
    table: pa.Table
    data: bytes  # the statements, as the file
    coverage: bytes
    seconds: float  # 0 when the disk cache answered


def harmonise_source(
    services: Services, source_id: str, vocabs: Vocabularies, key: str, retrieved_at: datetime, mapping_digest: str
) -> Built:
    """The statements of one source, from the disk cache when this exact input was done before."""
    cache = services.out_dir / "_cache" / "harmonise" / source_id / key
    if (cache / "statements.parquet").is_file():
        data = (cache / "statements.parquet").read_bytes()
        return Built(
            read_parquet(pa.BufferReader(data)).cast(STATEMENT_SCHEMA),
            data,
            (cache / "coverage.json").read_bytes(),
            0.0,
        )
    started = time.monotonic()
    mappings = services.catalog_dir / "mappings"
    with gc_paused():
        if source_id == SERVICE:
            mapping = _load_yaml(mappings / "au_qld_minocc.yaml")
            entry = load_entry(services.catalog_dir, SERVICE)
            table = read_parquet(services.out_dir / "source" / SERVICE / "data.parquet")
            result = harmonise_service(
                table, mapping, source_id=source_id, native_id=entry.native_id, retrieved_at=retrieved_at, vocabs=vocabs
            )
        else:
            mapping = _load_yaml(mappings / "au_qld_minocc_db.yaml")
            tables = {n: read_parquet(p) for n, p in database_files(services.out_dir).items()}
            result = harmonise_database(tables, mapping, source_id=source_id, retrieved_at=retrieved_at, vocabs=vocabs)
            for cov in result.coverage:
                _absent_from_table(cov, tables[cov.table], mapping)
    data = parquet_bytes(result.statements, _metadata(source_id, mapping_digest), row_group_size=STATEMENT_ROW_GROUP)
    coverage = _coverage_json(result)
    stale = cache.parent
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "statements.parquet").write_bytes(data)
    (cache / "coverage.json").write_bytes(coverage)
    for old in stale.iterdir():
        if old.name != key:
            for f in old.iterdir():
                f.unlink()
            old.rmdir()
    return Built(result.statements, data, coverage, time.monotonic() - started)


def _absent_from_table(cov: TableCoverage, table: pa.Table, mapping: dict[str, Any]) -> None:
    del mapping
    for col, disposition in cov.columns.items():
        if col not in table.column_names and disposition != "deferred":
            cov.columns[col] = "absent"


# ---------------------------------------------------------------------------------------------------------------
# the component


@dataclass(frozen=True)
class HarmoniseJob:
    """What the memo key says: every input by digest, and the previous registry (aliases depend on it)."""

    keys: dict[str, str]
    retrieved_at: dict[str, datetime]
    mapping_digests: dict[str, str]
    catalogue: str
    previous: str

    def __coco_memo_key__(self) -> object:
        return ("harmonise", HARMONISE_VERSION, sorted(self.keys.items()), self.catalogue, self.previous)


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


def _table_bytes(table: pa.Table, source: str) -> bytes:
    return parquet_bytes(
        table,
        {"minetl.layer": "registry", "minetl.harmonise_version": str(HARMONISE_VERSION), "minetl.for": source},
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
    built = {
        source_id: harmonise_source(
            services,
            source_id,
            vocabs,
            job.keys[source_id],
            job.retrieved_at[source_id],
            job.mapping_digests[source_id],
        )
        for source_id in (SERVICE, DATABASE)
    }
    statements = {s: b.table.replace_schema_metadata(None) for s, b in built.items()}
    coverages = {s: b.coverage for s, b in built.items()}
    seconds = {s: b.seconds for s, b in built.items()}
    register = [
        RegisterSource(SERVICE, SERVICE_TABLE, load_entry(services.catalog_dir, SERVICE).priority, "service"),
        RegisterSource(DATABASE, "Location", load_entry(services.catalog_dir, DATABASE).priority, "database"),
    ]
    both = pa.concat_tables([statements[SERVICE], statements[DATABASE]])
    prev_sites = _read_optional(out / "registry" / "sites.parquet")
    prev_aliases = _read_optional(out / "ids" / "aliases.parquet")
    registry: Registry = build_registry(both, register, previous_sites=prev_sites, previous_aliases=prev_aliases)

    site_status = vocabs.get("site_status")
    keys = {r.source_id: _keys(both, r) for r in register}
    drift: dict[str, Counter[str]] = {}
    for source_id in (SERVICE, DATABASE):
        for stem, counts in cast("dict[str, dict[str, Any]]", json.loads(coverages[source_id])["unmapped"]).items():
            drift.setdefault(f"{source_id}:{stem}", Counter())["(values)"] += int(counts["rows"])
    inputs = HarmoniseInputs(
        statements=both,
        sites=registry.sites,
        conflicts=registry.conflicts,
        aliases=registry.aliases,
        status_codes=frozenset(site_status.codes.values()),
        service_keys=keys[SERVICE],
        database_keys=keys[DATABASE],
        retired_unaliased=registry.retired_unaliased,
        drift=drift,
        absent_columns={
            s: [f"{t['table']}.{c}" for t in json.loads(coverages[s])["tables"] for c in t["columns_absent"]]
            for s in coverages
        },
        previous_site_ids=distinct_strings(prev_sites, "site_id") if prev_sites is not None else None,
    )
    findings = run_harmonise_checks(inputs)
    services.findings.extend(findings)
    services.report.update(
        {
            "registry": registry.summary,
            "statements": {s: statements[s].num_rows for s in statements},
            "seconds": {**seconds, "total": round(time.monotonic() - started, 2)},
        }
    )
    files = {
        f"harmonised/{SERVICE}/statements.parquet": built[SERVICE].data,
        f"harmonised/{SERVICE}/coverage.json": coverages[SERVICE],
        f"harmonised/{DATABASE}/statements.parquet": built[DATABASE].data,
        f"harmonised/{DATABASE}/coverage.json": coverages[DATABASE],
        "registry/sites.parquet": _table_bytes(registry.sites, "sites"),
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


def _keys(statements: pa.Table, r: RegisterSource) -> frozenset[str]:
    return distinct_strings(
        where_equal(where_equal(statements, "source_id", r.source_id), "source_table", r.table), "site_key"
    )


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


def run_harmonise(
    *,
    out_dir: Path,
    catalog_dir: Path,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    full_reprocess: bool = False,
) -> HarmoniseOutcome:
    """Harmonise both MINOCC distributions under `out_dir`, write `runs/harmonise-<run>.json`, return how it ended."""
    started = now()
    stamp = started.strftime("%Y-%m-%dt%H%M%Sz")
    t0 = time.monotonic()
    services = Services(out_dir=out_dir, catalog_dir=catalog_dir, run_id=stamp)
    service_files = [out_dir / "source" / SERVICE / "data.parquet"]
    database = database_files(out_dir)
    for path in [*service_files, *database.values()]:
        if not path.is_file():
            raise ChangedShapeError(f"missing input {path}")
    files = {SERVICE: service_files, DATABASE: list(database.values())}
    keys = {s: input_digest(p) for s, p in files.items()}
    retrieved = {s: retrieval_time(out_dir, s, p) for s, p in files.items()}
    mappings = catalog_dir / "mappings"
    digests = {
        SERVICE: file_sha256(mappings / "au_qld_minocc.yaml"),
        DATABASE: file_sha256(mappings / "au_qld_minocc_db.yaml"),
    }
    catalogue = catalogue_digest(catalog_dir)
    cache_keys = {
        s: _digest(keys[s], digests[s], catalogue, retrieved[s].isoformat(), str(HARMONISE_VERSION)) for s in keys
    }
    previous = _digest(
        *(
            file_sha256(p) if p.is_file() else "-"
            for p in (out_dir / "registry" / "sites.parquet", out_dir / "ids" / "aliases.parquet")
        )
    )
    job = HarmoniseJob(cache_keys, retrieved, digests, catalogue, previous)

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
        "inputs": {s: keys[s] for s in keys},
        "findings": [f.model_dump(mode="json") for f in services.findings if f.level is not Level.PASS],
        "report": services.report,
    }
    runs = out_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"harmonise-{stamp}.json").write_text(json.dumps(record, indent=1, sort_keys=True, default=str) + "\n")
    return HarmoniseOutcome(outcome, services.findings, services.report, seconds, error)
