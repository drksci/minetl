"""`reports`: a collection of report files landed as served, batch by batch, and decoded in the same pass.

There is no queue. Each run works it out again: what the listing source's tables name, minus what the collection's
snapshots already hold with the same change marker. The order and the selection are parameters of the run, not of the
data: reports nearest to known underground sites first (`--near`), only those within a distance (`--within-km`), only
so many files (`--limit`). Without `--near` the order is by report id. The run history records the selection.

A refused or unreachable file is left out of its batch, so it is asked again; how often each has failed is noted in the
work folder, and such files go to the end of the list, fewest failures first, so a few dead ones at the head never hold
up the rest. Losing the note costs only repeated requests.
"""

from __future__ import annotations

import io
import json
import math
import resource
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow.parquet as pq
import shapely

from minetl.contracts import table_resource, tables_prefix
from minetl.contracts.records import RunRow
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.collection import collection_of
from minetl.landing.land import BATCH_BYTES, Collected, land_collection
from minetl.landing.ports import FetchUnit
from minetl.landing.raw import StoreRaw
from minetl.runner.catalogue import Catalogue
from minetl.runner.run import run
from minetl.store.files import Files

KM_PER_DEGREE = 111.2
MID_LATITUDE = 22.0  # Queensland: longitudes are shortened by its cosine before distances are taken


@dataclass
class Result:
    collected: Collected
    rows: int = 0  # rows of the collection's tables
    decode_error: str | None = None

    @property
    def is_ok(self) -> bool:
        return not (self.collected.stopped or self.decode_error)

    def lines(self) -> list[str]:
        c = self.collected
        out = [f"listed={c.listed} held={c.held} todo={c.todo} declared_bytes={c.todo_bytes}"]
        if c.fetched or c.failed or c.stopped:
            out.append(
                f"fetched={c.fetched} failed={c.failed} bytes={c.byte_count} snapshots={c.snapshot_count} "
                f"rows={self.rows} errors={c.errors}" + (f" stopped={c.stopped}" if c.stopped else "")
            )
        if self.decode_error:
            out.append(f"decode failed: {self.decode_error}")
        return out


def anchor_points(paths: Sequence[Path]) -> list[tuple[float, float]]:
    """(lon, lat) of known underground workings, from any Parquet with `geometry_wkb` or with `lon` and `lat`; where a
    file also has `depth_m`, only rows that record a depth count."""
    points: list[tuple[float, float]] = []
    for path in paths:
        names = pq.read_schema(path).names
        if "geometry_wkb" in names:
            wkb = pq.read_table(path, columns=["geometry_wkb"])["geometry_wkb"].drop_null().to_numpy(False)
            pts = shapely.point_on_surface(shapely.from_wkb(wkb))
            points += [(float(x), float(y)) for x, y in shapely.get_coordinates(pts)]
            continue
        depth = ["depth_m"] if "depth_m" in names else []
        for row in pq.read_table(path, columns=["lon", "lat", *depth]).to_pylist():
            if row["lon"] is not None and row["lat"] is not None and (not depth or (row["depth_m"] or 0) > 0):
                points.append((row["lon"], row["lat"]))
    return points


def scores(boxes: Sequence[Sequence[float] | None], points: Sequence[tuple[float, float]]) -> list[float]:
    """For each footprint: km to the nearest point plus half its diagonal, so a report about one mine comes before
    one whose footprint is half the state and only happens to cover it. No footprint: inf. No points: 0."""
    out = [math.inf] * len(boxes)
    have = [i for i, b in enumerate(boxes) if b]
    if not have:
        return out
    if not points:
        return [0.0 if b else math.inf for b in boxes]
    k = math.cos(math.radians(MID_LATITUDE))
    corners = [b for b in boxes if b]
    shapes = [shapely.box(x0 * k, y0, x1 * k, y1) for x0, y0, x1, y1 in corners]
    tree = shapely.STRtree(shapely.points([(x * k, y) for x, y in points]))
    nearest: Any = cast("Any", tree).query_nearest(shapes, return_distance=True, all_matches=False)
    found, degrees = cast("list[int]", nearest[0][0].tolist()), cast("list[float]", nearest[1].tolist())
    for n, d in zip(found, degrees, strict=True):
        x0, y0, x1, y1 = corners[n]
        out[have[n]] = (d + math.hypot((x1 - x0) * k, y1 - y0) / 2) * KM_PER_DEGREE
    return out


