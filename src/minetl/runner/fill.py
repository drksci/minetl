"""The fetch stage: every source with a working adapter fetched in a fair order; one source's failure is its own.

There is no queue and no scheduler state. Each pass works the order out again from the catalogue, each source's latest
snapshot and the run history: sources never fetched first, then the ones fetched longest ago; a source whose snapshot
is younger than its cadence is not asked at all; one that failed or is held waits a day, then longer. Each source
is decoded as soon as it has landed, in a work folder of its own, so a run that is killed keeps what it finished and
decoding holds one source in memory. Every attempt, good or bad, appends one row to the run history
(`contracts.RunRow`). The history and the lock that lets one run at a time work a store are files in the store's root
(`runlog`), never in the work folder, which holds only what can be made again.

Publishers are asked side by side, so a slow one holds up only itself: one source at a time per host, `PARALLEL` hosts
at once, in the order above. A host that failed too often in the last day, or that named a time to come back, is not
asked (`probe`): its sources stay due, with no row, since nothing was tried. A fetch is stopped at `SOURCE_CAP`; the
pages it received are kept and the next attempt goes on from them. Decoding, which takes the memory and the cores, is
one source at a time.

A collection, a source that is many files, is one more source: it waits until the source it is listed from is stored
and the facet its files are ordered by is built, and each attempt is a time slice of `SOURCE_CAP`. What a slice
fetched is committed; one that ends at the cap is due again at once. The run history also keeps which files failed, so
the next slices ask for those last.
"""

from __future__ import annotations

import asyncio
import fcntl
import inspect
import resource
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Collection, Generator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime, timedelta
from functools import cache, partial
from pathlib import Path
from typing import Any, cast

from minetl.connectors.ports import ALWAYS, ONCE, Backoff, period_of
from minetl.connectors.registry import kinds, registered, table_kinds
from minetl.contracts import UnitStatus, facet_prefix, sha256_hex
from minetl.contracts.records import RunRow
from minetl.contracts.states import AttemptStage, BuildStage, RowKind, RunStatus
from minetl.contracts.types import ErrorClass
from minetl.core.errors import ChangedShapeError, TransientError
from minetl.core.http import HttpClient
from minetl.core.objects import ObjectStore
from minetl.engine.fetch import driver, forget, is_recorded, last_received
from minetl.landing.check import REASONS, classify
from minetl.landing.collection import CollectionAdapter, collection_of
from minetl.landing.connector import ConnectorAdapter, RowsRefusedError, adapter_of
from minetl.landing.land import (
    Collected,
    HeldError,
    LicenceChangedError,
    ShortFetchError,
    SuspiciousDropError,
    land,
    land_collection,
)
from minetl.landing.ports import DamagedStoreError, FetchMark, LastFetch, Raw, ScratchFullError, Snapshot
from minetl.landing.quarantine import is_of_the_body, is_unreadable, quarantine, quarantined_count, why_unreadable
from minetl.runner.catalogue import Catalogue, SourcePlan, is_on_demand, waits_for
from minetl.runner.probe import HostRestingError, host_of, note_attempt, refuse_resting
from minetl.runner.run import NoNetwork, run
from minetl.runner.runlog import HISTORY, history, record, store_root
from minetl.runner.selection import selection
from minetl.sources.catalogue import entry_hash
from minetl.store.files import Files

LOCK = "fill.lock"
PARALLEL = 4  # publishers asked at once
DECODE = "decode"  # the folder of what decoding makes, in the work folder
SOURCE_CAP = timedelta(minutes=45)  # one source's fetch, so a huge or hanging one gives up its place
FAR_SMALLER = "the fetch was far smaller than the last one"
HELD = f"{RunStatus.HELD}: {FAR_SMALLER}; the last snapshot stays until the drop is accepted"
UNFILLED = (RunStatus.FAILED, RunStatus.HELD)  # an attempt that filled nothing: tried again, after a wait
FIRST_WAIT = timedelta(days=1)  # after a failure or a hold; it doubles with each more in a row
LONGEST_WAIT = timedelta(days=7)  # so that a source whose reader was mended is not left for a month
EARLY = timedelta(hours=12)  # a period is over this much before its end: a daily timer never starts at the same minute
CAPPED = "fetch: stopped at the time cap; the pages received are kept for the next attempt"
UNREAD = "the catalogue entry or the stored snapshot could not be read"
OVER_SCRATCH = "make the source a collection"  # the way out of the cap on what one fetch may hold
QUARANTINED = "quarantined, served but not readable: the last readable body, where there is one, stays current"
ASKED_BY = "asked_by"  # in a failed or held row's `watermark`: the entry and the reader that asked (`_asks_by`)
HOLD = "hold"  # in a row's `watermark`: what held the source, or what of it was accepted when the attempt then failed
BY_WATERMARK = "nothing fetched: the publisher's watermark has not changed"


