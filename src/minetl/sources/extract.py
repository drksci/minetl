"""Extraction of a source into the `source/` layer: a memoised CocoIndex component per source (D116, PIPELINE 4.2).

One component per source at `/extract/<source_id>`:

1. **Probe** (the memo state): a cheap request says whether the upstream changed. A strong fingerprint is fresh
   when equal; a weak one is fresh when equal *and* in the same cadence period, so a weekly source is fetched
   once a week even if its count never moves, and a rerun the same day fetches nothing.
2. **Fetch** (the memoised function), only when the probe is not fresh: page the connector, build the table,
   run the admission checks, and only then declare `source/<source_id>/<table>.parquet`. A source of one layer has one
   table, `data`; a source of several (`tables:` in its entry) has one file a layer, and the admission checks run
   on the whole source, so one bad layer quarantines the source and its last good files stay together.
3. **Failure**: if the fetch or a check raises, nothing is declared and CocoIndex keeps the files declared by
   earlier runs (PP0 test 1). A breach also writes the candidate and a report to `quarantine/`.

Every outcome, including "unchanged", is a `SourceStatus` collected for the run record, because a memo hit never
runs the function and CocoIndex counts failures rather than raising them.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import cocoindex as coco
import pyarrow as pa
import pyarrow.parquet as pq
import shapely
from cocoindex.connectors import localfs

from minetl.checks.admission import AdmissionInputs, breaches, code_of, run_admission
from minetl.connectors import registry
from minetl.connectors.pagecache import DirPageCache
from minetl.connectors.ports import Connector, ConnectorContext, Probe
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import ChangedShapeError, MinetlError, QuarantinedError, RefusedError, TransientError
from minetl.core.http import HostStats, HttpClient
from minetl.core.ids import Kind, Urn
from minetl.core.objects import ObjectStore
from minetl.core.status import Level, Outcome, RunRecord, SourceState, SourceStatus
from minetl.publish.stores import LocalObjectStore
from minetl.sources.catalogue import BBox, SourceEntry, country_bbox, load_entry

EXTRACT_VERSION = 3  # bump on any behaviour change here: `version=` replaces source fingerprinting (PIPELINE 4.1)
SOURCE_LAYER = "source"
GEOMETRY = "geometry_wkb"
JOB = Urn(kind=Kind.JOB, id="ingest")


@dataclass
class Services:
    """Everything outside the component, passed in once (ports and adapters; tests pass fakes)."""

    http: HttpClient
    staging: ObjectStore  # pinned copies of inputs (D83); a local directory under `out_dir` unless given
    out_dir: Path
    catalog_dir: Path
    run_id: str
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    limit: int | None = None  # a sampled run (rows per table); recorded in the run record, never published
    statuses: list[SourceStatus] = field(default_factory=lambda: [])

    def record(self, status: SourceStatus) -> None:
        self.statuses.append(status)


SERVICES = coco.ContextKey[Services]("minetl_extract_services")
SOURCE_DIR = coco.ContextKey[Path]("minetl_source_dir")


def _totals(stats: Mapping[str, HostStats]) -> tuple[int, int, int]:
    return (
        sum(s.requests for s in stats.values()),
        sum(s.bytes for s in stats.values()),
        sum(s.retries for s in stats.values()),
    )


def cadence_period(cadence: str, now: datetime) -> str:
    if cadence == "weekly":
        year, week, _ = now.isocalendar()
        return f"{year}-W{week:02d}"
    if cadence == "monthly":
        return f"{now.year}-{now.month:02d}"
    raise ChangedShapeError(f"cadence must be weekly or monthly, got {cadence!r}")


def reason_code(exc: MinetlError) -> str:
    if isinstance(exc, TransientError):
        return "transient"
    if isinstance(exc, RefusedError):
        return "refused"
    if isinstance(exc, ChangedShapeError):
        return "changed_shape"
    return "upstream"


def source_dir(out_dir: Path, source_id: str) -> Path:
    return out_dir / SOURCE_LAYER / source_id


def last_good(out_dir: Path, source_id: str, table: str = "data") -> Path:
    return source_dir(out_dir, source_id) / f"{table}.parquet"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def content_sha256(files: Mapping[str, str]) -> str:
    """The hash a source's status row carries: the file's own hash for one table, else a hash of the table hashes."""
    if len(files) == 1:
        return next(iter(files.values()))
    return hashlib.sha256("".join(f"{t} {files[t]}\n" for t in sorted(files)).encode()).hexdigest()


def existing_hashes(out_dir: Path, source_id: str) -> dict[str, str] | None:
    """The hashes of the source's last good files by table, or None when there are none."""
    files = sorted(source_dir(out_dir, source_id).glob("*.parquet"))
    return {f.stem: file_sha256(f) for f in files} or None


