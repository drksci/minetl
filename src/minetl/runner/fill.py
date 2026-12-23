"""`fill`: every source with a working adapter fetched in a fair order, unattended; one source's failure is its own.

There is no queue and no scheduler state. Each run works the order out again from the catalogue, each source's latest
snapshot and the run history: sources never fetched first, then the ones fetched longest ago; a source whose snapshot
is younger than its cadence is not asked at all; a source that keeps failing is tried less and less often. Each source
is decoded as soon as it has landed, in a work folder of its own, so a run that is killed keeps what it finished and
decoding holds one source in memory. Only one run works in a work folder at a time. Every attempt, good or bad, appends
one row to the run history (`contracts.RunRow`).

Publishers are asked side by side, so a slow one holds up only itself: one source at a time per host, `PARALLEL` hosts
at once, in the order above. A fetch is stopped at `SOURCE_CAP`; the pages it received are kept and the next attempt
goes on from them. Decoding, which takes the memory and the cores, is one source at a time.
"""

from __future__ import annotations

import asyncio
import fcntl
import json
import resource
import shutil
from collections import defaultdict
from collections.abc import Callable, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from minetl.contracts.records import RunRow
from minetl.core.errors import TransientError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.check import REASONS, classify
from minetl.landing.connector import adapter_of
from minetl.landing.land import SuspiciousDropError, land
from minetl.landing.ports import FetchMark, LastFetch, Raw, Snapshot
from minetl.landing.transport import Backoff, Limits
from minetl.runner.catalogue import Catalogue
from minetl.runner.run import run
from minetl.store.files import Files

CADENCE = {"daily": timedelta(days=1), "weekly": timedelta(days=7), "monthly": timedelta(days=30)}
# Stage A fills whole tables. Collections of files (`ckan`) and large single files join with their own fill level.
TABLE_KINDS = frozenset({"arcgis", "wfs", "file", "file_tables", "access"})
HISTORY = "runs.jsonl"
LOCK = "fill.lock"
PARALLEL = 4  # publishers asked at once
SOURCE_CAP = timedelta(minutes=45)  # one source's fetch, so a huge or hanging one gives up its place
HELD = "held: the fetch was far smaller than the last one; the last snapshot stays until the drop is accepted"
UNFILLED = ("failed", "held")  # an attempt that filled nothing: tried again, with backoff
CAPPED = "fetch: stopped at the time cap; the pages received are kept for the next attempt"
UNREAD = "the catalogue entry or the stored snapshot could not be read"
BY_WATERMARK = "nothing fetched: the publisher's watermark has not changed"


def history(work: Path) -> list[RunRow]:
    path = work / HISTORY
    if not path.is_file():
        return []
    rows: list[RunRow] = []
    for line in path.read_text().splitlines():
        try:
            rows.append(RunRow(**json.loads(line)))
        except (ValueError, TypeError):  # a line cut short by a run that was killed, or a blank one
            continue
    return rows


def _record(work: Path, row: RunRow) -> None:
    with (work / HISTORY).open("a+b") as f:
        if f.tell():
            f.seek(-1, 2)
            if f.read(1) != b"\n":  # end a line cut short, so this row is not lost with it
                f.write(b"\n")
        f.write((json.dumps(asdict(row), sort_keys=True) + "\n").encode())


@contextmanager
def _only_run(work: Path) -> Generator[bool]:
    """Whether this process got the work folder. The system drops the lock when its holder ends, however it ends."""
    work.mkdir(parents=True, exist_ok=True)
    with (work / LOCK).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def last_fetch(rows: Sequence[RunRow], source: str) -> LastFetch | None:
    """What the source's last real whole fetch saw, from its run rows. A row that fetched nothing does not count, so
    skipping never renews the age of the fetch; a lost or unreadable history only means one full fetch."""
    for row in reversed(rows):
        if row.source != source or row.kind != "run" or row.status not in ("ok", "unchanged"):
            continue
        try:
            mark = FetchMark(**(row.watermark or {}))
        except TypeError:
            continue
        if mark.is_fetched and row.snapshot_id:
            return LastFetch(row.snapshot_id, row.started_at, mark)
    return None


