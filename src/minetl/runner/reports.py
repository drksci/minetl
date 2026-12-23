"""`reports`: every report's OCR Word file fetched once, its text extracted in the same pass, the file not kept.

There is no queue. Each run works it out again: what the metadata tables list, minus what the output already holds for
the same file id, size, modified time and extractor version. Reports nearest to known underground sites come first, then
the rest in a stable order, then those with no footprint.

A refused or unreachable file gets no row, so it is asked again; how often each has failed is noted in the work
folder, and such files go to the end of the list, fewest failures first, so a few dead ones at the head never hold up
the rest. Losing the note costs only repeated requests.

Each file's rows are written to a spool in the work folder as soon as they are read, so a stop at any moment loses at
most the file in flight. The spool is compacted into a new part of the `page` facet, never rewriting an older one (a
PROPOSED exception to NAMING.md section 2, where current parts are replaced per run). A newer extractor version adds
rows beside the old ones; a reader takes the highest `producer_version` of a `document_id`.
"""

from __future__ import annotations

import io
import json
import math
import resource
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq
import shapely

from minetl.contracts import facet_path, input_hash, sha256_hex, table_resource, tables_prefix
from minetl.contracts.records import RunRow
from minetl.core.arrow import parquet_bytes
from minetl.core.errors import RefusedError, TransientError, UpstreamError
from minetl.core.http import HttpClient
from minetl.core.ids import document_urn
from minetl.engine.stamp import stamp
from minetl.producers.docx_text import DOCX_TEXT, DocxError, docx_pages
from minetl.store.files import Files

PAGE = DOCX_TEXT.output("page")
PART_FILES = 1000  # report files in one part
STOP_REFUSED = 3  # refusals in a row: the host is refusing us, not one file
STOP_TRANSIENT = 5  # transient failures in a row: the server is down, so the next run tries
KM_PER_DEGREE = 111.2
MID_LATITUDE = 22.0  # Queensland: longitudes are shortened by its cosine before distances are taken

ROWS = pa.schema(
    [
        ("id", pa.string()),
        ("document_id", pa.string()),
        ("report_id", pa.string()),
        ("file_id", pa.string()),
        pa.field("word_page", pa.int32(), metadata={"description": "page as numbered in the publisher's Word file"}),
        ("text", pa.string()),
        ("text_missing", pa.string()),
        ("sha256", pa.string()),
        ("byte_count", pa.int64()),
        ("size_bytes", pa.int64()),
        ("modified_at", pa.string()),
        ("url", pa.string()),
        ("fetched_at", pa.string()),
    ]
)
_KEY = ("file_id", "size_bytes", "modified_at", "producer_version")


@dataclass(frozen=True)
class Wanted:
    report_id: str
    file_id: str
    size_bytes: int | None
    modified_at: str | None
    urls: tuple[str, ...]
    score_km: float  # distance to the nearest anchor plus the footprint's own half width; inf: no footprint

    @property
    def key(self) -> tuple[str, int | None, str | None, int]:
        return (self.file_id, self.size_bytes, self.modified_at, DOCX_TEXT.version)


@dataclass
class Result:
    listed: int = 0
    done: int = 0
    todo: int = 0
    todo_bytes: int = 0
    near_5_km: int = 0
    near_25_km: int = 0
    no_footprint: int = 0
    fetched: int = 0
    failed: int = 0
    byte_count: int = 0
    stopped: str | None = None
    errors: dict[str, int] = field(default_factory=lambda: {})

    def lines(self) -> list[str]:
        out = [
            f"listed={self.listed} done={self.done} todo={self.todo} declared_bytes={self.todo_bytes} "
            f"within_5km={self.near_5_km} within_25km={self.near_25_km} no_footprint={self.no_footprint}"
        ]
        if self.fetched or self.failed or self.stopped:
            out.append(
                f"fetched={self.fetched} failed={self.failed} bytes={self.byte_count} errors={self.errors}"
                + (f" stopped={self.stopped}" if self.stopped else "")
            )
        return out


async def _read(store: Files, path: str, columns: Sequence[str] | None = None) -> pa.Table:
    local = store.local_path(path)
    source: Any = local or io.BytesIO(await store.read(path))
    return pq.read_table(source, columns=list(columns) if columns else None)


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