def build_connector(entry: SourceEntry, services: Services, known: Mapping[str, Any]) -> Connector:
    context = ConnectorContext(http=services.http, staging=services.staging, known=known)
    return registry.build(entry.spec, context, limit=services.limit)


class SourceProbe:
    """Memo key = identity (entry, version); memo state = freshness. Holds the connector the fetch then reuses."""

    def __init__(self, entry: SourceEntry, services: Services) -> None:
        if entry.kind not in registry.kinds():
            raise ChangedShapeError(f"{entry.source_id}: connector kind {entry.kind!r} is not built yet")
        self.entry = entry
        self.services = services
        self.connector: Connector | None = None
        self.fingerprint: str | None = None
        self._observed: tuple[Probe, str] | None = None
        self.started = time.monotonic()
        self.stats0 = (0, 0, 0)

    def __coco_memo_key__(self) -> object:
        return ("extract", self.entry.source_id, self.entry.entry_sha256)

    async def __coco_memo_state__(self, prev_state: Any) -> coco.MemoStateOutcome:
        prev = cast("dict[str, Any]", prev_state) if isinstance(prev_state, dict) else None
        try:
            probe, period = await asyncio.to_thread(self.observe, prev)
        except MinetlError as exc:
            self.services.record(self.status(SourceState.FAILED, code=reason_code(exc), detail=str(exc)))
            raise
        state = {
            "fingerprint": probe.fingerprint,
            "period": period,
            "connector": dict(self.connector.state) if self.connector else {},
        }
        fresh = (
            prev is not None
            and prev.get("fingerprint") == probe.fingerprint
            and (probe.strong or prev.get("period") == period)
        )
        if fresh:
            files = existing_hashes(self.services.out_dir, self.entry.source_id)
            folder = source_dir(self.services.out_dir, self.entry.source_id)
            rows = sum(pq.ParquetFile(f).metadata.num_rows for f in folder.glob("*.parquet")) if files else None
            self.services.record(
                self.status(
                    SourceState.UNCHANGED,
                    rows=rows,
                    content_sha256=content_sha256(files) if files else None,
                    changed=False,
                    detail="probe fresh",
                )
            )
        return coco.MemoStateOutcome(state=state, memo_valid=fresh)

    def observe(self, prev: dict[str, Any] | None = None) -> tuple[Probe, str]:
        """Probe once per run: the memo state and the fetch share the answer (and the connector's cached layers)."""
        if self._observed is None:
            self._observed = self._probe(prev)
        return self._observed

    def _probe(self, prev: dict[str, Any] | None) -> tuple[Probe, str]:
        self.started = time.monotonic()
        self.stats0 = _totals(self.services.http.stats())
        self.connector = build_connector(
            self.entry, self.services, cast("dict[str, Any]", (prev or {}).get("connector") or {})
        )
        probe = self.connector.probe()
        self.fingerprint = probe.fingerprint
        return probe, cadence_period(self.entry.cadence, self.services.now())

    def status(self, state: SourceState, *, code: str | None = None, **fields: Any) -> SourceStatus:
        requests, nbytes, retries = (
            b - a for a, b in zip(self.stats0, _totals(self.services.http.stats()), strict=True)
        )
        return SourceStatus(
            source_id=self.entry.source_id,
            connector_kind=self.entry.kind,
            state=state,
            reason_code=code,
            attempted_at=self.services.now(),
            requests=requests,
            bytes=nbytes,
            retries=retries,
            seconds=round(time.monotonic() - self.started, 2),
            **fields,
        )