def next_try(rows: Sequence[RunRow], backoff: Backoff, cadence: timedelta) -> datetime | None:
    """When a source may be asked again, from its own history: after its cadence when the last run was good, and
    after a wait that doubles with each failure in a row (the circuit breaker) when it was not. None: now."""
    if not rows:
        return None
    last = rows[-1]
    ended = datetime.fromisoformat(last.ended_at)
    if last.status not in UNFILLED:
        return ended + cadence
    if last.message == CAPPED:  # it was still coming: the next run goes on from the pages it left
        return None
    failures = 0
    for row in reversed(rows):
        if row.status not in UNFILLED:
            break
        failures += 1
    if failures < backoff.breaker_after:
        return None
    wait = min(backoff.breaker_max_wait_s, 900.0 * 2 ** (failures - backoff.breaker_after))
    return ended + timedelta(seconds=wait)


def order(paces: Mapping[str, tuple[Backoff, timedelta]], rows: Sequence[RunRow], now: datetime) -> list[str]:
    """The sources due now: never fetched first, then least recently attempted. Stable, so a rerun gives the same."""
    by_source: dict[str, list[RunRow]] = {}
    for row in rows:
        if row.kind == "run":
            by_source.setdefault(row.source, []).append(row)
    due: list[tuple[str, str]] = []
    for source, (backoff, cadence) in paces.items():
        mine = by_source.get(source, [])
        when = next_try(mine, backoff, cadence)
        if when is None or when <= now:
            due.append((mine[-1].ended_at if mine else "", source))
    return [source for _, source in sorted(due)]


def _pace(catalogue: Catalogue, source: str) -> tuple[Backoff, timedelta] | None:
    """How often a source may be asked; None when it is not one this fills. An entry that cannot be read is due like
    any other, so that the attempt records why."""
    try:
        entry = catalogue.source(source).entry
        if entry.kind not in TABLE_KINDS:
            return None
        return Backoff.of(entry.options.get("backoff")), CADENCE.get(entry.cadence, CADENCE["weekly"])
    except Exception:
        return Backoff(), CADENCE["weekly"]


def _host(catalogue: Catalogue, source: str) -> str:
    """The server a source is asked of; the source itself when its entry names none that can be read."""
    try:
        return urlsplit(catalogue.source(source).entry.spec.url).netloc.lower() or source
    except Exception:
        return source


