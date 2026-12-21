"""Extraction of a source into the `source/` layer: a memoised CocoIndex component per source (D116, SPEC-PIPELINE 4.2).

One component per source at `/extract/<source_id>`:

1. **Probe** (the memo state): a cheap request says whether the upstream changed. A strong fingerprint is fresh
   when equal; a weak one is fresh when equal *and* in the same cadence period, so a weekly source is fetched
   once a week even if its count never moves, and a rerun the same day fetches nothing.
2. **Fetch** (the memoised function), only when the probe is not fresh: page the connector, build the table,
   run the admission checks, and only then declare `source/<source_id>/data.parquet`.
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
from cocoindex.connectors import localfs

from minetl.checks.admission import AdmissionInputs, breaches, code_of, run_admission
from minetl.connectors.arcgis import ArcgisConfig, ArcgisConnector
from minetl.connectors.pagecache import DirPageCache
from minetl.connectors.ports import Probe
from minetl.core.errors import ChangedShapeError, MinetlError, QuarantinedError, RefusedError, TransientError
from minetl.core.http import HostStats, HttpClient
from minetl.core.ids import Kind, Urn
from minetl.core.status import Level, Outcome, RunRecord, SourceState, SourceStatus
from minetl.sources.arcgis_table import GEOMETRY_X, GEOMETRY_Y, arrow_schema, build_table, parquet_bytes
from minetl.sources.catalogue import BBox, SourceEntry, country_bbox, load_entry

EXTRACT_VERSION = 1  # bump on any behaviour change here: `version=` replaces source fingerprinting (SPEC-PIPELINE 4.1)
SOURCE_LAYER = "source"
SUPPORTED_KINDS = frozenset({"arcgis"})
JOB = Urn(kind=Kind.JOB, id="ingest")


@dataclass
class Services:
    """Everything outside the component, passed in once (ports and adapters; tests pass fakes)."""

    http: HttpClient
    out_dir: Path
    catalog_dir: Path
    run_id: str
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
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


def last_good(out_dir: Path, source_id: str) -> Path:
    return out_dir / SOURCE_LAYER / source_id / "data.parquet"


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class SourceProbe:
    """Memo key = identity (entry, version); memo state = freshness. Holds the connector the fetch then reuses."""

    def __init__(self, entry: SourceEntry, services: Services) -> None:
        if entry.kind not in SUPPORTED_KINDS:
            raise ChangedShapeError(f"{entry.source_id}: connector kind {entry.kind!r} is not built yet")
        self.entry = entry
        self.services = services
        self.connector: ArcgisConnector | None = None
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
            "etag": self.connector.etag if self.connector else None,
            "digest": self.connector.digest if self.connector else None,
        }
        fresh = (
            prev is not None
            and prev.get("fingerprint") == probe.fingerprint
            and (probe.strong or prev.get("period") == period)
        )
        if fresh:
            existing = last_good(self.services.out_dir, self.entry.source_id)
            rows = pq.ParquetFile(existing).metadata.num_rows if existing.exists() else None
            self.services.record(
                self.status(
                    SourceState.UNCHANGED,
                    rows=rows,
                    content_sha256=file_sha256(existing) if existing.exists() else None,
                    changed=False,
                    detail="probe fresh",
                )
            )
        return coco.MemoStateOutcome(state=state, memo_valid=fresh)

    def observe(self, prev: dict[str, Any] | None = None) -> tuple[Probe, str]:
        """Probe once per run: the memo state and the fetch share the answer (and the connector's cached layer)."""
        if self._observed is None:
            self._observed = self._probe(prev)
        return self._observed

    def _probe(self, prev: dict[str, Any] | None) -> tuple[Probe, str]:
        self.started = time.monotonic()
        self.stats0 = _totals(self.services.http.stats())
        entry = self.entry
        config = ArcgisConfig(url=entry.url, page_size=entry.page_size, out_sr=entry.epsg)
        self.connector = ArcgisConnector(
            config,
            self.services.http,
            known_etag=prev.get("etag") if prev else None,
            known_digest=prev.get("digest") if prev else None,
        )
        probe = self.connector.probe()
        self.fingerprint = probe.fingerprint
        return probe, cadence_period(entry.cadence, self.services.now())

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
    """The result of one fetch, before it is declared."""

    status: SourceStatus
    data: bytes | None  # None when quarantined


def _previous(path: Path) -> tuple[int | None, dict[str, str] | None]:
    if not path.exists():
        return None, None
    parquet = pq.ParquetFile(path)
    return parquet.metadata.num_rows, {f.name: str(f.type) for f in parquet.schema_arrow}


def _in_box_share(table: pa.Table, box: BBox) -> float | None:
    if GEOMETRY_X not in table.column_names or table.num_rows == 0:
        return None
    lon0, lat0, lon1, lat1 = box
    xs = cast("list[float | None]", table[GEOMETRY_X].to_pylist())
    ys = cast("list[float | None]", table[GEOMETRY_Y].to_pylist())
    inside = sum(
        1
        for x, y in zip(xs, ys, strict=True)
        if x is not None and y is not None and lon0 <= x <= lon1 and lat0 <= y <= lat1
    )
    return inside / table.num_rows


def fetch_and_check(probe: SourceProbe) -> Candidate:
    """Blocking: page the layer, build the table, run the admission checks. Called in a worker thread."""
    services, entry = probe.services, probe.entry
    probe.observe()  # the memo state normally has; on a first run CocoIndex may run the function first
    connector = probe.connector
    if connector is None:
        raise AssertionError("observe() builds the connector")
    layer = connector.layer()
    reported = connector.count()
    key = hashlib.sha256((probe.fingerprint or "").encode()).hexdigest()[:12]
    cache = DirPageCache(services.out_dir / "_partial" / entry.source_id / key)
    connector.cache = cache
    bodies = [page.body for page in connector.pages()]
    table = build_table(layer, bodies)

    existing = last_good(services.out_dir, entry.source_id)
    previous_rows, previous_columns = _previous(existing)
    native = table[entry.native_id] if entry.native_id in table.column_names else None
    oid = table[layer.object_id_field]
    box = country_bbox(services.catalog_dir, entry.country)
    inputs = AdmissionInputs(
        source_id=entry.source_id,
        rows=table.num_rows,
        reported_rows=reported,
        previous_rows=previous_rows,
        rows_without_native_id=table.num_rows if native is None else int(native.null_count),
        duplicate_native_ids=table.num_rows - len(set(cast("list[int]", oid.to_pylist()))),
        in_bbox_share=_in_box_share(table, box) if box else None,
        columns={f.name: str(f.type) for f in table.schema},
        previous_columns=previous_columns,
        max_row_drop=entry.max_row_drop,
        min_in_bbox=entry.min_in_bbox,
        count_mismatch_reason=entry.count_mismatch_reason,
    )
    findings = run_admission(inputs)
    failed = breaches(findings)
    new_fields = tuple(sorted(set(inputs.columns) - set(previous_columns or inputs.columns)))
    common: dict[str, Any] = {
        "rows": table.num_rows,
        "rows_previous": previous_rows,
        "reported_rows": reported,
        "fields": len(arrow_schema(layer)),
        "new_fields": new_fields,
        "findings": tuple(f for f in findings if f.level is not Level.PASS),
    }
    metadata = {
        "minetl.source_id": entry.source_id,
        "minetl.layer_url": entry.url,
        "minetl.native_id": entry.native_id,
        "minetl.crs": entry.crs or "",
    }
    data = parquet_bytes(table, metadata)
    sha = hashlib.sha256(data).hexdigest()
    if failed:
        _quarantine(services, entry.source_id, data, inputs, findings)
        first = failed[0]
        return Candidate(
            probe.status(
                SourceState.QUARANTINED, code=code_of(first), detail=first.message, content_sha256=sha, **common
            ),
            None,
        )
    changed = not existing.exists() or file_sha256(existing) != sha
    cache.clear()
    state = SourceState.OK if changed else SourceState.UNCHANGED
    detail = "" if changed else "fetched, identical to the last good file"
    return Candidate(
        probe.status(state, detail=detail, content_sha256=sha, changed=changed, **common),
        data,
    )


def _quarantine(services: Services, source_id: str, data: bytes, inputs: AdmissionInputs, findings: list[Any]) -> None:
    """The candidate and a report go aside; `source/` is untouched, so the last good data stays."""
    folder = services.out_dir / "quarantine" / source_id / services.run_id
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "data.parquet").write_bytes(data)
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
    target.declare_file(
        filename=Path(probe.entry.source_id) / "data.parquet", content=candidate.data, create_parent_dirs=True
    )