@contextmanager
def only_run(root: Path) -> Generator[bool]:
    """Whether this process got the store. The system drops the lock when its holder ends, however it ends. The file
    says when it was taken."""
    root.mkdir(parents=True, exist_ok=True)
    with (root / LOCK).open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
            return
        lock.truncate(0)
        lock.write(f"{datetime.now(UTC):%Y-%m-%dT%H:%MZ}")
        lock.flush()
        yield True


def working_since(root: Path) -> str | None:
    """When the run that holds the store now took it; None when none does. Nothing is written."""
    try:
        with (root / LOCK).open() as lock:
            try:
                fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return lock.read() or "a moment ago"  # taken, and not yet written
    except FileNotFoundError:
        return None
    return None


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


def last_licences(rows: Sequence[RunRow], source: str) -> tuple[str, ...]:
    """The licence texts last heard of a source, and accepted. A row that says none changes nothing."""
    for row in reversed(rows):
        if row.source == source and row.kind == RowKind.RUN and (texts := (row.watermark or {}).get("licences")):
            return tuple(str(text) for text in cast("Sequence[object]", texts))
    return ()


@dataclass(frozen=True)
class Hold:
    """What held a fetch, and so what accepting it releases."""

    licences: Sequence[str] = ()  # the new texts, whole
    is_smaller: bool = False


def released(rows: Sequence[RunRow], source: str, *, is_accepted: bool) -> Hold:
    """What a person has accepted of the source: what its last hold found, when it is accepted now, or was before by
    an attempt that then failed. A fetch that succeeded ends it."""
    for row in reversed(rows):
        if row.source != source or row.kind != RowKind.RUN:
            continue
        found = (row.watermark or {}).get(HOLD)
        if row.status not in UNFILLED or (row.status == RunStatus.HELD and not (found and is_accepted)):
            break
        if found:
            return Hold(**cast("Mapping[str, Any]", found))
    return Hold()


def counted(http: HttpClient | None) -> tuple[int, int]:
    """The requests a client sent and how many of them were retries, over every host it asked."""
    hosts = http.stats().values() if http else ()
    return sum(h.requests for h in hosts), sum(h.retries for h in hosts)


def _failed(rows: Sequence[RunRow], source: str) -> Generator[str]:
    """The files of a collection that failed, once for each slice they failed in."""
    for row in rows:
        if row.source == source:
            yield from row.failed_units


@dataclass(frozen=True)
class Asking:
    """How a source may be asked, as its entry and its connector are now."""

    cadence: timedelta
    by: str = ""  # `_asks_by`


def next_try(rows: Sequence[RunRow], asking: Asking) -> datetime | None:
    """When a source may be asked again, from its own history: after its cadence when the last run was good, and after
    a wait that doubles with each failure or hold in a row when it was not. Either is over `EARLY` before its end, or
    at half of it when that is less. None: now, as for one whose entry or connector was mended since it failed."""
    if not rows or rows[-1].message == CAPPED:  # it was still coming: the next run goes on from where it left off
        return None
    period = asking.cadence
    if rows[-1].status in UNFILLED:
        if (rows[-1].watermark or {}).get(ASKED_BY, asking.by) != asking.by:
            return None
        failures = next((n for n, row in enumerate(reversed(rows)) if row.status not in UNFILLED), len(rows))
        period = min(FIRST_WAIT * 2 ** min(failures - 1, 10), LONGEST_WAIT)
    return datetime.fromisoformat(rows[-1].ended_at) + period - min(EARLY, period / 2)


