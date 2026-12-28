"""`land`: fetch a source's units, store each body, then write the snapshot. Idempotent; a failed run is run again.

Nothing is fetched when the publisher's strong watermark (an edit date, a content hash) is the one the last whole
fetch saw and that fetch asked for the same thing. A weak watermark, such as a row count, never skips, and after
`MAX_UNCHANGED` the source is fetched whatever its watermark says, so a stuck one cannot freeze it.

`land_collection` does the same for a source that is many files: a batch at a time, each batch a delta snapshot."""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from contextlib import aclosing
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from functools import partial

from minetl.contracts import UnitStatus, snapshot_id
from minetl.contracts.states import Part
from minetl.contracts.types import ErrorClass
from minetl.core.errors import ChangedShapeError, RefusedError, TransientError, UpstreamError
from minetl.landing.check import classify
from minetl.landing.collection import CollectionAdapter
from minetl.landing.connector import AUX, ConnectorAdapter, ext_of, record_of
from minetl.landing.licence import change, heard, unlike
from minetl.landing.ports import (
    Adapter,
    Before,
    DamagedBodyError,
    Drive,
    FetchMark,
    FetchUnit,
    Kept,
    LastFetch,
    Raw,
    Snapshot,
    UnitRecord,
    Watermark,
)

MAX_DROP = 0.5  # a whole fetch this much smaller than the last one is held, not published
BATCH_BYTES = 256 * 1024**2  # of bodies in one delta: its pack stays publishable, and a kill loses only minutes
GONE = (404, 410)  # the statuses that say a file is no more
STOP_REFUSED = 3  # refusals in a row: the host is refusing us, not one file
STOP_TRANSIENT = 5  # transient failures in a row: the server is down, so the next run tries
MAX_UNCHANGED = timedelta(days=30)  # since the last whole fetch; then a matching watermark is no longer believed


ABSENT_SAID = 3  # of the records that did not come, in the message of the run


