"""The fetch stage: every source with a working adapter fetched in a fair order; one source's failure is its own.

There is no queue and no scheduler state. Each pass works the order out again from the catalogue, each source's latest
snapshot and the run history: sources never fetched first, then the ones fetched longest ago; a source whose snapshot
is younger than its cadence is not asked at all; a source that keeps failing is tried less and less often. Each source
is decoded as soon as it has landed, in a work folder of its own, so a run that is killed keeps what it finished and
decoding holds one source in memory. Every attempt, good or bad, appends one row to the run history
(`contracts.RunRow`). The history and the lock that lets one run at a time work a store are files in the store's root
(`runlog`), never in the work folder, which holds only what can be made again.

Publishers are asked side by side, so a slow one holds up only itself: one source at a time per host, `PARALLEL` hosts
at once, in the order above. A fetch is stopped at `SOURCE_CAP`; the pages it received are kept and the next attempt
goes on from them. Decoding, which takes the memory and the cores, is one source at a time.

A collection, a source that is many files, is one more source: it waits until the source it is listed from is stored
and the facet its files are ordered by is built, and each attempt is a time slice of `SOURCE_CAP`. What a slice
fetched is committed; one that ends at the cap is due again at once. The run history also keeps which files failed, so
the next slices ask for those last.
"""

from __future__ import annotations

import asyncio
import fcntl
import resource
import shutil
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Collection, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, cast
from urllib.parse import urlsplit

from minetl.connectors.ports import Backoff
from minetl.connectors.registry import kinds, table_kinds
from minetl.contracts import UnitStatus, facet_prefix
from minetl.contracts.records import RunRow
from minetl.contracts.states import AttemptStage, BuildStage, RowKind, RunStatus
from minetl.contracts.types import ErrorClass
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.landing.check import REASONS, classify
from minetl.landing.collection import CollectionAdapter, collection_of
from minetl.landing.connector import ConnectorAdapter, adapter_of
from minetl.landing.land import Collected, SuspiciousDropError, land, land_collection
from minetl.landing.ports import FetchMark, LastFetch, Raw, ScratchFullError, Snapshot
from minetl.landing.quarantine import is_of_the_body, is_unreadable, quarantine, quarantined_count
from minetl.runner.catalogue import Catalogue, is_on_demand, waits_for
from minetl.runner.run import NoNetwork, run
from minetl.runner.runlog import history, record, store_root
from minetl.runner.selection import selection
from minetl.store.files import Files

CADENCE = {"daily": timedelta(days=1), "weekly": timedelta(days=7), "monthly": timedelta(days=30)}
LOCK = "fill.lock"
PARALLEL = 4  # publishers asked at once
SOURCE_CAP = timedelta(minutes=45)  # one source's fetch, so a huge or hanging one gives up its place
HELD = "held: the fetch was far smaller than the last one; the last snapshot stays until the drop is accepted"
UNFILLED = (RunStatus.FAILED, RunStatus.HELD)  # an attempt that filled nothing: tried again, with backoff
HOST_FAILURES = (ErrorClass.TRANSIENT, ErrorClass.REFUSED)  # the publisher did not give what was asked
CAPPED = "fetch: stopped at the time cap; the pages received are kept for the next attempt"
UNREAD = "the catalogue entry or the stored snapshot could not be read"
OVER_SCRATCH = "make the source a collection"  # the way out of the cap on what one fetch may hold
QUARANTINED = "quarantined, served but not readable: the last readable body, where there is one, stays current"
BY_WATERMARK = "nothing fetched: the publisher's watermark has not changed"


@contextmanager
def only_run(root: Path) -> Generator[bool]:
    """Whether this process got the store. The system drops the lock when its holder ends, however it ends."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / LOCK).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        yield True


def is_working(root: Path) -> bool:
    """Whether a run holds the store now. Nothing is written."""
    try:
        with (root / LOCK).open() as lock:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except FileNotFoundError:
        return False
    except BlockingIOError:
        return True
    return False


def last_fetch(rows: Sequence[RunRow], source: str) -> LastFetch | None:
    """What the source's last real whole fetch saw, from its run rows. A row that fetched nothing does not count, so
    skipping never renews the age of the fetch; a lost or unreadable history only means one full fetch."""
    for row in reversed(rows):
        if row.source != source or row.kind != RowKind.RUN or row.status not in (RunStatus.OK, RunStatus.UNCHANGED):
            continue
        try:
            mark = FetchMark(**(row.watermark or {}))
        except TypeError:
            continue
        if mark.is_fetched and row.snapshot_id:
            return LastFetch(row.snapshot_id, row.started_at, mark)
    return None


def counted(http: HttpClient | None) -> tuple[int, int]:
    """The requests a client sent and how many of them were retries, over every host it asked."""
    hosts = http.stats().values() if http else ()
    return sum(h.requests for h in hosts), sum(h.retries for h in hosts)


def rests_until(rows: Sequence[RunRow], source: str, backoff: Backoff, now: datetime) -> datetime | None:
    """Until when a source whose publisher keeps failing is left alone, for a command that asks it outside a run
    (`check`, `land`); None: it may be asked. Only a publisher's failure counts: `check` is how ours are looked at."""
    mine = [r for r in rows if r.source == source and r.kind == RowKind.RUN]
    if not mine or mine[-1].status != RunStatus.FAILED or mine[-1].error_class not in HOST_FAILURES:
        return None
    when = next_try(mine, backoff, timedelta())  # the cadence says nothing after a failure
    return when if when is not None and when > now else None