async def fill(
    store: Files,
    raw: Raw,
    work: Path,
    catalog_dir: Path,
    sources: Sequence[str],
    *,
    http: Callable[[Backoff], HttpClient],
    staging: ObjectStore,
    run_id: str,
    accept_drop: Sequence[str] = (),
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
    parallel: int = PARALLEL,
    cap: timedelta = SOURCE_CAP,
) -> list[RunRow] | None:
    """Fetch every due source and decode its tables. Returns the rows this run recorded, or None when another run
    holds the work folder."""
    with _only_run(work) as is_ours:
        if not is_ours:
            log("another fill is running; nothing done")
            return None
        catalogue = Catalogue(catalog_dir)
        paces = {s: pace for s in sources if (pace := _pace(catalogue, s)) is not None}
        recorded: list[RunRow] = []
        rows = history(work)
        slots = asyncio.Semaphore(parallel)
        hosts: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
        decoding = asyncio.Lock()  # also the one user of the store's open pack and of the engine

        async def attempt(source: str) -> None:
            started = now()
            previous: Snapshot | None = None
            snapshot: Snapshot | None = None
            failure: Exception | None = None
            row_count = 0
            stage = "source"
            is_capped = False
            marks: list[FetchMark] = []  # what the fetch saw, for the run row
            try:  # whatever goes wrong is this source's failure, recorded by class; the others go on
                async with hosts[_host(catalogue, source)], slots:
                    started = now()
                    plan = catalogue.source(source)
                    backoff = Backoff.of(plan.entry.options.get("backoff"))
                    previous = await raw.snapshot(source)
                    adapter = adapter_of(
                        plan.entry.spec,
                        http(backoff),
                        staging,
                        limits=Limits.of(plan.entry.options.get("limits")),
                        resume=work / "resume" / source,
                    )
                    stage = "fetch"
                    deadline = asyncio.timeout(cap.total_seconds())
                    try:
                        async with deadline:
                            snapshot = await land(
                                adapter,
                                raw,
                                accept_drop=source in accept_drop,
                                now=now,
                                last=last_fetch(rows, source),
                                on_mark=marks.append,
                            )
                    except TimeoutError:
                        is_capped = deadline.expired()
                        if is_capped:
                            raise TransientError(f"{source}: the fetch passed the time cap") from None
                        raise
                stage = "decode"
                async with decoding:
                    report = await run(
                        store,
                        raw,
                        work / "decode" / source,
                        catalog_dir,
                        [source],
                        stages=("tables",),
                        staging=staging,
                    )
                if report.failure is not None:
                    raise report.failure
                row_count = report.table_rows
            except Exception as exc:
                failure = exc
            await raw.discard(source)  # copies the decode made of bodies the store does not hold locally
            held = isinstance(failure, SuspiciousDropError)
            if snapshot is not None or held:  # the pages kept to resume a fetch are spent: the next one asks afresh
                shutil.rmtree(work / "resume" / source, ignore_errors=True)
            kind = classify(failure) if failure else None
            message = None
            if held:
                message = HELD
            elif is_capped:
                message = CAPPED
            elif kind:
                message = UNREAD if stage == "source" else f"{stage}: {REASONS[kind]}"
            elif marks and not marks[0].is_fetched:
                message = BY_WATERMARK
            unchanged = snapshot is not None and previous is not None and snapshot.snapshot_id == previous.snapshot_id
            row = RunRow(
                source=source,
                run=run_id,
                kind="run",
                started_at=started.isoformat(),
                ended_at=now().isoformat(),
                status="held" if held else "failed" if failure else "unchanged" if unchanged else "ok",
                error_class=kind.value if kind else None,
                message=message,
                unit_count=len(snapshot.units) if snapshot else 0,
                changed_unit_count=sum(1 for u in snapshot.units if u.status == "landed")
                if snapshot and not unchanged
                else 0,
                row_count=row_count,
                byte_count=sum(u.byte_count for u in snapshot.units) if snapshot else 0,
                peak_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                snapshot_id=snapshot.snapshot_id if snapshot else None,
                watermark=asdict(marks[0]) if marks else None,
            )
            _record(work, row)  # no await inside: rows of sources side by side never interleave
            recorded.append(row)
            detail = f" {row.error_class} ({stage})" if row.error_class else f" rows={row.row_count}"
            log(f"{source}: {row.status}{detail} units={row.unit_count} bytes={row.byte_count}")

        async with asyncio.TaskGroup() as group:  # the locks are first come, first served: the order holds
            for source in order(paces, rows, now()):
                group.create_task(attempt(source))
        return recorded


def status(work: Path, sources: Sequence[str]) -> list[str]:
    """One line a source from the run history: state, last good run, failures in a row. Counts only."""
    by_source: dict[str, list[RunRow]] = {}
    for row in history(work):
        by_source.setdefault(row.source, []).append(row)
    lines: list[str] = []
    done = 0
    for source in sources:
        rows = by_source.get(source, [])
        good = [r for r in rows if r.status not in UNFILLED]
        failing = 0
        for r in reversed(rows):
            if r.status not in UNFILLED:
                break
            failing += 1
        done += bool(good)
        state = "filled" if rows else "waiting"
        if failing:
            verb = "held" if rows[-1].status == "held" else "failing"
            state = f"{verb} x{failing} ({rows[-1].error_class})"
        last = good[-1].ended_at[:19] if good else "-"
        size = good[-1].byte_count if good else 0
        lines.append(f"{source}: {state} last_good={last} bytes={size}")
    total = len(sources)
    lines.append(f"filled {done} of {total} ({100 * done // total if total else 0}%)")
    return lines