def order(
    paces: Mapping[str, Asking],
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
    for source, asking in paces.items():
        mine = by_source.get(source, [])
        when = next_try(mine, asking)
        is_ahead = bool(mine) and datetime.fromisoformat(mine[-1].ended_at) > now  # written while the clock was wrong
        if when is None or when <= now or is_ahead or source in force:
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


def _asks_anew(catalogue: Catalogue, source: str, rows: Sequence[RunRow]) -> bool:
    """Whether the entry asks its publisher for something else than the last fetch did."""
    last = last_fetch(rows, source)
    if last is None:
        return False
    none: Any = NoNetwork()
    try:
        return adapter_of(catalogue.source(source).entry.spec, none, none).request != last.mark.request
    except Exception:  # an entry that can no longer be read is due, so that the attempt records why
        return True


@cache
def _code_of(kind: str) -> bytes:
    """The module of a kind's connector, as this process loaded it."""
    reader = registered().get(kind)
    return Path(inspect.getfile(reader)).read_bytes() if reader is not None else b""


def _asks_by(catalogue: Catalogue, source: str) -> str:
    """A hash of what decides how a source is asked and read: its entry as written, and the code of its connector."""
    entry = catalogue.raw_entry(source)
    return sha256_hex(entry_hash(entry).encode() + _code_of(str(entry.get("kind"))))


def pace(catalogue: Catalogue, source: str, rows: Sequence[RunRow]) -> Asking:
    """How often an entry says a source may be asked. One that is asked once is due when its entry asks for something
    new."""
    cadence = period_of(str(catalogue.raw_entry(source).get("cadence")))
    if cadence == ONCE and _asks_anew(catalogue, source, rows):
        cadence = ALWAYS
    return Asking(cadence, _asks_by(catalogue, source))


def _pace(catalogue: Catalogue, source: str, rows: Sequence[RunRow]) -> Asking | None:
    """How often a source may be asked; None when it is not one this fills. An entry that cannot be read is due like
    any other, so that the attempt records why."""
    entry = catalogue.raw_entry(source)
    if is_on_demand(entry) or waits_for(entry) or (entry and not is_filled(catalogue, source, str(entry.get("kind")))):
        return None
    return pace(catalogue, source, rows)


def _url(catalogue: Catalogue, source: str) -> str | None:
    """The address a source is asked at; None when its entry names none that can be read."""
    try:
        return catalogue.source(source).entry.spec.url or None
    except Exception:
        return None


async def waiting_on(store: Files, raw: Raw, collection: CollectionAdapter) -> str | None:
    """What a collection cannot be listed or ordered without and is not stored yet."""
    listing, pick = collection.options.from_source, collection.options.select
    if await raw.snapshot(listing) is None:
        return listing
    if pick and not await store.list(facet_prefix(pick.near)):
        return f"the facet {pick.near}"
    return None


@dataclass
class _Attempt:
    """What one attempt on a source has come to so far; `row` writes it down."""

    source: str
    started: datetime
    asked_by: str = ""  # `_asks_by`
    stage: AttemptStage = AttemptStage.SOURCE
    client: HttpClient | None = None  # this attempt's own, so its counts are the attempt's
    previous: Snapshot | None = None
    snapshot: Snapshot | None = None
    adapter: ConnectorAdapter | None = None  # of a source of tables
    mark: FetchMark | None = None  # what the fetch of one saw
    released: Hold = field(default_factory=Hold)  # what a person has accepted of the hold before it
    slice_: Collected | None = None  # what this slice of a collection did
    failed_units: list[str] = field(default_factory=lambda: [])
    is_capped: bool = False
    row_count: int = 0
    failure: Exception | None = None
    missed: Exception | None = None  # why some files of a slice that got others were not got

    def note_host(self, url: str, work: Path, at: datetime, error: Exception | None) -> None:
        """Record how the host at `url` did, if anything was sent. A turn that ended at the time cap with something
        received is an answer, and so is a slice that got some of its files and was not stopped."""
        if not counted(self.client)[0]:
            return
        if self.slice_ is not None and (self.slice_.stopped or not self.slice_.fetched):
            error = error or self.slice_.failure
        note_attempt(url, work, at, None if self.is_capped else error)

    def message(self, kind: ErrorClass | None) -> str | None:
        """What the row says in words: our own, but for the licence texts that a hold on them quotes. No row's message
        is published."""
        if isinstance(self.failure, HeldError):
            if not self.failure.licence:
                return HELD
            also = "" if isinstance(self.failure, LicenceChangedError) else f"; and {FAR_SMALLER}"
            stays = f"the last snapshot stays until this is accepted; the whole text is in {HISTORY}"
            return f"{RunStatus.HELD}: {self.failure.licence}{also}; {stays}"
        if self.is_capped and (self.failure is None or self.slice_ is None):
            return CAPPED
        if isinstance(self.failure, ShortFetchError):  # two counts
            return f"{self.stage}: {str(self.failure).removeprefix(f'{self.source}: ')}; the last table stays"
        if isinstance(self.failure, ScratchFullError):  # a count of bytes
            why = str(self.failure).removeprefix(f"{self.source}: ")
            return f"{self.stage}: {why}; {OVER_SCRATCH}"
        if isinstance(self.failure, DamagedStoreError):
            return f"{self.stage}: a stored body is damaged; the next fetch brings it again"
        if isinstance(self.failure, RowsRefusedError):  # a row of ours, and the column
            return f"{self.stage}: {self.failure}"
        if kind:
            return UNREAD if self.stage == AttemptStage.SOURCE else f"{self.stage}: {REASONS[kind]}"
        if self.snapshot is not None and quarantined_count(self.snapshot):
            return f"{quarantined_count(self.snapshot)} {QUARANTINED}"
        return BY_WATERMARK if self.mark is not None and not self.mark.is_fetched else None

    def watermark(self) -> dict[str, Any] | None:
        """What the next run is to know of this fetch."""
        asked_by = {ASKED_BY: self.asked_by} if self.failure is not None and not self.is_capped else {}
        if self.mark is not None:
            return asdict(self.mark) | asked_by
        hold = self.released  # still good: the next attempt goes on with it
        if isinstance(self.failure, HeldError):
            is_smaller = isinstance(self.failure, SuspiciousDropError) or hold.is_smaller
            hold = Hold(self.failure.licences, is_smaller)
        return (({HOLD: asdict(hold)} if hold != Hold() else {}) | asked_by) or None

    def row(self, run_id: str, ended: datetime) -> RunRow:
        snapshot, previous = self.snapshot, self.previous
        kind = classify(error) if (error := self.failure or self.missed) else None
        unchanged = snapshot is not None and previous is not None and snapshot.snapshot_id == previous.snapshot_id
        if isinstance(self.failure, HeldError):
            status = RunStatus.HELD
        elif self.failure:
            status = RunStatus.FAILED
        else:
            status = RunStatus.UNCHANGED if unchanged and not self.is_capped and not self.missed else RunStatus.OK
        if self.slice_ is not None:  # a slice, not the whole listing: what it asked for and got
            unit_count, changed_unit_count = self.slice_.fetched + self.slice_.failed, self.slice_.fetched
            byte_count = self.slice_.byte_count
        else:
            units = snapshot.units if snapshot else ()
            unit_count = len({u.unit_id for u in units})  # a quarantined unit is recorded beside its kept body
            byte_count = sum(u.byte_count for u in (snapshot.stored if snapshot else ()))
            changed_unit_count = 0 if unchanged else sum(1 for u in units if u.status == UnitStatus.LANDED)
        request_count, retry_count = counted(self.client)
        return RunRow(
            source=self.source,
            run=run_id,
            kind=RowKind.RUN,
            started_at=self.started.isoformat(),
            ended_at=ended.isoformat(),
            status=status,
            error_class=kind.value if kind else None,
            message=self.message(kind),
            unit_count=unit_count,
            held_unit_count=quarantined_count(snapshot) if snapshot else 0,
            changed_unit_count=changed_unit_count,
            row_count=self.row_count,
            byte_count=byte_count,
            peak_memory_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
            snapshot_id=snapshot.snapshot_id if snapshot else None,
            watermark=self.watermark(),
            failed_units=tuple(self.failed_units),
            request_count=request_count,
            retry_count=retry_count,
        )


@dataclass(frozen=True)
class _Pass:
    """What the attempts of one pass share, and the two steps of an attempt."""

    store: Files
    raw: Raw
    work: Path
    catalogue: Catalogue
    rows: Sequence[RunRow]
    http: Callable[[Backoff], HttpClient]
    staging: ObjectStore
    accept: Collection[str]
    now: Callable[[], datetime]
    log: Callable[[str], None]
    cap: timedelta

    async def fetch(self, one: _Attempt) -> str | None:
        """Fetch the source, or a slice of a collection. What it waits on, when it cannot be asked for yet."""
        one.started = self.now()
        plan = self.catalogue.source(one.source)
        one.previous = await self.raw.snapshot(one.source)
        one.client = self.http(plan.entry.backoff)
        until = self.now() + self.cap
        spec = plan.entry.spec
        collection = collection_of(spec, one.client, self.staging, self.store, deadline=until, now=self.now)
        if collection is None:
            await self._whole(one, plan, one.client, until)
        elif on := await waiting_on(self.store, self.raw, collection):
            return on
        else:
            await self._slice(one, collection)
        return None

    async def _slice(self, one: _Attempt, collection: CollectionAdapter) -> None:
        one.stage = AttemptStage.FETCH
        one.slice_ = done = await land_collection(
            collection,
            self.raw,
            driver(self.raw, self.now),
            select=await selection(self.store, collection, Counter(_failed(self.rows, one.source))),
            on_failure=one.failed_units.append,
            now=self.now,
            log=lambda line: self.log(f"{one.source}: {line}"),
        )
        one.is_capped = done.is_capped
        one.snapshot = await self.raw.snapshot(one.source)
        self.log(
            f"{one.source}: listed={done.listed} held={done.held} todo={done.todo} "
            f"declared_bytes={done.todo_bytes} errors={done.errors}"
        )

    async def _whole(self, one: _Attempt, plan: SourcePlan, client: HttpClient, until: datetime) -> None:
        source, raw = one.source, self.raw
        is_known = any(r.source == source and r.kind == RowKind.RUN for r in self.rows)
        # a run killed before it wrote its row leaves its records, and the fetch goes on from them
        if one.previous is not None and not is_known and not is_recorded(raw, source):
            self.log(f"{source}: stored {one.previous.fetched_at[:10]}, no fetch recorded: fetching it whole")
            await forget(raw, source)
        one.adapter = adapter = adapter_of(
            plan.entry.spec, client, self.staging, row_schema=plan.entry.row_schema, deadline=until, now=self.now
        )

        def saw(mark: FetchMark) -> None:
            one.mark = mark

        one.stage = AttemptStage.FETCH
        before = last_received(raw, source)
        one.released = released(self.rows, source, is_accepted=source in self.accept)
        try:  # never cancelled: after the cap nothing more is asked, and the fetch ends by itself
            one.snapshot = await land(
                adapter,
                raw,
                driver(raw, self.now),
                accept_drop=one.released.is_smaller,
                now=self.now,
                last=last_fetch(self.rows, source),
                licences=last_licences(self.rows, source),
                accepted=one.released.licences,
                on_mark=saw,
            )
        except TransientError:  # one that nothing came of in all that time is a failure like any other
            one.is_capped = adapter.is_over and last_received(raw, source) > before
            raise

    async def decode(self, one: _Attempt) -> None:
        """Decode what is stored of the source. A body that cannot be read is set aside, and taken back when a reader
        has since been mended, without a fetch."""
        one.stage = AttemptStage.DECODE
        source, adapter, raw = one.source, one.adapter, self.raw
        decode = partial(run, self.store, raw, self.work / DECODE / source, self.catalogue.root, [source])
        decode = partial(decode, stages=(BuildStage.TABLES,))
        if adapter is not None and one.snapshot is not None and quarantined_count(one.snapshot):
            one.snapshot = await quarantine(adapter, raw, one.snapshot, only_quarantined=True)
            if is_unreadable(one.snapshot):
                why = await why_unreadable(adapter, raw, one.snapshot)
                if isinstance(why, RowsRefusedError):
                    raise why
                raise ChangedShapeError(f"{source}: none of the fetched bodies can be read")
        report = await decode()
        failed = report.failure
        if adapter is not None and one.snapshot is not None and failed is not None and is_of_the_body(failed):
            before, one.snapshot = one.snapshot, await quarantine(adapter, raw, one.snapshot)
            if one.snapshot.snapshot_id != before.snapshot_id and not is_unreadable(one.snapshot):
                report = await decode()
        if report.failure is not None:
            raise report.failure
        one.row_count = report.table_rows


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
    force: Collection[str] | None = None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
    parallel: int = PARALLEL,
    cap: timedelta = SOURCE_CAP,
    decoding: asyncio.Lock | None = None,
    then: Callable[[RunRow], Awaitable[None]] | None = None,
    has_room: Callable[[], bool] = lambda: True,
) -> list[RunRow]:
    """One pass: fetch every due source and decode its tables. Returns the rows it recorded. The caller holds the
    store (`only_run`). `decoding` is the one user of the store's open pack and of the engine; `then` is told each
    row once it is recorded, while other sources are still being fetched. What the last hold of a
    source named in `accept` found is released. Anything else that is found holds it again, so nothing is accepted
    unseen. A source named in `force` is due whatever its history; by default those of `accept`. `has_room` is asked
    before each fetch: without room on the disk none starts, and the source stays due."""
    work.mkdir(parents=True, exist_ok=True)
    catalogue = Catalogue(catalog_dir)
    recorded: list[RunRow] = []
    root = store_root(store)
    rows = history(root)
    paces = {s: pace for s in sources if (pace := _pace(catalogue, s, rows)) is not None}
    done = {r.source for r in rows if r.run == run_id and r.kind == RowKind.RUN and r.status not in UNFILLED}
    paces = {s: pace for s, pace in paces.items() if pace.cadence != ALWAYS or s not in done}
    slots = asyncio.Semaphore(parallel)
    hosts: defaultdict[str, asyncio.Lock] = defaultdict(asyncio.Lock)
    decoding = decoding or asyncio.Lock()
    this = _Pass(store, raw, work, catalogue, rows, http, staging, accept, now, log, cap)

    async def attempt(source: str, first: asyncio.Task[None] | None) -> None:
        if first is not None:  # a collection is listed from what that source's attempt stores and decodes
            await first
        one = _Attempt(source, now(), _asks_by(catalogue, source))
        url = _url(catalogue, source)
        try:  # whatever goes wrong is this source's failure, recorded by class; the others go on
            async with hosts[host_of(url) if url else source], slots:
                if url:
                    refuse_resting(url, work, now())
                if not has_room():
                    return
                try:
                    on = await this.fetch(one)
                except Exception as exc:
                    if url:
                        one.note_host(url, work, now(), exc)
                    raise
                if on:
                    log(f"{source}: waiting on {on}")
                    return
                if url:
                    one.note_host(url, work, now(), None)
            async with decoding:
                await this.decode(one)
            if one.slice_ is not None and one.slice_.failure is not None:
                one.stage, one.missed = AttemptStage.FETCH, one.slice_.failure
                # nothing is wrong with a collection that holds files when all it still lacks is gone
                is_settled = one.previous is not None and one.slice_.gone == one.slice_.failed
                if one.slice_.stopped or not (one.slice_.fetched or is_settled):  # backed off; what it got is kept
                    raise one.missed
        except HostRestingError:  # nothing was tried, so nothing is recorded: the run says it once, at its end
            return
        except Exception as exc:
            one.failure = exc
        await raw.discard(source)  # copies the decode made of bodies the store does not hold locally
        row = one.row(run_id, now())
        record(root, row)  # no await inside: rows of sources side by side never interleave
        recorded.append(row)
        detail = f" {row.error_class} ({one.stage})" if row.error_class else ""
        detail += "" if one.failure else f" rows={row.row_count}"
        log(f"{source}: {row.status}{detail} units={row.unit_count} bytes={row.byte_count}")
        if then is not None:
            await then(row)

    after = {s: c.options.from_source for s in paces if (c := listed(catalogue, s)) is not None}
    tasks: dict[str, asyncio.Task[None]] = {}
    async with asyncio.TaskGroup() as group:  # the locks are first come, first served: the order holds
        for source in order(paces, rows, now(), after, accept if force is None else force):
            tasks[source] = group.create_task(attempt(source, tasks.get(after.get(source, ""))))
    return recorded