async def work_list(store: Files, source: str, near: Sequence[Path]) -> list[Wanted]:
    """Every OCR file the metadata tables list, in the order it is to be fetched."""
    paths: dict[str, list[str]] = {}
    for path in await store.list(tables_prefix(source)):
        if path.endswith(".parquet"):
            paths.setdefault(table_resource(path), []).append(path)
    if not {"documents", "document_files"} <= set(paths):
        raise ValueError(f"{source}: its tables are not decoded yet")
    docs: dict[str, tuple[str, Any]] = {}
    for path in paths["documents"]:
        for row in (await _read(store, path, ("urn", "native_id", "bbox"))).to_pylist():
            docs[row["urn"]] = (row["native_id"], row["bbox"])
    order = list(docs)
    score = dict(zip(order, scores([docs[u][1] for u in order], anchor_points(near)), strict=True))
    out: list[Wanted] = []
    columns = ("document_urn", "file_id", "format", "size_bytes", "modified_at", "urls")
    for path in paths["document_files"]:
        files = await _read(store, path, columns)
        for row in files.filter(pc.field("format") == "docx").to_pylist():  # of about a million files
            if row["urls"]:
                report, _ = docs[row["document_urn"]]
                out.append(
                    Wanted(
                        report,
                        row["file_id"],
                        row["size_bytes"],
                        row["modified_at"],
                        tuple(row["urls"]),
                        round(score[row["document_urn"]], 1),
                    )
                )
    return sorted(out, key=lambda w: (w.score_km, w.report_id, w.file_id))


class Pages:
    """The `page` parts of one source and the spool of rows not yet in a part."""

    def __init__(self, store: Files, work: Path, source: str) -> None:
        self.store, self.source = store, source
        self.spool = work / "spool" / "page" / source

    async def _parts(self) -> list[str]:
        folder = facet_path(PAGE.name, self.source, 0).rsplit("/", 1)[0]
        return [p for p in await self.store.list(folder) if p.endswith(".parquet")]

    async def _published(self) -> set[tuple[Any, ...]]:
        keys: set[tuple[Any, ...]] = set()
        for path in await self._parts():
            table = await _read(self.store, path, _KEY)
            keys.update(zip(*(table[c].to_pylist() for c in _KEY), strict=True))
        return keys

    def _spooled(self) -> dict[Path, tuple[Any, ...]]:
        out: dict[Path, tuple[Any, ...]] = {}
        for path in sorted(self.spool.glob("*.parquet")):
            first = pq.read_table(path, columns=list(_KEY)).slice(0, 1).to_pylist()[0]
            out[path] = tuple(first[c] for c in _KEY)
        return out

    async def done(self) -> set[tuple[Any, ...]]:
        return await self._published() | set(self._spooled().values())

    def put(self, file_id: str, table: pa.Table) -> None:
        self.spool.mkdir(parents=True, exist_ok=True)
        tmp = self.spool / f".{file_id}.tmp"
        tmp.write_bytes(parquet_bytes(table, {}))
        tmp.replace(self.spool / f"{file_id}.parquet")

    async def compact(self) -> None:
        """The spool into one new part. A file already in a part (a stop between writing it and clearing the spool)
        is dropped, not written twice."""
        spooled = self._spooled()
        if not spooled:
            return
        published = await self._published()
        fresh = [p for p, key in spooled.items() if key not in published]
        if fresh:
            table = pa.concat_tables([pq.read_table(p) for p in fresh])
            taken = [int(p.rsplit("-", 1)[1].split(".")[0]) for p in await self._parts()]
            path = facet_path(PAGE.name, self.source, max(taken, default=-1) + 1)
            await self.store.write(path, parquet_bytes(table, {"minetl.producer": DOCX_TEXT.id}))
        for path in spooled:
            path.unlink()


class Attempts:
    """How often each file has failed without leaving a row."""

    def __init__(self, work: Path, source: str) -> None:
        self.path = work / "failures" / f"{source}.json"
        self.counts: dict[str, int] = json.loads(self.path.read_text()) if self.path.is_file() else {}

    def failed(self, file_id: str) -> None:
        self.counts[file_id] = self.counts.get(file_id, 0) + 1
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.counts, sort_keys=True))
        tmp.replace(self.path)