@dataclass(frozen=True)
class Candidate:
    """The result of one fetch, before it is declared: one file for each table, or none when quarantined."""

    status: SourceStatus
    data: dict[str, bytes] | None  # table -> Parquet bytes; None when quarantined


def _previous(path: Path) -> tuple[int | None, dict[str, str] | None]:
    if not path.exists():
        return None, None
    parquet = pq.ParquetFile(path)
    return parquet.metadata.num_rows, {f.name: str(f.type) for f in parquet.schema_arrow}


def _positions(table: pa.Table) -> list[tuple[float, float] | None] | None:
    """One (lon, lat) for each row: a point's own, or an outline's centre; None for a row with no geometry. The whole
    list is None when the table has no geometry column."""
    if GEOMETRY not in table.column_names:
        return None
    wkb = cast("list[bytes | None]", table[GEOMETRY].to_pylist())
    out: list[tuple[float, float] | None] = []
    for blob in wkb:
        centre = shapely.centroid(shapely.from_wkb(blob)) if blob is not None else None
        out.append((float(centre.x), float(centre.y)) if centre is not None else None)
    return out


def _in_box_share(positions: list[tuple[float, float] | None], box: BBox) -> float | None:
    if not positions:
        return None
    lon0, lat0, lon1, lat1 = box
    inside = sum(1 for p in positions if p is not None and lon0 <= p[0] <= lon1 and lat0 <= p[1] <= lat1)
    return inside / len(positions)


def _native_values(table: pa.Table, native_id: str) -> list[object]:
    return cast("list[object]", table[native_id].to_pylist()) if native_id in table.column_names else []