class HeldError(ChangedShapeError):
    """What came may be right and is for a person to accept (`run --accept <source>`). The last snapshot stays.
    `licence` quotes changed licence texts, whether or not they are the only reason, and `licences` has them whole."""

    def __init__(self, message: str, licence: str | None = None, licences: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.licence = licence
        self.licences = tuple(licences)


class LicenceChangedError(HeldError):
    """The publisher's own answers state a licence text they did not before."""


class SuspiciousDropError(HeldError):
    """A whole fetch came back far smaller than the last one. The last snapshot stays current until someone accepts
    the drop: a publisher's outage that answers 200 with half the data must not look like half the mines closing."""


class ShortFetchError(ChangedShapeError):
    """A whole fetch ended with fewer records than the publisher counts. The last snapshot stays, and what was fetched
    is not gone on from."""


class NothingListedError(SuspiciousDropError):
    """The publisher listed nothing at all, so nothing was fetched and what an earlier attempt left still waits."""


def _row_bytes(units: Sequence[UnitRecord]) -> int:
    """The bytes that carry records. Layer metadata is as large for an emptied layer as for a full one, and a
    quarantined body carries none."""
    return sum(u.byte_count for u in units if u.part != AUX and u.status != UnitStatus.QUARANTINED)


async def land(
    adapter: Adapter,
    raw: Raw,
    drive: Drive,
    *,
    is_complete: bool = True,
    accept_drop: bool = False,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    last: LastFetch | None = None,
    licences: Sequence[str] = (),
    accepted: Sequence[str] = (),
    on_mark: Callable[[FetchMark], None] = lambda _: None,
) -> Snapshot:
    """Store every unit of the source and record them as one snapshot.

    A body goes to scratch as it arrives and is never joined up in memory; bodies enter the store with the snapshot,
    after the last one, so a run that fails part-way leaves the previous snapshot current. An unchanged source gives no
    new snapshot. `drive` goes through the units; what one that resumes has fetched is left waiting by a run that fails,
    and is spent once there is a snapshot or a drop is held. When a body that waited is found damaged, the units are
    gone through once more, and one that resumes asks for the damaged ones only.

    `licences` are the licence texts last heard of the source. A whole fetch that hears another is held, before any page
    where the text comes with the change marker; its pages wait for the person who accepts it. `accepted` are the
    texts a person has accepted since: a changed text is taken only when it is one of them.
    """
    source, is_spent = adapter.source, not drive.is_resumable
    await raw.discard(source)
    if is_spent:
        await raw.clear(source)  # what a run that was killed left behind
    adapter.download_into(raw.passing(source), raw.max_scratch_bytes)
    attempt = partial(_land, adapter, raw, drive, is_complete, accept_drop, now, last, licences, accepted, on_mark)
    try:
        try:
            snapshot = await attempt()
        except DamagedBodyError:
            snapshot = await attempt()
        is_spent = True
        return snapshot
    except NothingListedError:
        raise
    except ShortFetchError:
        is_spent = True
        if drive.forget is not None:  # a page that gave nothing left no body whose loss would have it asked for again
            await drive.forget(source)
        raise
    except SuspiciousDropError:
        is_spent = True
        raise
    finally:
        await raw.discard(source)
        if is_spent:
            await raw.clear(source)


async def _held_whole(adapter: Adapter, raw: Raw, last: LastFetch | None, now: datetime) -> Snapshot | None:
    """The whole snapshot a matching watermark would keep; None when the source has to be fetched whatever its
    watermark says."""
    if last is None or not adapter.request or last.mark.request != adapter.request:
        return None
    if now - datetime.fromisoformat(last.fetched_at) >= MAX_UNCHANGED:
        return None
    whole = await raw.snapshot(adapter.source)
    if whole is None or whole.snapshot_id != last.snapshot_id or dict(whole.params) != dict(adapter.params):
        return None
    return whole if raw.is_whole(adapter.source, whole.units) else None  # a damaged body is only had by a fetch


async def _require_every_record(adapter: ConnectorAdapter, raw: Raw, units: Sequence[UnitRecord]) -> set[str]:
    """Refuse a fetch that ended before every record the publisher counts had come. Nothing is refused where either
    number is not known. A table may have shrunk while it was read, so the count is asked for once more first.

    Returns the licence texts its pages state, since they are read here; none when they were not all read."""
    counted = await adapter.counted()
    if counted is None or any(u.status == UnitStatus.QUARANTINED for u in units):
        return set()
    count, ids, licences = 0, set[tuple[str, int]](), set[str]()
    rows = [unit for unit in units if unit.part == Part.ROWS]
    for unit in rows:
        body = await raw.received(adapter.source, unit)
        found = adapter.records(unit, body)
        if found is None:
            return set()
        licences.update(adapter.licences(unit, body))
        if isinstance(found, int):
            count += found
        else:
            ids.update((unit.table, i) for i in found)
    held = count + len(ids)
    if held >= counted:
        return licences
    counted = await adapter.counted(again=True)
    if counted is None or held >= counted:
        return licences
    absent = await adapter.absent([(u, await raw.received(adapter.source, u)) for u in rows])
    more = f" and {len(absent) - ABSENT_SAID} more" if len(absent) > ABSENT_SAID else ""
    named = f"; without {', '.join(absent[:ABSENT_SAID])}{more}" if absent else ""
    raise ShortFetchError(f"{adapter.source}: {held} of the {counted} records the publisher counts arrived{named}")


async def _land(
    adapter: Adapter,
    raw: Raw,
    drive: Drive,
    is_complete: bool,
    accept_drop: bool,
    now: Callable[[], datetime],
    last: LastFetch | None,
    licences: Sequence[str],
    accepted: Sequence[str],
    on_mark: Callable[[FetchMark], None],
) -> Snapshot:
    previous = await raw.snapshot(adapter.source, complete=False)
    readable = {u.unit_id: u for u in previous.stored} if previous else {}
    units_before = previous.units if previous else ()
    unreadable = {(u.unit_id, u.sha256) for u in units_before if u.status == UnitStatus.QUARANTINED}
    held = await _held_whole(adapter, raw, last, now()) if is_complete else None
    if held is not None and last is not None:
        adapter.recall(last.mark.state)  # only then: a request answered "unchanged" must be one to believe
    watermark = await adapter.probe()
    stated = set[str]()

    def hear(texts: Collection[str]) -> tuple[str, ...]:
        """Take note of licence texts. Those that say something new, when any was known."""
        stated.update(texts)
        return unlike(heard(stated), licences) if is_complete and licences else ()

    def quoted(new: Sequence[str]) -> str | None:
        return f"the publisher's licence text has changed: {change(licences, heard(stated))}" if new else None

    def require_accepted(new: Sequence[str]) -> None:
        if unlike(new, accepted):
            raise LicenceChangedError(f"{adapter.source}: {quoted(new)}", quoted(new), new)

    new: tuple[str, ...] = ()
    if isinstance(adapter, ConnectorAdapter):  # before a matching watermark is believed: it does not cover the licence
        new = hear(adapter.licences())
        require_accepted(new)  # before any page is asked for

    def mark(snapshot: Snapshot, *, is_fetched: bool) -> Snapshot:
        if is_complete and adapter.request:
            state = dict(adapter.state)
            on_mark(FetchMark(watermark.value, watermark.is_strong, adapter.request, state, is_fetched, heard(stated)))
        return snapshot

    if held is not None and last is not None:
        before = last.mark
        if watermark.is_strong and before.is_strong and watermark.value is not None and watermark.value == before.value:
            return mark(held, is_fetched=False)

    whole = await raw.snapshot(adapter.source) if is_complete and not accept_drop else None
    fetched_at = last.fetched_at if last else None
    is_believed = fetched_at is None or now() - datetime.fromisoformat(fetched_at) < MAX_UNCHANGED
    listed = Before(fetched_at, is_believed, may_be_empty=whole is None or not whole.units)
    records: list[UnitRecord] = []
    # a failure below ends the listing and its thread at once
    async with aclosing(adapter.units(drive, listed)) as units:
        async for unit in units:
            digest, byte_count = unit.kept or await raw.put(
                adapter.source, adapter.fetch(unit), ext_of(unit.media_type)
            )
            old = readable.get(unit.unit_id)
            status = UnitStatus.UNCHANGED if old and old.sha256 == digest else UnitStatus.LANDED
            if (unit.unit_id, digest) in unreadable:  # the same bytes again: still quarantined, its kept body beside it
                status = UnitStatus.QUARANTINED
            records.append(record_of(unit, digest, byte_count, status))
            if status is UnitStatus.QUARANTINED and old:
                records.append(replace(old, status=UnitStatus.UNCHANGED.value))
    if is_complete and isinstance(adapter, ConnectorAdapter):
        new = hear(await _require_every_record(adapter, raw, records) | set(adapter.licences()))
    params, left_out = dict(adapter.params), dict(adapter.left_out)
    same = previous is not None and dict(previous.params) == params and len(previous.units) == len(records)
    same = same and previous is not None and dict(previous.left_out) == left_out
    if (
        previous is not None
        and same
        and all((a.unit_id, a.sha256) == (b.unit_id, b.sha256) for a, b in zip(previous.units, records, strict=True))
    ):
        require_accepted(new)
        await raw.restore(adapter.source)
        if raw.is_whole(adapter.source, previous.units):  # else a snapshot of the same bodies gives them a new place
            return mark(previous, is_fetched=True)
    if whole is not None and dict(whole.params) == params:
        before, after = _row_bytes(whole.units), _row_bytes(records)
        if after < before * (1 - MAX_DROP):
            dropped = f"{adapter.source}: {after} bytes where the last whole fetch had {before}"
            raise SuspiciousDropError(dropped, quoted(new), new)  # a person sees both before either is accepted
    require_accepted(new)
    parent = previous.snapshot_id if previous else None
    snapshot = Snapshot(
        snapshot_id=snapshot_id(adapter.source, [(u.unit_id, u.sha256) for u in records], params, parent),
        source=adapter.source,
        parent=parent,
        watermark=watermark,
        fetched_at=now().astimezone(UTC).isoformat(),
        is_complete=is_complete,
        params=params,
        units=tuple(records),
        left_out=left_out,
        answered_by=adapter.answered_by,
    )
    return mark(await raw.commit(snapshot), is_fetched=True)


@dataclass
class Collected:
    """What one pass over a collection did, in counts."""

    listed: int = 0  # files the listing names and the run selects
    held: int = 0  # of those, already stored with the same marker
    todo: int = 0
    todo_bytes: int = 0  # as the listing declares them
    fetched: int = 0
    failed: int = 0
    gone: int = 0  # of those, the ones the publisher says are no more
    is_capped: bool = False  # the deadline came with files still to fetch
    byte_count: int = 0
    snapshot_count: int = 0
    stopped: str | None = None
    errors: dict[str, int] = field(default_factory=lambda: {})
    first: dict[ErrorClass, Exception] = field(default_factory=lambda: {})  # the first failure of each class

    @property
    def failure(self) -> Exception | None:
        """The failure that says most of the pass: a host that refuses or is down before a file's own."""
        return next((self.first[k] for k in (ErrorClass.REFUSED, ErrorClass.TRANSIENT, *self.first) if k in self.first),
                    None)  # fmt: skip

    def note(self, error: Exception) -> None:
        kind = classify(error)
        self.failed += 1
        self.gone += isinstance(error, UpstreamError) and error.status in GONE
        self.errors[kind.value] = self.errors.get(kind.value, 0) + 1
        self.first.setdefault(kind, error)


class _Patience:
    """Counts what a host fails in a row, and at the limit asks it for nothing more. Implements `ports.Patience`."""

    def __init__(self, close: Callable[[], None]) -> None:
        self._close = close
        self._refused = self._transient = 0
        self.stopped: str | None = None  # the class of failure that ended the pass

    def answered(self) -> None:
        self._refused = self._transient = 0

    def failed(self, error: Exception) -> None:
        if isinstance(error, RefusedError):
            self._refused += 1
        elif isinstance(error, TransientError):
            self._transient += 1
        else:  # gone (404, 410) or too large: that file's answer, so the host is serving
            self.answered()
        if self._refused >= STOP_REFUSED or self._transient >= STOP_TRANSIENT:
            self.stopped = classify(error).value
            self._close()


@dataclass
class _Filling:
    """One pass over a collection: the files it got that wait for the next delta snapshot, and what it did so far."""

    collection: CollectionAdapter
    raw: Raw
    held: Mapping[str, UnitRecord]
    done: Collected
    watermark: Watermark
    parent: str | None
    now: Callable[[], datetime]
    log: Callable[[str], None]
    records: list[UnitRecord] = field(default_factory=lambda: [])
    again: set[str] = field(default_factory=lambda: set())  # units whose waiting body was damaged; once each

    def take(self, unit: FetchUnit, kept: Kept) -> None:
        before = self.held.get(unit.unit_id)
        status = UnitStatus.UNCHANGED if before and before.sha256 == kept.sha256 else UnitStatus.LANDED
        self.records.append(record_of(unit, kept.sha256, kept.byte_count, status, kept.etag))
        self.done.fetched += 1
        self.done.byte_count += kept.byte_count

    async def commit(self) -> None:
        if not self.records:
            return
        source = self.collection.source
        identity = snapshot_id(source, [(u.unit_id, u.sha256) for u in self.records], {}, self.parent)
        await self.raw.commit(
            Snapshot(
                snapshot_id=identity,
                source=source,
                parent=self.parent,
                watermark=self.watermark,
                fetched_at=self.now().astimezone(UTC).isoformat(),
                is_complete=True,
                params={},
                units=tuple(self.records),
                is_delta=True,
                answered_by=self.collection.answered_by,
            )
        )
        self.collection.steps.clear()
        self.parent = identity
        self.records.clear()
        self.done.snapshot_count += 1
        self.log(f"{self.done.fetched + self.done.failed}/{self.done.todo} bytes={self.done.byte_count}")

    async def commit_whole(self) -> set[str]:
        """Commit what is not damaged. The units whose waiting body was: they are to be fetched again."""
        try:
            await self.commit()
            return set()
        except DamagedBodyError:
            gone = await self.raw.missing(self.collection.source, {r.sha256: r.ext for r in self.records})
            damaged = {r.unit_id: r for r in self.records if r.sha256 in gone}
            if not damaged or self.again & damaged.keys():
                raise
        self.again |= damaged.keys()
        self.records[:] = [r for r in self.records if r.unit_id not in damaged]
        self.done.fetched -= len(damaged)
        self.done.byte_count -= sum(r.byte_count for r in damaged.values())
        await self.commit()
        return set(damaged)


async def land_collection(
    collection: CollectionAdapter,
    raw: Raw,
    drive: Drive,
    *,
    select: Callable[[list[FetchUnit]], list[FetchUnit]] = lambda units: units,
    dry_run: bool = False,
    batch_bytes: int = BATCH_BYTES,
    on_failure: Callable[[str], None] = lambda _: None,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    log: Callable[[str], None] = lambda _: None,
) -> Collected:
    """Fetch every selected file the source does not hold with the same marker, in the order `select` gives, and
    commit a delta snapshot each `batch_bytes`. One whose listing gives no marker is held for the entry's cadence, and
    asked for again with the server's validator when that is known. A
    file that fails is left out, so a later run asks again; a host that starts refusing or keeps failing ends the
    pass, and what was fetched is committed. No file is started after the collection's deadline, though the first
    always is, so every slice gets somewhere. There is no drop to hold: a delta only adds."""
    source = collection.source
    chain = await raw.chain(source, complete=False)
    held = {u.unit_id: u for s in chain for u in s.units}
    fetched_at = {u.unit_id: s.fetched_at for s in chain for u in s.units}
    started = now()

    def is_held(unit: FetchUnit) -> bool:
        if unit.unit_id not in held or held[unit.unit_id].marker != unit.marker:
            return False
        if not raw.is_whole(source, [held[unit.unit_id]]):
            return False
        age = started - datetime.fromisoformat(fetched_at[unit.unit_id])
        return unit.marker is not None or age < collection.period

    whole = {i: u for i, u in held.items() if u.etag and raw.is_whole(source, [u])}
    listed = select([u async for u in collection.units(drive)])
    todo = [u for u in listed if not is_held(u)]
    result = Collected(listed=len(listed), held=len(listed) - len(todo))
    result.todo, result.todo_bytes = len(todo), sum(u.size_bytes or 0 for u in todo)
    if dry_run or not todo:
        return result
    watermark = await collection.probe()
    previous = await raw.snapshot(source, complete=False)
    parent = previous.snapshot_id if previous else None
    filling = _Filling(collection, raw, held, result, watermark, parent, now, log)
    patience = _Patience(collection.close)
    await raw.discard(source)  # what a run that was killed was downloading; what it had finished waits
    collection.download_into(raw.passing(source), raw.max_scratch_bytes)
    try:
        while todo and patience.stopped is None:
            if collection.is_over:
                result.is_capped = True
                break
            done = await collection.batch(drive, todo, batch_bytes, patience, fetched_at, whole)
            settled = {unit.unit_id for unit, _ in done}
            todo = [u for u in todo if u.unit_id not in settled]
            for unit, what in done:
                if isinstance(what, Exception):
                    result.note(what)
                    on_failure(unit.unit_id)
                else:
                    filling.take(unit, what)
            damaged = await filling.commit_whole()
            todo = [u for u in listed if u.unit_id in damaged] + todo
        result.stopped = patience.stopped
    finally:
        await raw.discard(source)
    return result