def note_failed_ask(
    root: Path, source: str, command: str, kind: str, http: HttpClient, started: datetime, ended: datetime
) -> None:
    """Put a publisher's failure seen by `command` on the history `run` counts from. Nothing else is recorded: a
    good sample fetched nothing, and must not put off the source's next fetch."""
    if kind not in HOST_FAILURES:
        return
    requests, retries = counted(http)
    row = RunRow(
        source=source,
        run=f"urn:minetl:run:{command}/{started:%Y-%m-%dt%H%M%Sz}",
        kind=RowKind.RUN,
        started_at=started.isoformat(),
        ended_at=ended.isoformat(),
        status=RunStatus.FAILED,
        error_class=kind,
        message=f"{AttemptStage.FETCH}: {REASONS[ErrorClass(kind)]}",
        request_count=requests,
        retry_count=retries,
    )
    record(root, row)


def _failed(rows: Sequence[RunRow], source: str) -> Generator[str]:
    """The files of a collection that failed, once for each slice they failed in."""
    for row in rows:
        if row.source == source:
            yield from row.failed_units


def next_try(rows: Sequence[RunRow], backoff: Backoff, cadence: timedelta) -> datetime | None:
    """When a source may be asked again, from its own history: after its cadence when the last run was good, and
    after a wait that doubles with each failure in a row (the circuit breaker) when it was not. None: now."""
    if not rows:
        return None
    last = rows[-1]
    ended = datetime.fromisoformat(last.ended_at)
    if last.message == CAPPED:  # it was still coming: the next run goes on from where it left off
        return None
    if last.status not in UNFILLED:
        return ended + cadence
    failures = 0
    for row in reversed(rows):
        if row.status not in UNFILLED:
            break
        failures += 1
    if failures < backoff.breaker_after:
        return None
    wait = min(backoff.breaker_max_wait_s, 900.0 * 2 ** (failures - backoff.breaker_after))
    return ended + timedelta(seconds=wait)


def order(
    paces: Mapping[str, tuple[Backoff, timedelta]],
    rows: Sequence[RunRow],
    now: datetime,
    after: Mapping[str, str] | None = None,
    force: Collection[str] = (),
) -> list[str]:
    """The sources due now: never fetched first, then least recently attempted. A source named in `after` comes after
    the one it names, when both are due. One named in `force` is due whatever its history. Stable, so a rerun gives
    the same."""
    by_source: dict[str, list[RunRow]] = {}
    for row in rows:
        if row.kind == RowKind.RUN:
            by_source.setdefault(row.source, []).append(row)
    due: list[tuple[str, str]] = []
    for source, (backoff, cadence) in paces.items():
        mine = by_source.get(source, [])
        when = next_try(mine, backoff, cadence)
        if when is None or when <= now or source in force:
            due.append((mine[-1].ended_at if mine else "", source))
    out = [source for _, source in sorted(due)]
    for source, first in (after or {}).items():
        if source in out and first in out and out.index(source) < out.index(first):
            out.remove(source)
            out.insert(out.index(first) + 1, source)
    return out


def listed(catalogue: Catalogue, source: str) -> CollectionAdapter | None:
    """The source as a collection, to read what its entry says; None when it is not one or cannot be read."""
    if catalogue.raw_entry(source).get("kind") in table_kinds():  # told apart without validating the entry
        return None
    none: Any = NoNetwork()
    try:
        return collection_of(catalogue.source(source).entry.spec, none, none)
    except Exception:
        return None


def is_filled(catalogue: Catalogue, source: str, kind: str) -> bool:
    """Whether `fill` fetches a source of this kind: as whole tables, or as a collection's files."""
    return kind in table_kinds() or (kind in kinds() and listed(catalogue, source) is not None)