def fetch_and_check(probe: SourceProbe) -> Candidate:
    """Blocking: fetch every page, decode the tables, run the admission checks on the whole. Runs in a worker thread."""
    services, entry = probe.services, probe.entry
    probe.observe()  # the memo state normally has; on a first run CocoIndex may run the function first
    connector = probe.connector
    if connector is None:
        raise AssertionError("observe() builds the connector")
    key = hashlib.sha256((probe.fingerprint or "").encode()).hexdigest()[:12]
    box = country_bbox(services.catalog_dir, entry.country)
    reported = connector.count()
    cache = DirPageCache(services.out_dir / "_partial" / entry.source_id / key)
    connector.cache = cache
    built = dict(connector.decode(list(connector.pages())))
    multi = len(built) > 1
    columns: dict[str, str] = {}
    previous_columns: dict[str, str] | None = {}
    previous_rows: int | None = 0
    without_native = duplicates = no_geometry = 0
    positions: list[tuple[float, float] | None] = []
    native_keys: list[tuple[str, object]] = []
    for name, table in built.items():
        was_rows, was_columns = _previous(last_good(services.out_dir, entry.source_id, name))
        previous_rows = None if previous_rows is None or was_rows is None else previous_rows + was_rows
        prefix = f"{name}." if multi else ""
        columns |= {f"{prefix}{f.name}": str(f.type) for f in table.schema}
        if previous_columns is not None:
            previous_columns = (
                None if was_columns is None else previous_columns | {f"{prefix}{n}": t for n, t in was_columns.items()}
            )
        native = _native_values(table, entry.native_id)
        without_native += table.num_rows if not native else sum(v is None for v in native)
        scope = "" if entry.admission.native_id_unique == "source" else name
        native_keys += [(scope, v) for v in native if v is not None]
        row_key = connector.row_key(name)
        if row_key is not None and row_key in table.column_names:
            duplicates += table.num_rows - len(set(cast("list[object]", table[row_key].to_pylist())))
        rows_at = _positions(table)
        if rows_at is not None:
            positions += rows_at
            no_geometry += sum(p is None for p in rows_at)
    total_rows = sum(t.num_rows for t in built.values())
    existing = {t: last_good(services.out_dir, entry.source_id, t) for t in built}
    inputs = AdmissionInputs(
        source_id=entry.source_id,
        rows=total_rows,
        reported_rows=reported,
        previous_rows=previous_rows,
        rows_without_native_id=without_native,
        duplicate_native_ids=duplicates,
        repeated_native_ids=len(native_keys) - len(set(native_keys)),
        rows_without_geometry=no_geometry if positions else None,
        in_bbox_share=_in_box_share(positions, box) if box else None,
        columns=columns,
        previous_columns=previous_columns,
        max_row_drop=entry.admission.max_row_drop,
        min_in_bbox=entry.admission.min_in_bbox,
        count_mismatch_reason=entry.admission.count_mismatch_reason,
        repeated_native_ids_reason=entry.admission.repeated_native_ids_reason,
    )
    findings = run_admission(inputs)
    failed = breaches(findings)
    new_fields = tuple(sorted(set(inputs.columns) - set(previous_columns or inputs.columns)))
    common: dict[str, Any] = {
        "rows": total_rows,
        "rows_previous": previous_rows,
        "reported_rows": reported,
        "fields": len(columns),
        "new_fields": new_fields,
        "findings": tuple(f for f in findings if f.level is not Level.PASS),
    }
    data = {
        name: parquet_bytes(
            table,
            {
                "minetl.source_id": entry.source_id,
                "minetl.table": name,
                "minetl.layer_url": entry.url,
                "minetl.native_id": entry.native_id,
                "minetl.crs": entry.crs or "",
            },
        )
        for name, table in built.items()
    }
    shas = {name: hashlib.sha256(blob).hexdigest() for name, blob in data.items()}
    sha = content_sha256(shas)
    if failed:
        _quarantine(services, entry.source_id, data, inputs, findings)
        first = failed[0]
        return Candidate(
            probe.status(
                SourceState.QUARANTINED, code=code_of(first), detail=first.message, content_sha256=sha, **common
            ),
            None,
        )
    changed = not all(p.exists() for p in existing.values()) or any(file_sha256(existing[t]) != shas[t] for t in shas)
    cache.clear()
    state = SourceState.OK if changed else SourceState.UNCHANGED
    detail = "" if changed else "fetched, identical to the last good files"
    return Candidate(probe.status(state, detail=detail, content_sha256=sha, changed=changed, **common), data)