def page_table(
    source: str, licence: str | None, wanted: Wanted, url: str, body: bytes | None, missing: str | None, at: str
) -> pa.Table:
    """The rows of one file: a row for each page the Word file numbers, or one that says why there is no text."""
    document = str(document_urn(source, wanted.report_id, wanted.file_id))
    digest = sha256_hex(body) if body is not None else None
    pages: list[tuple[int | None, str | None]] = [(None, None)]
    if body is not None and missing is None:
        try:
            pages = list(docx_pages(body)) or [(None, "")]
        except DocxError:
            missing = "invalid"
    rows = [
        {
            "id": document if page is None else f"{document}/w{page}",
            "document_id": document,
            "report_id": wanted.report_id,
            "file_id": wanted.file_id,
            "word_page": page,
            "text": text,
            "text_missing": missing,
            "sha256": digest,
            "byte_count": None if body is None else len(body),
            "size_bytes": wanted.size_bytes,
            "modified_at": wanted.modified_at,
            "url": url,
            "fetched_at": at,
        }
        for page, text in pages
    ]
    stamped, _ = stamp(
        pa.Table.from_pylist(rows, schema=ROWS),
        PAGE,
        producer=DOCX_TEXT.id,
        producer_version=DOCX_TEXT.version,
        input_hash=input_hash({"docx": digest or ""}, {}),
        source=source,
        licence=licence,
    )
    return stamped


async def extract_reports(
    store: Files,
    work: Path,
    source: str,
    http: HttpClient,
    *,
    licence: str | None,
    near: Sequence[Path] = (),
    limit: int | None = None,
    dry_run: bool = False,
    max_bytes: int | None = None,
    only: frozenset[str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
) -> Result:
    """Fetch and extract what is wanted and not yet done, one file at a time. `only` restricts it to some file ids."""
    output = Pages(store, work, source)
    listed = [w for w in await work_list(store, source, near) if only is None or w.file_id in only]
    done = await output.done()
    attempts = Attempts(work, source)
    todo = sorted((w for w in listed if w.key not in done), key=lambda w: attempts.counts.get(w.file_id, 0))  # stable
    result = Result(
        listed=len(listed),
        done=len(listed) - len(todo),
        todo=len(todo),
        todo_bytes=sum(w.size_bytes or 0 for w in todo),
        near_5_km=sum(w.score_km <= 5 for w in todo),
        near_25_km=sum(w.score_km <= 25 for w in todo),
        no_footprint=sum(math.isinf(w.score_km) for w in todo),
    )
    if dry_run:
        return result
    started, cpu, clock = now(), time.process_time(), time.monotonic()
    refused = transient = since_part = 0
    try:
        for wanted in todo[: limit if limit is not None else len(todo)]:
            url, body, missing = wanted.urls[0], None, None
            try:
                reply = http.get(url, alternates=wanted.urls[1:], max_bytes=max_bytes)
                url, body = reply.headers.get("x-minetl-url", url), reply.body
                refused = transient = 0
            except RefusedError:
                attempts.failed(wanted.file_id)
                refused += 1
                result.errors["refused"] = result.errors.get("refused", 0) + 1
                result.failed += 1
                if refused >= STOP_REFUSED:
                    result.stopped = "refused"
                    break
                continue
            except TransientError:
                attempts.failed(wanted.file_id)
                transient += 1
                result.errors["transient"] = result.errors.get("transient", 0) + 1
                result.failed += 1
                if transient >= STOP_TRANSIENT:
                    result.stopped = "transient"
                    break
                continue
            except UpstreamError:  # this file is gone or too large: recorded, and not asked for again until it changes
                missing = "error"
            table = page_table(source, licence, wanted, url, body, missing, now().astimezone(UTC).isoformat())
            output.put(wanted.file_id, table)
            why = table["text_missing"][0].as_py()
            if why:
                result.errors[why] = result.errors.get(why, 0) + 1
                result.failed += 1
            else:
                result.fetched += 1
            result.byte_count += len(body or b"")
            since_part += 1
            if since_part >= PART_FILES:
                await output.compact()
                since_part = 0
            if (result.fetched + result.failed) % 100 == 0:
                log(f"{result.fetched + result.failed}/{len(todo)} seconds={time.monotonic() - clock:.0f}")
    finally:
        await output.compact()
        row = RunRow(
            source=source,
            run=f"urn:minetl:run:reports/{started.strftime('%Y-%m-%dt%H%M%Sz')}",
            kind="run",
            started_at=started.isoformat(),
            ended_at=now().isoformat(),
            status="failed" if result.stopped else "ok",
            error_class=result.stopped,
            unit_count=result.fetched + result.failed,
            changed_unit_count=result.fetched,
            byte_count=result.byte_count,
            cpu_seconds=round(time.process_time() - cpu, 3),
            peak_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
        )
        work.mkdir(parents=True, exist_ok=True)
        with (work / "runs.jsonl").open("a") as f:
            f.write(json.dumps(asdict(row), sort_keys=True) + "\n")
    return result