def pace(entry: Mapping[str, Any]) -> tuple[Backoff, timedelta]:
    """How an entry says a source may be asked."""
    cadence = CADENCE.get(str(entry.get("cadence")), CADENCE["weekly"])
    try:
        return Backoff.of(cast("Mapping[str, Any] | None", entry.get("backoff"))), cadence
    except (TypeError, ValueError):
        return Backoff(), cadence


def _pace(catalogue: Catalogue, source: str) -> tuple[Backoff, timedelta] | None:
    """How often a source may be asked; None when it is not one this fills. An entry that cannot be read is due like
    any other, so that the attempt records why."""
    entry = catalogue.raw_entry(source)
    if is_on_demand(entry) or waits_for(entry) or (entry and not is_filled(catalogue, source, str(entry.get("kind")))):
        return None
    return pace(entry)


def _host(catalogue: Catalogue, source: str) -> str:
    """The server a source is asked of; the source itself when its entry names none that can be read."""
    try:
        return urlsplit(catalogue.source(source).entry.spec.url).netloc.lower() or source
    except Exception:
        return source


async def waiting_on(store: Files, raw: Raw, collection: CollectionAdapter) -> str | None:
    """What a collection cannot be listed or ordered without and is not stored yet."""
    listing, pick = collection.options.from_source, collection.options.select
    if await raw.snapshot(listing) is None:
        return listing
    if pick and not await store.list(facet_prefix(pick.near)):
        return f"the facet {pick.near}"
    return None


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
    accept: Collection[str] = (),
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
    parallel: int = PARALLEL,
    cap: timedelta = SOURCE_CAP,
    decoding: asyncio.Lock | None = None,
    then: Callable[[RunRow], Awaitable[None]] | None = None,
) -> list[RunRow]:
    """One pass: fetch every due source and decode its tables. Returns the rows it recorded. The caller holds the
    store (`only_run`). `decoding` is the one user of the store's open pack and of the engine; `then` is told each
    row once it is recorded, while other sources are still being fetched. A source named in `accept` is due, and a
    far smaller fetch of it is taken."""
    work.mkdir(parents=True, exist_ok=True)
    catalogue = Catalogue(catalog_dir)
    paces = {s: pace for s in sources if (pace := _pace(catalogue, s)) is not None}
    recorded: list[RunRow] = []
    root = store_root(store)
    rows = history(root)
    slots = asyncio.Semaphore(parallel)
    hosts: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
    decoding = decoding or asyncio.Lock()

    async def attempt(source: str, first: asyncio.Task[None] | None) -> None:
        if first is not None:  # a collection is listed from what that source's attempt stores and decodes
            await first
        started = now()
        previous: Snapshot | None = None
        snapshot: Snapshot | None = None
        failure: Exception | None = None
        row_count = 0
        stage = AttemptStage.SOURCE
        is_capped = False
        marks: list[FetchMark] = []  # what the fetch saw, for the run row
        collection: CollectionAdapter | None = None
        adapter: ConnectorAdapter | None = None  # of a table source
        slice_: Collected | None = None  # what this slice of a collection did
        failed_units: list[str] = []
        client: HttpClient | None = None  # this attempt's own, so its counts are the attempt's
        try:  # whatever goes wrong is this source's failure, recorded by class; the others go on
            async with hosts[_host(catalogue, source)], slots:
                started = now()
                plan = catalogue.source(source)
                backoff = plan.entry.backoff
                previous = await raw.snapshot(source)
                client = http(backoff)
                collection = collection_of(plan.entry.spec, client, staging, store)
                if collection is not None:
                    if on := await waiting_on(store, raw, collection):
                        log(f"{source}: waiting on {on}")
                        return
                    stage = AttemptStage.FETCH
                    slice_ = await land_collection(
                        collection,
                        raw,
                        select=await selection(store, collection, Counter(_failed(rows, source))),
                        deadline=now() + cap,
                        on_failure=failed_units.append,
                        now=now,
                        log=lambda line, source=source: log(f"{source}: {line}"),
                    )
                    is_capped = slice_.is_capped
                    snapshot = await raw.snapshot(source)
                    log(
                        f"{source}: listed={slice_.listed} held={slice_.held} todo={slice_.todo} "
                        f"declared_bytes={slice_.todo_bytes} errors={slice_.errors}"
                    )
                else:
                    if previous is not None and not any(r.source == source and r.kind == RowKind.RUN for r in rows):
                        stored = previous.fetched_at[:10]
                        log(f"{source}: stored {stored}, no fetch recorded: fetching it whole")
                    adapter = adapter_of(plan.entry.spec, client, staging, resume=work / "resume" / source)
                    stage = AttemptStage.FETCH
                    deadline = asyncio.timeout(cap.total_seconds())
                    try:
                        async with deadline:
                            snapshot = await land(
                                adapter,
                                raw,
                                accept_drop=source in accept,
                                now=now,
                                last=last_fetch(rows, source),
                                on_mark=marks.append,
                            )
                    except TimeoutError:
                        is_capped = deadline.expired()
                        if is_capped:
                            raise TransientError(f"{source}: the fetch passed the time cap") from None
                        raise
            stage = AttemptStage.DECODE
            async with decoding:
                decode = partial(run, store, raw, work / "decode" / source, catalog_dir, [source])
                decode = partial(decode, stages=(BuildStage.TABLES,), staging=staging)
                if adapter is not None and snapshot is not None and quarantined_count(snapshot):
                    # a reader since mended takes them back, without a fetch
                    snapshot = await quarantine(adapter, raw, snapshot, only_quarantined=True)
                    if is_unreadable(snapshot):
                        raise ChangedShapeError(f"{source}: none of the fetched bodies can be read")
                report = await decode()
                failed = report.failure
                if adapter is not None and snapshot is not None and failed is not None and is_of_the_body(failed):
                    judged = await quarantine(adapter, raw, snapshot)
                    is_changed, snapshot = judged.snapshot_id != snapshot.snapshot_id, judged
                    if is_changed and not is_unreadable(snapshot):
                        report = await decode()
            if report.failure is not None:
                raise report.failure
            row_count = report.table_rows
            if slice_ is not None:  # what it did fetch is kept and decoded; a host that stopped it is backed off
                why = slice_.stopped
                if not slice_.fetched:
                    why = why or next(
                        (k for k in (ErrorClass.REFUSED, ErrorClass.TRANSIENT) if k in slice_.errors), None
                    )
                if why:
                    stage = AttemptStage.FETCH
                    error = RefusedError if why == ErrorClass.REFUSED else TransientError
                    raise error(f"{source}: the host stopped answering")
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
        elif is_capped and (failure is None or slice_ is None):
            message = CAPPED
        elif isinstance(failure, ScratchFullError):  # our own words and a count of bytes, never the publisher's
            why = str(failure).removeprefix(f"{source}: ")
            message = f"{stage}: {why}; {OVER_SCRATCH}"
        elif kind:
            message = UNREAD if stage == AttemptStage.SOURCE else f"{stage}: {REASONS[kind]}"
        elif snapshot is not None and quarantined_count(snapshot):
            message = f"{quarantined_count(snapshot)} {QUARANTINED}"
        elif marks and not marks[0].is_fetched:
            message = BY_WATERMARK
        unchanged = snapshot is not None and previous is not None and snapshot.snapshot_id == previous.snapshot_id
        if slice_ is not None:  # a slice, not the whole listing: what it asked for and got
            unit_count, changed_unit_count = slice_.fetched + slice_.failed, slice_.fetched
            byte_count = slice_.byte_count
        else:
            units = snapshot.units if snapshot else ()
            unit_count = len({u.unit_id for u in units})  # a quarantined unit is recorded beside its kept body
            byte_count = sum(u.byte_count for u in (snapshot.stored if snapshot else ()))
            changed_unit_count = 0 if unchanged else sum(1 for u in units if u.status == UnitStatus.LANDED)
        request_count, retry_count = counted(client)
        row = RunRow(
            source=source,
            run=run_id,
            kind=RowKind.RUN,
            started_at=started.isoformat(),
            ended_at=now().isoformat(),
            status=RunStatus.HELD
            if held
            else RunStatus.FAILED
            if failure
            else RunStatus.UNCHANGED
            if unchanged and not is_capped
            else RunStatus.OK,
            error_class=kind.value if kind else None,
            message=message,
            unit_count=unit_count,
            held_unit_count=quarantined_count(snapshot) if snapshot else 0,
            changed_unit_count=changed_unit_count,
            row_count=row_count,
            byte_count=byte_count,
            peak_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            snapshot_id=snapshot.snapshot_id if snapshot else None,
            watermark=asdict(marks[0]) if marks else None,
            failed_units=tuple(failed_units),
            request_count=request_count,
            retry_count=retry_count,
        )
        record(root, row)  # no await inside: rows of sources side by side never interleave
        recorded.append(row)
        detail = f" {row.error_class} ({stage})" if row.error_class else f" rows={row.row_count}"
        log(f"{source}: {row.status}{detail} units={row.unit_count} bytes={row.byte_count}")
        if then is not None:
            await then(row)

    after = {s: c.options.from_source for s in paces if (c := listed(catalogue, s)) is not None}
    tasks: dict[str, asyncio.Task[None]] = {}
    async with asyncio.TaskGroup() as group:  # the locks are first come, first served: the order holds
        for source in order(paces, rows, now(), after, accept):
            tasks[source] = group.create_task(attempt(source, tasks.get(after.get(source, ""))))
    return recorded