async def report_scores(store: Files, source: str, near: Sequence[Path]) -> dict[str, float]:
    """Report id -> score, from the footprints in the listing source's `documents` table."""
    boxes: dict[str, Any] = {}
    for path in await store.list(tables_prefix(source)):
        if path.endswith(".parquet") and table_resource(path) == "documents":
            local = store.local_path(path)
            read: Any = local or io.BytesIO(await store.read(path))
            for row in pq.read_table(read, columns=["native_id", "bbox"]).to_pylist():
                boxes[row["native_id"]] = row["bbox"]
    return dict(zip(boxes, scores(list(boxes.values()), anchor_points(near)), strict=True))


class Attempts:
    """How often each file has failed."""

    def __init__(self, work: Path, source: str) -> None:
        self.path = work / "failures" / f"{source}.json"
        self.counts: dict[str, int] = json.loads(self.path.read_text()) if self.path.is_file() else {}

    def failed(self, unit_id: str) -> None:
        self.counts[unit_id] = self.counts.get(unit_id, 0) + 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.counts, sort_keys=True))
        tmp.replace(self.path)


async def extract_reports(
    store: Files,
    work: Path,
    catalog_dir: Path,
    source: str,
    http: HttpClient,
    *,
    staging: ObjectStore,
    near: Sequence[Path] = (),
    within_km: float | None = None,
    limit: int | None = None,
    dry_run: bool = False,
    batch_bytes: int = BATCH_BYTES,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
) -> Result:
    """Land what is listed, selected and not yet held, then decode every batch that has no table part yet."""
    if within_km is not None and not near:
        raise ValueError("a distance needs sites to measure from (`near`)")
    plan = Catalogue(catalog_dir).source(source)
    collection = collection_of(plan.entry.spec, http, staging, store)
    if collection is None:
        raise ValueError(f"{source} is not a collection of files")
    score = await report_scores(store, collection.from_source, near)
    attempts = Attempts(work, source)

    def select(units: list[FetchUnit]) -> list[FetchUnit]:
        def key(u: FetchUnit) -> tuple[int, float, str, str]:
            report = u.record or ""
            return (attempts.counts.get(u.unit_id, 0), score[report] if near else 0.0, report, u.unit_id)

        kept = [u for u in units if within_km is None or score[u.record or ""] <= within_km]
        return sorted(kept, key=key)

    raw = StoreRaw(store, work / "scratch")
    started, cpu = now(), time.process_time()
    collected = await land_collection(
        collection,
        raw,
        select=select,
        limit=limit,
        dry_run=dry_run,
        batch_bytes=batch_bytes,
        on_failure=attempts.failed,
        now=now,
        log=log,
    )
    result = Result(collected)
    if dry_run:
        return result
    decoded = await run(store, raw, work / "decode", catalog_dir, [source], stages=("tables",), log=log)
    result.rows, result.decode_error = decoded.table_rows, decoded.error
    selection = f"near={[p.name for p in near]} within_km={within_km} limit={limit}"
    row = RunRow(
        source=source,
        run=f"urn:minetl:run:reports/{started.strftime('%Y-%m-%dt%H%M%Sz')}",
        kind="run",
        started_at=started.isoformat(),
        ended_at=now().isoformat(),
        status="ok" if result.is_ok else "failed",
        error_class=collected.stopped or ("invalid" if result.decode_error else None),
        message=selection,
        unit_count=collected.fetched + collected.failed,
        changed_unit_count=collected.fetched,
        row_count=result.rows,
        byte_count=collected.byte_count,
        cpu_seconds=round(time.process_time() - cpu, 3),
        peak_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
    work.mkdir(parents=True, exist_ok=True)
    with (work / "runs.jsonl").open("a") as f:
        f.write(json.dumps(asdict(row), sort_keys=True) + "\n")
    return result