@coco.fn
async def extract_main(probes: list[SourceProbe]) -> None:
    target = await localfs.mount_dir_target(SOURCE_DIR)
    for probe in probes:
        await coco.mount(coco.component_subpath("extract", probe.entry.source_id), extract_source, probe, target)


def outcome_of(statuses: list[SourceStatus]) -> Outcome:
    """`failed` when more than half the sources did not end well (a fault on our side), `degraded` when any did not."""
    bad = [s for s in statuses if s.state in (SourceState.FAILED, SourceState.QUARANTINED)]
    if not bad:
        return Outcome.OK
    return Outcome.FAILED if len(bad) * 2 > len(statuses) else Outcome.DEGRADED


def run_extract(
    *,
    out_dir: Path,
    catalog_dir: Path,
    source_ids: list[str],
    http: HttpClient,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    full_reprocess: bool = False,
) -> RunRecord:
    """Extract the named sources into `<out_dir>/source/<id>/`, write `<out_dir>/runs/<run>.json`, return the record."""
    started = now()
    stamp = started.strftime("%Y-%m-%dt%H%M%Sz")
    services = Services(http=http, out_dir=out_dir, catalog_dir=catalog_dir, run_id=stamp, now=now)
    probes = [SourceProbe(load_entry(catalog_dir, source_id), services) for source_id in source_ids]

    builder = coco.EnvironmentBuilder()
    builder.provide(SERVICES, services)
    builder.provide(SOURCE_DIR, out_dir / SOURCE_LAYER)
    state_db = out_dir / "state" / "ingest"
    state_db.mkdir(parents=True, exist_ok=True)
    # The context provider is private API, used the same way by the tests of PP0.
    env = coco.Environment(
        coco.Settings(db_path=state_db),
        name=str(state_db),
        context_provider=builder._context_provider,  # pyright: ignore[reportPrivateUsage]
    )
    try:
        app = coco.App(coco.AppConfig(name="minetl_extract", environment=env), extract_main, probes)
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
    )
    runs = out_dir / "runs"
    runs.mkdir(parents=True, exist_ok=True)
    (runs / f"{stamp}.json").write_text(record.model_dump_json(indent=2) + "\n")
    return record