def _quarantine(
    services: Services, source_id: str, data: dict[str, bytes], inputs: AdmissionInputs, findings: list[Any]
) -> None:
    """The candidate and a report go aside; `source/` is untouched, so the last good data stays."""
    folder = services.out_dir / "quarantine" / source_id / services.run_id
    folder.mkdir(parents=True, exist_ok=True)
    for table, blob in data.items():
        (folder / f"{table}.parquet").write_bytes(blob)
    report = {
        "source": source_id,
        "run": services.run_id,
        "inputs": inputs.model_dump(),
        "findings": [f.model_dump(mode="json") for f in findings],
    }
    (folder / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")


@coco.fn(memo=True, version=EXTRACT_VERSION)
async def extract_source(probe: SourceProbe, target: localfs.DirTarget) -> None:
    services = coco.use_context(SERVICES)
    try:
        candidate = await asyncio.to_thread(fetch_and_check, probe)
    except Exception as exc:
        # A schema or type change is a refusal of this shape: quarantine, keep last good. The rest failed to fetch.
        state = SourceState.QUARANTINED if isinstance(exc, ChangedShapeError) else SourceState.FAILED
        code = reason_code(exc) if isinstance(exc, MinetlError) else "environment"
        services.record(probe.status(state, code=code, detail=f"{type(exc).__name__}: {exc}"))
        raise
    services.record(candidate.status)
    if candidate.data is None:
        raise QuarantinedError(candidate.status.detail)
    for table, blob in candidate.data.items():
        target.declare_file(
            filename=Path(probe.entry.source_id) / f"{table}.parquet", content=blob, create_parent_dirs=True
        )


@coco.fn
async def extract_main(probe: SourceProbe) -> None:
    target = await localfs.mount_dir_target(SOURCE_DIR)
    await coco.mount(coco.component_subpath("extract", probe.entry.source_id), extract_source, probe, target)


def outcome_of(statuses: list[SourceStatus]) -> Outcome:
    """`failed` when more than half the sources did not end well (a fault on our side), `degraded` when any did not."""
    bad = [s for s in statuses if s.state in (SourceState.FAILED, SourceState.QUARANTINED)]
    if not bad:
        return Outcome.OK
    return Outcome.FAILED if len(bad) * 2 > len(statuses) else Outcome.DEGRADED


SAMPLE_MARKER = ".sampled"


def guard_sample(out_dir: Path, limit: int | None) -> None:
    """A directory holds either a sample or the real thing, never both: a sampled source file must not be taken for a
    full one by the next run, and CocoIndex would otherwise remember the sample as the last good data."""
    marker = out_dir / SAMPLE_MARKER
    if limit is None:
        if marker.exists():
            raise ChangedShapeError(f"{out_dir} holds a sampled run; use another directory for a full run")
        return
    if (out_dir / "state").exists() and not marker.exists():
        raise ChangedShapeError(f"{out_dir} holds a full run; use a new directory for a sampled one")
    out_dir.mkdir(parents=True, exist_ok=True)
    marker.write_text(f"{limit}\n")


def run_extract(
    *,
    out_dir: Path,
    catalog_dir: Path,
    source_ids: list[str],
    http: HttpClient,
    staging: ObjectStore | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    limit: int | None = None,
    full_reprocess: bool = False,
) -> RunRecord:
    """Extract the named sources into `<out_dir>/source/<id>/`, write `<out_dir>/runs/<run>.json`, return the record."""
    started = now()
    stamp = started.strftime("%Y-%m-%dt%H%M%Sz")
    services = Services(
        http=http,
        staging=staging or LocalObjectStore(out_dir),
        out_dir=out_dir,
        catalog_dir=catalog_dir,
        run_id=stamp,
        now=now,
        limit=limit,
    )
    guard_sample(out_dir, limit)
    probes = [SourceProbe(load_entry(catalog_dir, source_id), services) for source_id in source_ids]

    builder = coco.EnvironmentBuilder()
    builder.provide(SERVICES, services)
    builder.provide(SOURCE_DIR, out_dir / SOURCE_LAYER)
    # One app and one state database per source: CocoIndex deletes what a component declared when a later run does not
    # mount it, so a run of a subset of the sources must not share state with the others or it would delete their files.
    for probe in probes:
        state_db = out_dir / "state" / "ingest" / probe.entry.source_id
        state_db.mkdir(parents=True, exist_ok=True)
        # The context provider is private API, used the same way by the tests of PP0.
        env = coco.Environment(
            coco.Settings(db_path=state_db),
            name=str(state_db),
            context_provider=builder._context_provider,  # pyright: ignore[reportPrivateUsage]
        )
        try:
            app = coco.App(coco.AppConfig(name="minetl_extract", environment=env), extract_main, probe)
            app.update_blocking(full_reprocess=full_reprocess)
        finally:
            env.close()

    seen = {s.source_id for s in services.statuses}
    for source_id in source_ids:
        if source_id not in seen:  # a component that ended without saying how: never report that as success
            entry = next(p.entry for p in probes if p.entry.source_id == source_id)
            services.record(
                SourceStatus(
                    source_id=source_id,
                    connector_kind=entry.kind,
                    state=SourceState.FAILED,
                    reason_code="no_status",
                    detail="the component ended without recording a status",
                    attempted_at=now(),
                )
            )
    outcome = outcome_of(services.statuses)
    record = RunRecord(
        job=JOB,
        started_at=started,
        finished_at=now(),
        outcome=outcome,
        sources={
            s.source_id: Outcome.OK if s.state in (SourceState.OK, SourceState.UNCHANGED) else Outcome.FAILED
            for s in services.statuses
        },
        statuses=tuple(services.statuses),
        sampled=limit,
    )
    runs = out_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{stamp}.json").write_text(record.model_dump_json(indent=2) + "\n")
    return record
